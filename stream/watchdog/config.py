"""Watchdog configuration and state (restructure P4).

The thresholds, the state record the decision loop folds, and `seed_state`: what a
restarted process believes before its first tick (KI-034, KI-038, KI-039).
"""

from dataclasses import dataclass

from stream.obs import scene as stream_scene


@dataclass(frozen=True)
class WatchdogConfig:
    poll_seconds: float = 30.0
    # A sustained encoder-skip ratio is an ENCODING symptom, not a bandwidth
    # one (KI-032): it comes from output_skipped_frames. Record it, never
    # restart — a restart makes either fault worse.
    dropped_ratio_threshold: float = 0.05
    # KI-032: the network signal the skip rule was misread as. OBS derives
    # output_congestion (0.0-1.0) from actual RTMP drops, so this is the rule
    # that can genuinely see "insufficient bandwidth/connection stalls".
    congestion_threshold: float = 0.3
    # Max one restart attempt per cooldown window — no flapping.
    restart_cooldown_seconds: float = 300.0
    # KI-017: every modal on the startup path is a permanent stall for an
    # unattended stream. `--disable-missing-files-check` suppresses one of
    # them; the crash prompt is a file, not a flag (see clear_crash_sentinel).
    obs_command: tuple = (
        "obs",
        "--startstreaming",
        "--minimize-to-tray",
        "--disable-missing-files-check",
    )
    # KI-015: how long to wait for a relaunched OBS to answer its websocket
    # before calling the attempt failed. OBS takes a few seconds to boot and
    # load a scene collection full of browser sources.
    relaunch_verify_seconds: float = 25.0
    relaunch_poll_seconds: float = 2.0
    # Consecutive failed relaunches before the world log is told *why* the
    # stream isn't coming back. Once per streak — silence was the bug, spam
    # is not the fix.
    escalate_after_failed_relaunches: int = 3
    # KI-017: how long to wait for a terminated OBS to really be gone before
    # escalating to SIGKILL. Launching while one is still shutting down makes
    # OBS pop a modal "already running" dialog that waits for a human.
    obs_terminate_grace_seconds: float = 10.0
    obs_terminate_poll_seconds: float = 1.0
    # KI-021: a ratio needs a denominator. OBS's frame counters are PER OUTPUT
    # SESSION, so a reconnect zeroes them — and one skipped frame against a
    # 20-frame total reads as 5% and fires a spurious dropped_frames event on
    # every single reconnect. ~1 minute of video at 30fps before the rule may
    # speak.
    min_frames_for_ratio: int = 1800
    # KI-024: the health of the CONTENT is not the health of the OUTPUT. OBS can
    # stream a dead API's error pages for 12 hours at "100% uptime".
    content_health_url: str = "http://127.0.0.1:8000/health"
    content_timeout_seconds: float = 5.0
    # Debounce: a single 30s blip recorded as an outage makes the uptime number
    # less believable, which is the opposite of the point. Three consecutive
    # failures (~90s) is a real outage, not a restart.
    content_failures_before_drop: int = 3
    # KI-046: a renderer that fails to boot is invisible to every other check —
    # OBS reported `streaming: true` at a 0.007% drop ratio and /health was
    # green for the two hours a white frame went out. `/health`'s `data.renderer`
    # answers for it now; this is the host whose verdict is read.
    #
    # ONE host, named here, never the fleet-wide `data.renderer.healthy`. That
    # flag folds every page that has ever posted a beat and is documented as
    # advisory for exactly that reason: a developer tab on localhost:8000 that
    # beats once and closes goes stale at 45s and lingers until it is pruned at
    # 600s, dragging the fleet verdict false for up to nine minutes while every
    # on-air shard is fine. A watchdog reading it would write a `renderer_blank`
    # row into an append-only log on a healthy stream (the KI-038 class of bug).
    #
    # `None` — the default, and the state of every deployment until an operator
    # sets it — makes the probe decline to answer at all: no `renderer_ok` key,
    # so `_check_renderer` counts nothing and records nothing. The fleet verdict
    # is NOT used as a fallback; it is advisory, and nothing the probe returns
    # is. An unconfigured watchdog therefore does not guard the room at all:
    # setting this is what arms KI-046's guard, and a silent half-guard that
    # cried wolf would be worse than an unarmed one.
    #
    # The on-air value comes from the environment because it is deployment
    # configuration: `world-room` is sharded onto 127.0.0.4:8000 by
    # stream/obs/scene.py (KI-013), and **if that sharding changes this must
    # change with it**. Set WATCHDOG_RENDERER_HOST in the watchdog's `.env`
    # (its systemd unit reads that file).
    renderer_host: str | None = None
    # Same debounce reasoning as content: three consecutive failures (~90s at a
    # 30s poll) is a real outage. It doubles as the grace period — the page
    # beats every 15s, so no restart of the API, OBS or the watchdog can leave a
    # gap long enough to manufacture an outage.
    renderer_failures_before_drop: int = 3
    # KI-082: the scenes in which `renderer_source` is on screen. OBS pauses a
    # browser source's drawing whenever its scene is off program — `shutdown:
    # False` keeps the page loaded, not rendering — so outside these scenes a
    # frozen frame counter is the expected state of a healthy page, and the
    # rule has no opinion. Pinned to stream_scene.py's spec by test.
    renderer_scenes: frozenset[str] = frozenset({stream_scene.SCENE_WORLD})
    # And after the room comes back on program, one poll before a failure
    # counts: the page resumes at once, but its next heartbeat can be 15s away,
    # so the first probe can still read the pre-pause beat as frozen.
    renderer_on_air_grace_seconds: float = 30.0
    # The browser source Task 16 reloads to recover the room. Declared with the
    # rule that decides it; nothing reads it yet.
    renderer_source: str = "world-room"
    # KI-046's self-heal is "once per outage" only when the press SUCCEEDS —
    # a press that throws (a renamed source, a flapping obs-websocket) clears
    # the latch in execute_actions so the outage can try again, and without a
    # ceiling that retry fires every poll for the entire outage: a new
    # websocket client built and an exception logged every 30s against a
    # fault that was never going to clear itself. Capped, not uncapped-but-rare.
    max_renderer_refresh_attempts: int = 3


@dataclass
class WatchdogState:
    obs_up: bool = True
    streaming: bool = False
    last_restart_at: float | None = None
    down_since: float | None = None
    dropped_flagged: bool = False
    # KI-032: tracked separately from dropped_flagged — an overloaded encoder
    # on a clean link and a clean encoder on a congested link are different
    # faults, and either can start or clear while the other persists.
    congestion_flagged: bool = False
    failed_relaunches: int = 0
    # B10: is the standby card currently on air? Switching is done on
    # *transitions* only — the director owns the scene while the stream is
    # healthy, and a watchdog that re-asserted a scene every tick would fight
    # it for control.
    on_standby: bool = False
    # KI-021: last seen frame counters, for detecting the reset that an RTMP
    # reconnect causes. A *decrease* is the one unambiguous signal that a new
    # output session began, and it needs nothing new from OBS.
    last_total_frames: int | None = None
    last_skipped_frames: int = 0
    reconnecting: bool = False
    # KI-024: content health is tracked separately from output health, because
    # they fail independently — that is the whole bug.
    content_ok: bool = True
    content_failures: int = 0
    content_down_since: float | None = None
    # KI-046: and renderer health is tracked separately again — the room can be
    # blank while the output is live and the content is reachable. Starting
    # `renderer_ok=True` with zero failures is what makes the debounce a grace
    # period for a restarted watchdog.
    renderer_ok: bool = True
    renderer_failures: int = 0
    renderer_down_since: float | None = None
    # When the source was last reloaded in the current outage, and `None` once
    # it recovers. This IS the rate limit: one refresh per outage — but only
    # while the press keeps succeeding; a failing press clears it back to
    # `None` (see execute_actions) so the outage can try again.
    renderer_refreshed_at: float | None = None
    # How many times THIS outage has offered a refresh, success or failure —
    # the ceiling on the retry `renderer_refreshed_at` alone cannot cap once
    # the press itself is what's failing. Reset to 0 on recovery, same as
    # `renderer_refreshed_at`.
    renderer_refresh_attempts: int = 0
    # KI-082: whether the last renderer verdict found the room off program, and
    # when it was last seen coming back — the start of its grace poll.
    renderer_off_air: bool = False
    renderer_on_air_at: float | None = None


def seed_state(probe: dict, program_scene: str | None = None) -> WatchdogState:
    """The state a starting watchdog should already be in (KI-038). Pure.

    `WatchdogState` defaults to `streaming=False`, which is an assumption, not
    an observation — and OBS outlives a watchdog restart. So the first tick of
    a new process against a stream that had been live for 23 hours read as a
    live edge and wrote `stream_started` into an append-only log; it went out on
    the events rail as "stream went live". Uptime survives the ordinary case (a
    start with no open outage closes nothing), but a restart *during* a real
    outage closes that outage early and understates downtime — the direction
    that flatters.

    Only `streaming` is seeded. `obs_up` deliberately keeps its default: an OBS
    that will not answer is a true statement about now, whenever the outage
    began, and suppressing that would trade a false positive for a silence.

    Same family as KI-033 (the director re-announced its backlog) and KI-034
    (it assumed the scene it was on): state rebuilt on restart from an
    assumption rather than from the world.

    `on_standby` is seeded the same way, from what OBS is *showing* (KI-039).
    B10's hand-back is gated on that flag, so a fresh process defaulting it to
    False emits no switch and leaves the card up on a healthy stream. `None`
    (OBS wouldn't say) is treated as "not the card": a spurious switch to
    chart-focus would take the program off whatever the director had chosen.

    Every field in a restarted state machine is either an observation or a
    latent KI. `obs_up` is the deliberate exception, above.
    """
    return WatchdogState(
        streaming=bool(probe.get("reachable")) and bool(probe.get("streaming")),
        on_standby=program_scene == stream_scene.SCENE_STANDBY,
    )
