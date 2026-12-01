"""The watchdog's decision loop (restructure P4): the pure state machine.

`tick(probe, state, config, now)` folds one probe into the state and returns the
actions to run. No OBS, no clock, no DB; `actions.py` carries the actions out.
"""

from stream.obs import scene as stream_scene
from stream.watchdog.config import WatchdogConfig, WatchdogState


def tick(
    probe: dict, state: WatchdogState, config: WatchdogConfig, now: float
) -> tuple[WatchdogState, list[tuple]]:
    """One evaluation: probe result in, (new state, actions) out. Pure."""
    actions: list[tuple] = []

    if not probe.get("reachable"):
        if state.obs_up:
            actions.append(("record", "stream_dropped", {"reason": "obs_unreachable"}))
            state.down_since = now
        state.obs_up = False
        state.streaming = False
        if _restart_allowed(state, config, now):
            actions.append(("relaunch_obs",))
            state.last_restart_at = now
        return state, actions

    if not state.obs_up:
        actions.append(("rebuild_scene",))
        state.obs_up = True
        # KI-035: this is a *new* OBS process — the watchdog's own relaunch, or
        # any other restart — and its output counters start from zero. Diffing
        # them against the dead process's totals reads as an RTMP re-dial, which
        # is how the A6 soak recorded a reconnect 8ms after the recovery that
        # caused it, stamped with the pre-kill session's frame count. The
        # `obs_reconnecting` branch already forgets the counters for the same
        # reason; this path never learned to. Let the next probe seed them.
        state.last_total_frames = None
        state.last_skipped_frames = 0

    if probe.get("streaming"):
        if not state.streaming:
            payload = {}
            if state.down_since is not None:
                payload["recovery_seconds"] = round(now - state.down_since, 1)
                state.down_since = None
            actions.append(("record", "stream_started", payload))
        state.streaming = True
        if state.on_standby:
            # Back on air: hand the scene back to the director, once.
            actions.append(("switch_scene", stream_scene.SCENE_CHART))
            state.on_standby = False
        actions.extend(_note_reconnect(probe, state))
        actions.extend(_check_content(probe, state, config, now))
        actions.extend(_check_renderer(probe, state, config, now))
        ratio = probe.get("dropped_ratio", 0.0)
        total = int(probe.get("total_frames") or 0)
        # KI-021: the rule may only speak once its denominator means something.
        # Straight after a reconnect the counters restart from zero, so the
        # ratio it reads is "since the last reconnect" over a handful of frames.
        if (
            total >= config.min_frames_for_ratio
            and ratio >= config.dropped_ratio_threshold
        ):
            if not state.dropped_flagged:
                actions.append(
                    (
                        "record",
                        "stream_dropped",
                        {
                            # KI-032: named for what it measures. This ratio is
                            # built from output_skipped_frames — the encoder
                            # couldn't keep up — NOT from bandwidth loss. The
                            # old name for this was `dropped_frames`, which
                            # history keeps and STREAM_DEGRADED_REASONS still
                            # accepts.
                            "reason": "encoder_overloaded",
                            "dropped_ratio": round(ratio, 4),
                            "total_frames": total,
                            # Carried alongside so the two faults are always
                            # comparable in one row.
                            "congestion": round(
                                float(probe.get("congestion") or 0.0), 4
                            ),
                        },
                    )
                )
                state.dropped_flagged = True
        elif ratio < config.dropped_ratio_threshold:
            state.dropped_flagged = False

        # KI-032: the network rule the old one was mistaken for. Independent of
        # the encoder rule in both directions — either can fire, clear and
        # re-arm while the other persists — so it gets its own flag.
        congestion = float(probe.get("congestion") or 0.0)
        if congestion >= config.congestion_threshold:
            if not state.congestion_flagged:
                actions.append(
                    (
                        "record",
                        "stream_dropped",
                        {
                            "reason": "network_congested",
                            "congestion": round(congestion, 4),
                            "dropped_ratio": round(ratio, 4),
                            "total_frames": total,
                        },
                    )
                )
                state.congestion_flagged = True
        else:
            state.congestion_flagged = False
        return state, actions

    if state.streaming:
        # KI-008: an unexpected live->inactive transition (a stop on the
        # platform/OBS side the watchdog didn't issue) is recorded as a truthful
        # stream_stopped — so /world shows "down"/idle instead of "dropped —
        # recovering" — exactly once per transition. We still attempt a restart
        # below; if it comes back the next tick records stream_started.
        actions.append(("record", "stream_stopped", {"reason": "output_inactive"}))
        state.down_since = now
        state.streaming = False
    # B10: OBS is answering but the output is not live, so put the standby card
    # up rather than leaving a frozen frame on screen while we restart. Note
    # this is deliberately outside the `state.streaming` branch above: a
    # watchdog that starts up into an already-dead stream must show the card
    # too, not only on the live->dead transition.
    if not state.on_standby:
        actions.append(("switch_scene", stream_scene.SCENE_STANDBY))
        state.on_standby = True
    if _restart_allowed(state, config, now):
        actions.append(("start_stream",))
        state.last_restart_at = now
    return state, actions


def _note_reconnect(probe: dict, state: WatchdogState) -> list[tuple]:
    """KI-021: notice an RTMP reconnect OBS never told anyone about. Pure.

    YouTube dropped the ingest three times in 26h. Each time OBS re-dialled in
    ~2.5s, kept `outputActive` **true** throughout, and reset the output's frame
    counters. So `tick` saw no live->inactive transition, no `stream_stopped`
    was recorded, and the report read 100% across a night with three real gaps.

    Two detectors for one event, because the poll is 30s and the gap is 2.5s:

    * `outputReconnecting` catches one that is in flight — the lucky case, and
      the best one, since the pre-reset counters are still readable;
    * a **decrease** in `output_total_frames` catches one that began and ended
      entirely between two polls, which is the usual case.

    The pre-reset numbers are stamped into the event payload rather than
    accumulated in `WatchdogState`: state is in-memory and a watchdog restart
    would zero it, which is the very problem being fixed. The append-only log is
    the durable record, and it is where soak_report reads from.
    """
    actions: list[tuple] = []
    total = probe.get("total_frames")
    skipped = int(probe.get("skipped_frames") or 0)
    prev_total, prev_skipped = state.last_total_frames, state.last_skipped_frames

    def _payload(detected: str) -> dict:
        body = {"detected": detected}
        if prev_total:
            body["frames_before"] = prev_total
            body["skipped_before"] = prev_skipped
            body["skipped_ratio_before"] = round(prev_skipped / prev_total, 4)
        return body

    reconnecting = bool(probe.get("reconnecting"))
    rising_edge = reconnecting and not state.reconnecting
    state.reconnecting = reconnecting

    if rising_edge:
        actions.append(("record", "stream_reconnected", _payload("obs_reconnecting")))
        # Forget the counters: they are about to reset, and the reset must not
        # then be recorded a second time as a separate reconnect.
        state.last_total_frames = None
        state.last_skipped_frames = 0
        return actions

    if total is not None:
        if prev_total is not None and total < prev_total:
            actions.append(
                ("record", "stream_reconnected", _payload("frame_counter_reset"))
            )
        state.last_total_frames = total
        state.last_skipped_frames = skipped
    return actions


def _check_content(
    probe: dict, state: WatchdogState, config: WatchdogConfig, now: float
) -> list[tuple]:
    """KI-024: assert the stream has something true to show, not just pixels.

    On 2026-08-19 the whole data stack was down for ~12h while OBS streamed
    continuously with `outputActive` true. Every measure this project had said
    the stream was fine, because every one of them measured the *output*: the
    watchdog read GetStreamStatus, and `compute_uptime` folds `stream_*` rows
    that could not be written because the database was the thing that was down
    — and no events in a window is not "unknown" to that fold, it is ~100%.

    So the content gets its own probe, and a failure is recorded as ordinary
    downtime (`stream_dropped`, NOT degraded — see
    `world.state.STREAM_DEGRADED_REASONS`). Note the recursive trap the KI names:
    the evidence lives in the database that goes down with everything else. It
    survives because `record_stream_event` spools to JSONL and flushes on
    recovery, which is why that spool's wedging bug had to be fixed first.

    Deliberately NOT a restart trigger: compose already restarts the containers,
    and an OBS relaunch cannot fix a dead Postgres. This records the truth; it
    does not thrash.
    """
    healthy = bool(probe.get("content_ok", True))
    if healthy:
        state.content_failures = 0
        if not state.content_ok:
            payload = {"reason": "content_restored"}
            if state.content_down_since is not None:
                payload["outage_seconds"] = round(now - state.content_down_since, 1)
                state.content_down_since = None
            state.content_ok = True
            # `stream_started` closes the outage in compute_uptime's fold. The
            # stream never stopped — but the fold's vocabulary is "dropped opens
            # downtime, started closes it", and inventing a third verb every
            # consumer must learn is how two sources of truth get born (KI-019).
            return [("record", "stream_started", payload)]
        return []

    state.content_failures += 1
    if (
        state.content_ok
        and state.content_failures >= config.content_failures_before_drop
    ):
        state.content_ok = False
        state.content_down_since = now
        return [
            (
                "record",
                "stream_dropped",
                {
                    "reason": "content_unreachable",
                    "detail": probe.get("content_detail", "unknown"),
                    "consecutive_failures": state.content_failures,
                },
            )
        ]
    return []


def _check_renderer(
    probe: dict, state: WatchdogState, config: WatchdogConfig, now: float
) -> list[tuple]:
    """KI-046: is the room actually reaching the screen? Pure.

    A PixiJS page that throws during boot leaves a white frame, and nothing in
    this project could see that: OBS reported `streaming: true` at a 0.007% drop
    ratio, `/health` was green, and two hours of blank video went out. The page
    now posts a heartbeat carrying a frame counter incremented inside its render
    loop, so a page whose `setInterval` still fires over a dead renderer reports
    a *frozen* count rather than health.

    A blank room is REAL downtime, on the `content_unreachable` side of the line
    and deliberately not in `world.state.STREAM_DEGRADED_REASONS`: pixels going
    out with nothing on them is dark air, and it must cost uptime.

    Recovery is recorded as `stream_started`, not `stream_reconnected`, for the
    reason `_check_content` gives above — the fold's vocabulary is "dropped
    opens downtime, started closes it". It is also the only thing that *works*:
    `is_degraded_stream_event` is True for `stream_reconnected` at the TYPE
    level whatever its reason, so a `renderer_restored` reconnect would leave
    the outage open to the end of the report window in `compute_uptime`, pin
    /world's stream state at "down" forever, and inflate the KI-021 reconnect
    count with events that were never RTMP re-dials.

    Absence of a verdict is not a verdict. When `renderer_ok` is missing the
    rule does nothing at all — no failure counted, no recovery declared. That is
    the state whenever `probe_content` bailed out early (the API is unreachable,
    which is already recorded as a content outage) and whenever it was never
    called (OBS is down, recorded as its own outage). Forcing `True` there
    instead would let a dead API *close* an open renderer outage — `tick` runs
    the content check first, so the same tick would open a content outage and
    then emit the `stream_started` that closes it — understating downtime,
    which is the direction that flatters.

    Like `_check_content`, this never triggers a restart. Task 16 adds the
    recovery action; this one records the truth.
    """
    healthy = probe.get("renderer_ok")
    if healthy is None:
        return []

    # KI-082: a room that is not on program is not dark air. Its page is
    # paused by OBS, so "frozen" is what a healthy one reports — judged anyway,
    # every director switch away from world-focus became a false severity-5
    # `stream_dropped` that the director then spoke on air. No verdict, the same
    # as an unreadable probe; an unreadable program scene (None) is the same
    # again. Failures reset, because two in one visit and one in the next are
    # not three consecutive failures of a room on screen. An outage already
    # open stays open (and unrefreshed) until the room is back and healthy —
    # the direction that does not flatter.
    if probe.get("program_scene") not in config.renderer_scenes:
        state.renderer_off_air = True
        state.renderer_failures = 0
        return []
    if state.renderer_off_air:
        state.renderer_off_air = False
        state.renderer_on_air_at = now
    if (
        not healthy
        and state.renderer_on_air_at is not None
        and now - state.renderer_on_air_at < config.renderer_on_air_grace_seconds
    ):
        return []

    if healthy:
        state.renderer_failures = 0
        if not state.renderer_ok:
            payload = {"reason": "renderer_restored"}
            if state.renderer_down_since is not None:
                payload["outage_seconds"] = round(now - state.renderer_down_since, 1)
                state.renderer_down_since = None
            if state.renderer_refreshed_at is not None:
                payload["refreshed"] = True
                # Re-arm the cheap fix: once per outage, not once per process.
                state.renderer_refreshed_at = None
            # The retry ceiling is per-outage too — a recovery (however it
            # happened) means the NEXT outage starts with a clean budget.
            state.renderer_refresh_attempts = 0
            state.renderer_ok = True
            return [("record", "stream_started", payload)]
        return []

    state.renderer_failures += 1
    actions: list[tuple] = []
    if (
        state.renderer_ok
        and state.renderer_failures >= config.renderer_failures_before_drop
    ):
        state.renderer_ok = False
        state.renderer_down_since = now
        actions.append(
            (
                "record",
                "stream_dropped",
                {
                    "reason": "renderer_blank",
                    "detail": probe.get("renderer_detail", "unknown"),
                    "consecutive_failures": state.renderer_failures,
                },
            )
        )

    # The cheapest thing that could work, once per outage. A blank page usually
    # recovers from a reload, and a reload costs the stream nothing that is
    # currently working — unlike an OBS relaunch, which takes the encoder, every
    # other source and the RTMP session with it. Latched, because a page that is
    # broken rather than stuck would otherwise be reloaded every 30s forever:
    # KI-015's shape, the recovery becoming the fault.
    #
    # Deliberately NOT inside the branch above. The latch is cleared when a
    # press fails (see `execute_actions`), and the branch above runs once per
    # outage — so a refresh that never happened could never be retried from
    # there, and one transient obs-websocket error would cost the whole outage
    # its cheap fix. Here, an outage with a spent latch re-offers exactly when
    # the attempt did not land.
    #
    # But a PERMANENTLY failing press (renamed source, an obs-websocket that
    # never stops flapping) would re-offer every single tick for the rest of
    # the outage with no ceiling on the latch alone — a new client built and
    # an exception logged every 30s against a fault that was never going to
    # clear. `max_renderer_refresh_attempts` bounds it; past the cap the
    # outage is still recorded and still recovers on its own, it just stops
    # being hammered with reload attempts that keep not landing.
    if (
        not state.renderer_ok
        and state.renderer_refreshed_at is None
        and state.renderer_refresh_attempts < config.max_renderer_refresh_attempts
    ):
        state.renderer_refreshed_at = now
        state.renderer_refresh_attempts += 1
        actions.append(("refresh_source", config.renderer_source))
    return actions


def _restart_allowed(
    state: WatchdogState, config: WatchdogConfig, now: float
) -> bool:
    return (
        state.last_restart_at is None
        or now - state.last_restart_at >= config.restart_cooldown_seconds
    )


def note_relaunch_result(
    state: WatchdogState, ok: bool, config: WatchdogConfig
) -> list[tuple]:
    """Fold a relaunch outcome into the state (KI-015). Pure.

    The watchdog used to fire a `Popen` and assume it worked. On 2026-08-02 it
    logged "OBS unreachable — relaunching" every 5 minutes for hours while no
    OBS process ever appeared, and nothing said so anywhere a report could see:
    a soak would have recorded a permanent outage with no cause. A streak of
    failures now reaches the world log exactly once.
    """
    if ok:
        state.failed_relaunches = 0
        return []
    state.failed_relaunches += 1
    if state.failed_relaunches == config.escalate_after_failed_relaunches:
        return [
            (
                "record",
                "stream_dropped",
                {
                    "reason": "obs_relaunch_failing",
                    "attempts": state.failed_relaunches,
                },
            )
        ]
    return []
