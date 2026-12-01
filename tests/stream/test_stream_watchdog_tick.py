"""Watchdog state machine — pure tick() function, no OBS, no clock, no DB.

Restructure P4 split the old test_stream_watchdog.py by the module under test: this
file holds the decision loop (`stream/watchdog/tick.py`, `config.py`) and the
tests of the runner wiring that sit with the seed-state ones.
"""

from datetime import datetime, timedelta, timezone

import pytest
from _watchdog_fakes import _ROOM_ON_AIR, CFG, _actions_of, _blank_probe

from stream.obs.scene import SCENE_CHART, SCENE_STANDBY
from stream.watchdog.config import WatchdogConfig, WatchdogState, seed_state
from stream.watchdog.tick import note_relaunch_result, tick


def test_obs_down_records_drop_and_relaunches():
    state = WatchdogState(obs_up=True, streaming=True)
    state, actions = tick({"reachable": False}, state, CFG, now=1000.0)
    assert ("relaunch_obs",) in actions
    records = _actions_of(actions, "record")
    assert records and records[0][1] == "stream_dropped"
    assert state.obs_up is False and state.streaming is False


def _polls_inside_cooldown(cfg=CFG):
    """Every poll offset (seconds after a restart) strictly inside the cooldown."""
    return [
        i * cfg.poll_seconds
        for i in range(1, int(cfg.restart_cooldown_seconds // cfg.poll_seconds))
    ]


def test_a_relaunch_stamps_its_own_cooldown_and_the_next_polls_respect_it():
    # F2 (audit 4): the earlier restart-storm test (folded into this one)
    # SEEDED last_restart_at by hand, so a tick that never stamps it (a
    # relaunch on every 30 s poll, i.e. an OBS restart storm on air) stayed
    # green. Here the stamp is written by tick itself and a later tick reads
    # it. The origin is a real-looking monotonic reading, not 0.
    t0 = 1_054_798.5
    state = WatchdogState(obs_up=True, streaming=True)
    state, actions = tick({"reachable": False}, state, CFG, now=t0)
    assert actions.count(("relaunch_obs",)) == 1
    assert state.last_restart_at == t0, "tick must stamp the restart it issued"

    for offset in _polls_inside_cooldown():
        state, actions = tick({"reachable": False}, state, CFG, now=t0 + offset)
        assert _actions_of(actions, "relaunch_obs") == [], (
            f"relaunched again {offset}s into the cooldown"
        )
    assert state.last_restart_at == t0, "a suppressed poll must not move the stamp"

    # Exactly one cooldown later it is allowed, once, and re-stamps.
    t1 = t0 + CFG.restart_cooldown_seconds
    state, actions = tick({"reachable": False}, state, CFG, now=t1)
    assert actions.count(("relaunch_obs",)) == 1
    assert state.last_restart_at == t1
    state, actions = tick(
        {"reachable": False}, state, CFG, now=t1 + CFG.poll_seconds
    )
    assert _actions_of(actions, "relaunch_obs") == []


def test_a_start_stream_stamps_its_own_cooldown_and_the_next_polls_respect_it():
    # F2 (audit 4), the start_stream half: OBS answers but the output is not
    # live. Same shape as above, so a dropped stamp at the second call site
    # (not just the relaunch one) also goes red.
    t0 = 1_054_798.5
    off_air = {"reachable": True, "streaming": False, "dropped_ratio": 0.0}
    state = WatchdogState(obs_up=True, streaming=True)
    state, actions = tick(off_air, state, CFG, now=t0)
    assert actions.count(("start_stream",)) == 1
    assert state.last_restart_at == t0, "tick must stamp the restart it issued"

    for offset in _polls_inside_cooldown():
        state, actions = tick(off_air, state, CFG, now=t0 + offset)
        assert _actions_of(actions, "start_stream") == [], (
            f"restarted the stream again {offset}s into the cooldown"
        )
    assert state.last_restart_at == t0, "a suppressed poll must not move the stamp"

    t1 = t0 + CFG.restart_cooldown_seconds
    state, actions = tick(off_air, state, CFG, now=t1)
    assert actions.count(("start_stream",)) == 1
    assert state.last_restart_at == t1
    state, actions = tick(off_air, state, CFG, now=t1 + CFG.poll_seconds)
    assert _actions_of(actions, "start_stream") == []


@pytest.mark.parametrize("down_probe,elapsed", [
    # F2 sibling (audit 4): test_obs_recovery... SEEDS down_since=900.0, so a tick
    # never stamping it (recovery_seconds absent on stream_started) stayed green.
    pytest.param(
        {"reachable": False}, 100.0,
        id="tick_stamps_down_since_when_obs_disappears_and_recovery_reads_it",
    ),
    # F2 sibling (audit 4), the stream_stopped call site of the same stamp.
    pytest.param(
        {"reachable": True, "streaming": False, "dropped_ratio": 0.0}, 90.0,
        id="tick_stamps_down_since_when_the_stream_stops_and_recovery_reads_it",
    ),
])
def test_down_since_stamp_and_recovery(down_probe, elapsed):
    t0 = 1_054_798.5
    state = WatchdogState(obs_up=True, streaming=True)
    state, _ = tick(down_probe, state, CFG, now=t0)
    assert state.down_since == t0
    live = {"reachable": True, "streaming": True, "dropped_ratio": 0.0}
    state, actions = tick(live, state, CFG, now=t0 + elapsed)
    records = _actions_of(actions, "record")
    assert records[0][1] == "stream_started"
    assert records[0][2]["recovery_seconds"] == elapsed
    assert state.down_since is None


def test_obs_recovery_rebuilds_scene_then_streaming_records_started():
    state = WatchdogState(obs_up=False, streaming=False, down_since=900.0)
    probe = {"reachable": True, "streaming": True, "dropped_ratio": 0.0}
    state, actions = tick(probe, state, CFG, now=1000.0)
    assert ("rebuild_scene",) in actions
    records = _actions_of(actions, "record")
    assert records[0][1] == "stream_started"
    assert records[0][2]["recovery_seconds"] == 100.0
    assert state.obs_up and state.streaming


def test_stream_stopped_underneath_us_records_stopped_and_restarts():
    # KI-008: an unexpected live->inactive transition is recorded as a truthful
    # stream_stopped (world shows "down"/idle, not "dropped — recovering"),
    # exactly once, while the watchdog still tries to bring the stream back.
    state = WatchdogState(obs_up=True, streaming=True)
    probe = {"reachable": True, "streaming": False, "dropped_ratio": 0.0}
    state, actions = tick(probe, state, CFG, now=1000.0)
    records = _actions_of(actions, "record")
    assert [r[1] for r in records] == ["stream_stopped"]
    assert records[0][2]["reason"] == "output_inactive"
    assert ("start_stream",) in actions
    assert state.streaming is False
    # Once per transition: a second still-inactive tick records nothing new
    # (the world isn't told "stopped" over and over).
    _, again = tick(probe, state, CFG, now=1030.0)
    assert _actions_of(again, "record") == []
    # ...and nor is the restart repeated: the first tick stamped the cooldown.
    assert _actions_of(again, "start_stream") == []


def test_dropped_frames_records_event_but_never_restarts():
    state = WatchdogState(obs_up=True, streaming=True)
    # total_frames is not decoration: since KI-021 the rule refuses to speak
    # until its denominator is real, because a reconnect resets the counters and
    # a handful of frames makes any ratio look catastrophic.
    probe = {
        "reachable": True, "streaming": True, "dropped_ratio": 0.09,
        "total_frames": 100_000, "skipped_frames": 9_000,
    }
    state, actions = tick(probe, state, CFG, now=1000.0)
    records = _actions_of(actions, "record")
    assert records and records[0][1] == "stream_dropped"
    # KI-032: renamed for what it measures — output_skipped_frames is encoder
    # lag, not bandwidth loss. History keeps "dropped_frames" and
    # STREAM_DEGRADED_REASONS still accepts it.
    assert records[0][2]["reason"] == "encoder_overloaded"
    assert _actions_of(actions, "relaunch_obs") == []
    assert _actions_of(actions, "start_stream") == []
    # flag latches: no repeat while the ratio stays high
    state, actions = tick(probe, state, CFG, now=1030.0)
    assert _actions_of(actions, "record") == []
    # ratio recovers → latch resets
    ok = {"reachable": True, "streaming": True, "dropped_ratio": 0.0}
    state, _ = tick(ok, state, CFG, now=1060.0)
    state, actions = tick(probe, state, CFG, now=1090.0)
    assert _actions_of(actions, "record")


def test_cold_start_not_streaming_starts_stream():
    state = WatchdogState()  # obs_up=True, streaming=False
    probe = {"reachable": True, "streaming": False, "dropped_ratio": 0.0}
    state, actions = tick(probe, state, CFG, now=1000.0)
    assert ("start_stream",) in actions
    assert _actions_of(actions, "record") == []  # nothing died; nothing to record


# --- B10: standby card instead of a frozen frame ---

def _switches(actions):
    return [a for a in actions if a[0] == "switch_scene"]


def test_stream_going_inactive_shows_the_standby_card():
    """A viewer must never sit looking at a frozen frame while the watchdog
    restarts the output."""
    state = WatchdogState(obs_up=True, streaming=True)
    _s, actions = tick({"reachable": True, "streaming": False}, state, CFG, now=100.0)
    assert ("switch_scene", SCENE_STANDBY) in actions
    assert state.on_standby is True


def test_standby_is_sent_once_not_every_tick():
    """The director owns the scene while the stream is healthy. A watchdog that
    re-asserts a scene every tick would fight it for control."""
    state = WatchdogState(obs_up=True, streaming=True)
    _s, first = tick({"reachable": True, "streaming": False}, state, CFG, now=100.0)
    _s, second = tick({"reachable": True, "streaming": False}, state, CFG, now=130.0)
    assert len(_switches(first)) == 1
    assert _switches(second) == []


def test_recovery_hands_the_scene_back_exactly_once():
    state = WatchdogState(obs_up=True, streaming=True)
    tick({"reachable": True, "streaming": False}, state, CFG, now=100.0)
    _s, recovered = tick({"reachable": True, "streaming": True}, state, CFG, now=160.0)
    assert ("switch_scene", SCENE_CHART) in recovered
    assert state.on_standby is False
    # and from here the director is in charge again
    _s, healthy = tick({"reachable": True, "streaming": True}, state, CFG, now=190.0)
    assert _switches(healthy) == []


def test_dropped_frames_never_shows_standby():
    """Degraded is not down — the stream is live and watchable, and swapping to
    a 'reconnecting' card would be a lie (same rule as soak_report's uptime)."""
    state = WatchdogState(obs_up=True, streaming=True)
    _s, actions = tick(
        {"reachable": True, "streaming": True, "dropped_ratio": 0.5},
        state,
        CFG,
        now=100.0,
    )
    assert _switches(actions) == []
    assert state.on_standby is False


def test_unreachable_obs_asks_for_no_scene_switch():
    """There is nothing to switch: the switch would be issued at an OBS that
    isn't answering, and every action in that tick would fail."""
    state = WatchdogState(obs_up=True, streaming=True)
    _s, actions = tick({"reachable": False}, state, CFG, now=100.0)
    assert _switches(actions) == []


# --- KI-015: a relaunch that produces no OBS must be noticed ---

def test_successful_relaunch_clears_the_failure_streak():
    state = WatchdogState(failed_relaunches=2)
    assert note_relaunch_result(state, True, WatchdogConfig()) == []
    assert state.failed_relaunches == 0


def test_repeated_failed_relaunches_escalate_exactly_once():
    """KI-015: the watchdog logged 'OBS unreachable — relaunching' every 5
    minutes for hours while no OBS ever appeared, and nothing in the world log
    said so — the soak report would show a permanent outage with no cause.
    Escalate once per streak: silence is the bug, spam is not the fix."""
    config = WatchdogConfig(escalate_after_failed_relaunches=3)
    state = WatchdogState()
    assert note_relaunch_result(state, False, config) == []   # 1
    assert note_relaunch_result(state, False, config) == []   # 2
    escalation = note_relaunch_result(state, False, config)   # 3 -> escalate
    assert escalation == [
        ("record", "stream_dropped",
         {"reason": "obs_relaunch_failing", "attempts": 3}),
    ]
    assert note_relaunch_result(state, False, config) == []   # 4, no repeat


# --- KI-021: the RTMP reconnect nothing could see -------------------------
#
# YouTube dropped the ingest 3x in 26h. OBS re-dialled each time in ~2.5s while
# keeping output_active TRUE, so tick() saw no transition, no stream_stopped was
# recorded, and the report read 100% across a night with three real gaps.

def _live(**over):
    probe = {
        "reachable": True,
        "streaming": True,
        "dropped_ratio": 0.0,
        "total_frames": 100_000,
        "skipped_frames": 0,
        "reconnecting": False,
        "congestion": 0.0,
        "content_ok": True,
    }
    probe.update(over)
    return probe


def test_frame_counter_reset_is_recorded_as_a_reconnect():
    # The usual case: the whole reconnect happens between two 30s polls, so the
    # only trace left is that the per-session counters restarted from ~zero.
    state = WatchdogState(obs_up=True, streaming=True)
    state, _ = tick(_live(total_frames=58_031, skipped_frames=399), state, CFG, 1000.0)
    state, actions = tick(_live(total_frames=420, skipped_frames=0), state, CFG, 1030.0)
    records = _actions_of(actions, "record")
    assert [r[1] for r in records] == ["stream_reconnected"]
    payload = records[0][2]
    assert payload["detected"] == "frame_counter_reset"
    # The pre-reset numbers are stamped into the append-only log, not carried in
    # memory: a watchdog restart would zero in-memory totals, which is the very
    # class of problem being fixed.
    assert payload["frames_before"] == 58_031
    assert payload["skipped_before"] == 399
    assert payload["skipped_ratio_before"] == round(399 / 58_031, 4)


def test_obs_reconnecting_flag_is_recorded_once_not_twice():
    # The lucky case: we poll mid-reconnect. It must not then be recorded a
    # SECOND time when the counters reset on the following tick.
    state = WatchdogState(obs_up=True, streaming=True)
    state, _ = tick(_live(total_frames=58_031, skipped_frames=399), state, CFG, 1000.0)
    state, actions = tick(
        _live(reconnecting=True, total_frames=58_031), state, CFG, 1030.0
    )
    assert [r[1] for r in _actions_of(actions, "record")] == ["stream_reconnected"]
    assert _actions_of(actions, "record")[0][2]["detected"] == "obs_reconnecting"
    state, actions = tick(_live(total_frames=60), state, CFG, 1060.0)
    assert _actions_of(actions, "record") == []
    # ...and the detector re-arms for the next, genuinely separate, reconnect.
    state, _ = tick(_live(total_frames=9_000), state, CFG, 1090.0)
    state, actions = tick(_live(total_frames=12), state, CFG, 1120.0)
    assert [r[1] for r in _actions_of(actions, "record")] == ["stream_reconnected"]


def test_a_normally_rising_counter_is_not_a_reconnect():
    state = WatchdogState(obs_up=True, streaming=True)
    state, _ = tick(_live(total_frames=1_000), state, CFG, 1000.0)
    state, actions = tick(_live(total_frames=1_900), state, CFG, 1030.0)
    assert _actions_of(actions, "record") == []


def test_dropped_frame_rule_waits_for_a_real_denominator():
    # Right after a reconnect one skipped frame against a 20-frame total reads
    # as 5% — so the rule most likely to fire is the one whose counter was just
    # reset by the event that would trigger it.
    state = WatchdogState(obs_up=True, streaming=True, last_total_frames=20)
    state, actions = tick(
        _live(total_frames=20, skipped_frames=1, dropped_ratio=0.05), state, CFG, 1000.0
    )
    assert [r[1] for r in _actions_of(actions, "record")] == []
    assert state.dropped_flagged is False
    # Once the denominator is real, the same ratio does fire.
    state, actions = tick(
        _live(total_frames=CFG.min_frames_for_ratio, skipped_frames=200,
              dropped_ratio=0.09, congestion=0.4),
        state, CFG, 1030.0,
    )
    records = _actions_of(actions, "record")
    # KI-032: congestion 0.4 is over its own threshold, so the independent
    # network rule fires here too — this test is about the encoder rule's
    # denominator, so pick that record out rather than asserting on the count.
    assert [r[1] for r in records] == ["stream_dropped", "stream_dropped"]
    encoder = [r[2] for r in records if r[2]["reason"] == "encoder_overloaded"]
    assert len(encoder) == 1, (
        "the encoder rule stayed silent once its denominator was real"
    )
    assert encoder[0]["congestion"] == 0.4


def test_reconnect_accrues_no_downtime_and_leaves_the_room_live():
    # The blocker this fix could have introduced: state.streaming never went
    # False, so no stream_started follows to clear a "down" — putting a
    # reconnect in the down branch would leave /world showing a dead stream
    # forever, on a stream that never stopped.
    from world.state import empty_state, fold_event

    state = empty_state()
    for event in (
        {"occurred_at": "2026-08-20T00:00:00+00:00", "event_type": "stream_started",
         "severity": 1.0, "payload": {}},
        {"occurred_at": "2026-08-20T01:00:00+00:00", "event_type": "stream_reconnected",
         "severity": 3.0, "payload": {"detected": "frame_counter_reset"}},
    ):
        state = fold_event(state, event)
    assert state["stream"]["state"] == "live"
    assert state["stream"]["reconnects"] == 1
    assert state["history"]["downtime_seconds"] == 0.0
    assert state["history"]["outages"] == 0


# --- KI-024: a stream that is up in front of a stack that is gone ---------

def test_content_outage_is_recorded_as_downtime_after_debounce():
    state = WatchdogState(obs_up=True, streaming=True, last_total_frames=100_000)
    bad = _live(content_ok=False, content_detail="ConnectionRefusedError: 5432")
    # Debounced: a single 30s blip is not an outage, and recording it as one
    # makes the uptime number less believable rather than more.
    for i in range(CFG.content_failures_before_drop - 1):
        state, actions = tick(bad, state, CFG, 1000.0 + i * 30)
        assert _actions_of(actions, "record") == []
    state, actions = tick(bad, state, CFG, 1090.0)
    records = _actions_of(actions, "record")
    assert [r[1] for r in records] == ["stream_dropped"]
    assert records[0][2]["reason"] == "content_unreachable"
    assert "5432" in records[0][2]["detail"]
    assert state.content_ok is False
    # Recorded once per outage, not once per tick for 12 hours.
    state, actions = tick(bad, state, CFG, 1120.0)
    assert _actions_of(actions, "record") == []
    # OBS is streaming happily throughout — no restart, because relaunching OBS
    # cannot fix a dead Postgres and compose already restarts the containers.
    assert _actions_of(actions, "relaunch_obs") == []
    assert _actions_of(actions, "start_stream") == []


def test_content_recovery_closes_the_outage():
    state = WatchdogState(
        obs_up=True, streaming=True, last_total_frames=100_000,
        content_ok=False, content_failures=5, content_down_since=1000.0,
    )
    state, actions = tick(_live(), state, CFG, 1600.0)
    records = _actions_of(actions, "record")
    assert [r[1] for r in records] == ["stream_started"]
    assert records[0][2]["reason"] == "content_restored"
    assert records[0][2]["outage_seconds"] == 600.0
    assert state.content_ok is True


def test_content_outage_is_downtime_not_degraded():
    # The KI-024 window scored ~100% because nothing could be written. Now that
    # it is written, it must land in the fold as real downtime — a stream whose
    # pages cannot reach their API is pushing pixels at nobody.
    from stream.soak_report import compute_uptime

    start = datetime(2026, 8, 20, tzinfo=timezone.utc)
    report = compute_uptime(
        [
            {"occurred_at": "2026-08-20T01:00:00+00:00", "event_type": "stream_dropped",
             "payload": {"reason": "content_unreachable"}},
            {"occurred_at": "2026-08-20T13:00:00+00:00", "event_type": "stream_started",
             "payload": {"reason": "content_restored"}},
        ],
        start, start + timedelta(hours=24),
    )
    assert report["downtime_seconds"] == 12 * 3600
    assert report["uptime_pct"] == 50.0
    assert report["outages"][0]["reason"] == "content_unreachable"


def test_reconnects_are_counted_next_to_uptime_and_cost_no_downtime():
    from stream.soak_report import compute_uptime

    start = datetime(2026, 8, 20, tzinfo=timezone.utc)
    report = compute_uptime(
        [
            {"occurred_at": f"2026-08-20T0{h}:00:00+00:00",
             "event_type": "stream_reconnected", "payload": {}}
            for h in (1, 3, 5)
        ],
        start, start + timedelta(hours=24),
    )
    assert report["reconnects"] == 3
    assert report["uptime_pct"] == 100.0  # honest: 100% up, AND 3 reconnects


def test_a_reconnect_reacts_more_quietly_than_the_stream_going_down():
    """Severity orders the log; the TIER is what the room and the rail react
    to, and the two are allowed to disagree. On the stream family's shared cuts
    a reconnect's 3.0 rendered tier 2 ("major") — a 2.5s blink that had already
    healed itself swelling harder than the stream actually stopping. That is
    KI-019's shape: the number was right and what it rendered as was not."""
    from stream.obs.events import SEVERITIES
    from world.state import severity_tier

    reconnected = severity_tier("stream_reconnected", SEVERITIES["stream_reconnected"])
    stopped = severity_tier("stream_stopped", SEVERITIES["stream_stopped"])
    dropped = severity_tier("stream_dropped", SEVERITIES["stream_dropped"])
    assert reconnected <= stopped, "a self-healed blink out-shouts a real stop"
    assert reconnected < dropped
    assert SEVERITIES["stream_reconnected"] > SEVERITIES["stream_stopped"]


# --- KI-035: the watchdog's own recovery faked an ingest reconnect ---------
#
# KI-021's frame-counter-reset detector is unambiguous about a *new session*
# and says nothing about *why*. An OBS relaunch starts one too, and zeroes the
# same counter — so the soak's injected kill recorded stream_started and
# stream_reconnected 8ms apart, with frames_before from the dead process.

def test_a_relaunched_obs_is_not_an_rtmp_reconnect():
    state = WatchdogState(obs_up=True, streaming=True)
    probe = _live(total_frames=1_117_475, skipped_frames=12)
    state, _ = tick(probe, state, CFG, 1000.0)
    state, _ = tick({"reachable": False}, state, CFG, 1030.0)
    state, actions = tick(_live(total_frames=420), state, CFG, 1068.4)
    assert [r[1] for r in _actions_of(actions, "record")] == ["stream_started"]


def test_the_reconnect_detector_re_arms_after_a_relaunch():
    """The fix must seed the counter on the new process, not switch the
    detector off — the next genuine re-dial still has to be seen."""
    state = WatchdogState(obs_up=True, streaming=True)
    state, _ = tick(_live(total_frames=1_117_475), state, CFG, 1000.0)
    state, _ = tick({"reachable": False}, state, CFG, 1030.0)
    state, _ = tick(_live(total_frames=420), state, CFG, 1068.4)
    state, actions = tick(_live(total_frames=8), state, CFG, 1100.0)
    records = _actions_of(actions, "record")
    assert [r[1] for r in records] == ["stream_reconnected"]
    assert records[0][2]["frames_before"] == 420


# --- KI-038: a watchdog restart announced a stream that never stopped ------
#
# WatchdogState defaults to streaming=False, so the first tick of a new process
# against a stream that had been live for 23 hours read as a live-edge and wrote
# `stream_started` into an append-only log. It went out on the events rail as
# "stream went live · 43s ago". Uptime is unaffected in the ordinary case — a
# start with no open outage closes nothing — but a watchdog restart *during* a
# real outage would close that outage early and understate downtime, which is
# the direction that flatters. Same family as KI-033 and KI-034: state rebuilt
# on restart from an assumption instead of from the world.

def test_a_watchdog_restart_does_not_announce_a_stream_that_never_stopped():
    state = seed_state(_live(total_frames=2_569_432))
    state, actions = tick(_live(total_frames=2_569_500), state, CFG, 1000.0)
    assert _actions_of(actions, "record") == []


def test_starting_up_into_a_dead_stream_restarts_it_and_claims_nothing():
    state = seed_state(_live(streaming=False))
    state, actions = tick(_live(streaming=False), state, CFG, 1000.0)
    assert ("start_stream",) in actions
    assert _actions_of(actions, "record") == [], (
        "a stream that was already down did not just stop"
    )


def test_a_stream_that_really_starts_is_still_announced():
    state = seed_state(_live(streaming=False))
    state, actions = tick(_live(), state, CFG, 1000.0)
    assert [r[1] for r in _actions_of(actions, "record")] == ["stream_started"]


def test_an_unreachable_obs_at_startup_is_still_a_drop():
    """Seeding is about not inventing a *transition*; an OBS that will not
    answer is a true statement about now, whenever the outage began."""
    state = seed_state({"reachable": False})
    state, actions = tick({"reachable": False}, state, CFG, 1000.0)
    assert [r[1] for r in _actions_of(actions, "record")] == ["stream_dropped"]


@pytest.mark.parametrize("needle", [
    # KI-034 needed both halves: the decision and the runner calling it; a seed
    # nothing calls fixes nothing.
    pytest.param("seed_state(", id="the_runner_actually_seeds_its_state"),
    # Every field in a restarted state machine is an observation or a latent KI
    # (KI-034 director scene, KI-038 watchdog `streaming`, now `on_standby`).
    pytest.param(
        "program_scene=", id="the_runner_seeds_the_card_from_what_obs_is_showing",
    ),
    # The shard `world-room` sits on is deployment config, not a constant — if
    # stream/obs/scene.py's sharding changes, this must change with it.
    pytest.param(
        "WATCHDOG_RENDERER_HOST",
        id="the_runner_reads_the_on_air_shard_from_the_environment",
    ),
])
def test_main_runner_source_wiring(needle):
    import inspect

    from stream.watchdog.__main__ import main

    assert needle in inspect.getsource(main)


# --- KI-039: the hand-back did not survive the watchdog's own restart ------
#
# The escape hatch that hid this closed an hour before it was found. B10's
# hand-back is gated on `state.on_standby`, which a fresh process defaults to
# False — so a watchdog that restarted while the card was up, with the stream
# back before its first tick, emitted no switch. Until 696b58d the director
# rescued it by accident: it never re-read the program scene, believed it was
# on chart-focus, and its next decision moved the program off the card. Now it
# reads the scene, correctly refuses to take a scene it doesn't own, and the
# program stays on standby on a healthy stream with nobody willing to move it.

def test_a_restart_while_the_card_is_up_still_hands_the_scene_back():
    state = seed_state(_live(), program_scene=SCENE_STANDBY)
    state, actions = tick(_live(), state, CFG, 1000.0)
    assert _switches(actions) == [("switch_scene", SCENE_CHART)]


def test_the_hand_back_is_still_exactly_one_switch_after_a_restart():
    state = seed_state(_live(), program_scene=SCENE_STANDBY)
    state, _ = tick(_live(), state, CFG, 1000.0)
    state, actions = tick(_live(total_frames=100_600), state, CFG, 1030.0)
    assert _switches(actions) == [], "re-asserted the scene and fought the director"


def test_a_healthy_program_scene_seeds_no_hand_back():
    state = seed_state(_live(), program_scene=SCENE_CHART)
    state, actions = tick(_live(), state, CFG, 1000.0)
    assert _switches(actions) == []


def test_an_unreadable_program_scene_seeds_no_hand_back():
    """None means OBS wouldn't say. Assume the card is not up: a spurious
    switch to chart-focus would take the program off whatever the director had
    legitimately chosen."""
    state = seed_state(_live(), program_scene=None)
    state, actions = tick(_live(), state, CFG, 1000.0)
    assert _switches(actions) == []


# --- KI-046: a room that is not on screen is dark air ---

#
# `tick` returns `(state, actions)`. The brief's blocks called it bare and
# indexed `a[0]` over that 2-tuple, which is a TypeError on the `WatchdogState`
# it yields first — so the actions list is taken with `[1]` here. Nothing else
# about the assertions changed.


@pytest.mark.parametrize("cfg_kw,detail,times", [
    # KI-046: OBS says streaming=true, drop ratio 0.007%, and the frame is white;
    # nothing in the system could see that before this rule.
    pytest.param(
        {"renderer_failures_before_drop": 3}, "no heartbeat", (1.0, 1.0, 2.0),
        id="a_blank_renderer_is_recorded_after_the_configured_failures",
    ),
    # Guard narrowed, not disarmed: KI-046's white frame on program still records.
    pytest.param(
        {}, None, (0.0, 30.0, 60.0),
        id="a_room_blank_on_air_is_still_an_outage",
    ),
])
def test_blank_renderer_records_outage_after_threshold(cfg_kw, detail, times):
    config, state = WatchdogConfig(**cfg_kw), WatchdogState(streaming=True)
    probe = _room("world-focus", False)
    if detail is not None:
        probe["renderer_detail"] = detail
    for t in times[:-1]:
        assert not _records(tick(probe, state, config, now=t)[1])
    _s, actions = tick(probe, state, config, now=times[-1])
    (record,) = _records(actions)
    assert record[1] == "stream_dropped"
    assert record[2]["reason"] == "renderer_blank"


def test_a_recovered_renderer_closes_the_outage_with_its_duration():
    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    bad = {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
           "content_ok": True, **_ROOM_ON_AIR,
           "renderer_ok": False, "renderer_detail": "frozen"}
    good = {**bad, "renderer_ok": True}
    tick(bad, state, config, now=100.0)
    actions = tick(good, state, config, now=160.0)[1]
    recorded = [a for a in actions if a[0] == "record"]
    assert recorded[0][2]["reason"] == "renderer_restored"
    assert recorded[0][2]["outage_seconds"] == 60.0


def test_a_blank_renderer_is_not_a_degraded_notice():
    """STREAM_DEGRADED_REASONS exempts reconnects and congestion from uptime.
    A room that is not on screen is dark air, and must cost uptime."""
    from world.state import STREAM_DEGRADED_REASONS
    assert "renderer_blank" not in STREAM_DEGRADED_REASONS


def test_a_dead_api_does_not_forge_a_renderer_recovery():
    """The ordering hazard: `_check_content` runs first, so a tick that both
    opened a content outage and closed a renderer one would emit the
    `stream_started` that closes the outage the same tick just opened —
    understating downtime, the direction that flatters. No verdict means no
    change, so the renderer outage stays open until the renderer itself says
    otherwise."""
    config = WatchdogConfig(renderer_failures_before_drop=1,
                            content_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    blank = {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
             "content_ok": True, **_ROOM_ON_AIR,
             "renderer_ok": False, "renderer_detail": "frozen"}
    tick(blank, state, config, now=100.0)
    assert state.renderer_ok is False
    # API dies: probe_content's failure path carries no renderer key.
    dead_api = {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
                "content_ok": False, "content_detail": "OSError"}
    _s, actions = tick(dead_api, state, config, now=130.0)
    reasons = [a[2].get("reason") for a in actions if a[0] == "record"]
    assert "renderer_restored" not in reasons
    assert state.renderer_ok is False
    assert state.renderer_down_since == 100.0


def test_a_blank_renderer_is_recorded_once_not_every_tick():
    """`world_events` is append-only and a stream_dropped is severity 5.0. The
    latch is what keeps one fault one row."""
    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    blank = {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
             "content_ok": True, **_ROOM_ON_AIR,
             "renderer_ok": False, "renderer_detail": "frozen"}
    _s, first = tick(blank, state, config, now=100.0)
    assert [a[2]["reason"] for a in first if a[0] == "record"] == ["renderer_blank"]
    _s, again = tick(blank, state, config, now=130.0)
    assert _actions_of(again, "record") == []


def test_a_healthy_renderer_on_a_fresh_watchdog_records_nothing():
    """A false unhealthy reading is as much a defect as a false healthy one:
    the debounce IS the grace period. Three ticks of absence (~90s at the 30s
    poll) outlast any beat gap a restart can produce — the page posts every
    15s — so no process restart can manufacture an outage."""
    config = WatchdogConfig()
    state = WatchdogState(streaming=True)
    absent = {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
              "content_ok": True, **_ROOM_ON_AIR,
              "renderer_ok": False, "renderer_detail": "no beat"}
    for now in (100.0, 130.0):
        _s, actions = tick(absent, state, config, now=now)
        assert _actions_of(actions, "record") == []
    good = {**absent, "renderer_ok": True}
    _s, actions = tick(good, state, config, now=160.0)
    assert _actions_of(actions, "record") == []
    assert state.renderer_failures == 0 and state.renderer_ok is True


# --- KI-046, G5: the cheapest recovery first ---

@pytest.mark.parametrize("cfg_kw,source", [
    # Blank browser source usually recovers from reload: far cheaper than relaunching
    # OBS and costs the live stream nothing.
    pytest.param({}, "world-room",
        id="the_first_blank_renderer_refreshes_the_source_before_anything_heavier"),
    # The source name is one edit away from the shard host it must agree with.
    pytest.param({"renderer_source": "room-2"}, "room-2",
        id="the_refresh_names_the_source_from_config_not_a_literal"),
])
def test_first_blank_renderer_refreshes_configured_source(cfg_kw, source):
    config = WatchdogConfig(renderer_failures_before_drop=1, **cfg_kw)
    state = WatchdogState(streaming=True)
    _s, actions = tick(_blank_probe(), state, config, now=10.0)
    assert ("refresh_source", source) in actions
    assert state.renderer_refreshed_at == 10.0


def test_the_refresh_does_not_repeat_every_tick():
    """A page that is broken rather than stuck would otherwise be reloaded every
    30 seconds forever — the KI-015 shape, where the recovery becomes the fault.
    One reload per outage; if it did not help, something else must."""
    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    tick(_blank_probe(), state, config, now=10.0)
    _s, again = tick(_blank_probe(), state, config, now=40.0)
    assert ("refresh_source", "world-room") not in again


def test_the_refresh_is_armed_again_by_a_recovery():
    """Once per outage, not once per process: a room that goes blank, reloads
    into health, and goes blank again an hour later gets the cheap fix both
    times."""
    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    tick(_blank_probe(), state, config, now=10.0)
    good = {**_blank_probe(), "renderer_ok": True}
    tick(good, state, config, now=70.0)
    assert state.renderer_refreshed_at is None
    _s, again = tick(_blank_probe(), state, config, now=130.0)
    assert ("refresh_source", "world-room") in again


def test_a_permanently_failing_refresh_stops_being_retried():
    """Review round: without a ceiling, a press that keeps throwing (a
    renamed source, an obs-websocket that never stops flapping) would be
    retried every single tick for the rest of the outage — execute_actions
    clears the latch on every failure, and the offer above just re-arms it.
    Simulated directly at the pure `tick` level: the latch reset to `None`
    between ticks is exactly the state a permanently failing press leaves
    behind, without needing to fake stream_ctl for this one. Checks the
    offers stop once `max_renderer_refresh_attempts` is spent, and stay
    stopped — not just skip one tick before resuming.
    """
    config = WatchdogConfig(
        renderer_failures_before_drop=1, max_renderer_refresh_attempts=2
    )
    state = WatchdogState(streaming=True)

    _s, first = tick(_blank_probe(), state, config, now=10.0)
    assert ("refresh_source", "world-room") in first
    state.renderer_refreshed_at = None  # the press failed

    _s, second = tick(_blank_probe(), state, config, now=40.0)
    assert ("refresh_source", "world-room") in second
    state.renderer_refreshed_at = None  # the press failed again

    _s, third = tick(_blank_probe(), state, config, now=70.0)
    assert ("refresh_source", "world-room") not in third, (
        "the cap must stop the retry, not just slow it down"
    )
    state.renderer_refreshed_at = None
    _s, fourth = tick(_blank_probe(), state, config, now=100.0)
    assert ("refresh_source", "world-room") not in fourth, (
        "capped means capped for the rest of the outage, not one more tick"
    )
    assert state.renderer_refresh_attempts == 2


# --- KI-082: a room that is not on air is not dark air ---
#
# OBS pauses a browser source's drawing whenever its scene is off program —
# `shutdown: False` keeps the page loaded, not rendering. The watchdog judged
# `world-room` regardless, so on 2026-09-15 the director left world-focus at
# 02:16:13 UTC and at 02:17:44 (3 x 30s) the watchdog recorded
# `stream_dropped renderer_blank`; five seconds later the anxious character
# said "We're dropping frames — is the stream alright?" on the live stream.


def _room(program_scene, renderer_ok):
    return {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
            "content_ok": True, "program_scene": program_scene,
            "renderer_ok": renderer_ok, "renderer_detail": "age 31.3s frozen=True"}


def _records(actions):
    return [a for a in actions if a[0] == "record"]


def test_the_ki082_timeline_records_nothing():
    """The incident, replayed with the default config: healthy on air, then the
    director moves to event-focus and the page freezes."""
    config = WatchdogConfig(renderer_host="127.0.0.4:8000")
    state = WatchdogState(streaming=True)
    tick(_room("world-focus", True), state, config, now=0.0)
    for i in range(1, 8):
        _s, actions = tick(_room("event-focus", False), state, config, now=30.0 * i)
        assert not _records(actions), f"false outage on off-air tick {i}"
        assert ("refresh_source", "world-room") not in actions
    assert state.renderer_ok is True and state.renderer_failures == 0


def test_an_unreadable_program_scene_is_no_verdict():
    """Absence of a verdict is not a verdict (the rule's own contract): an OBS
    that will not say what is on program cannot say the room is on screen."""
    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    _s, actions = tick(_room(None, False), state, config, now=10.0)
    assert not _records(actions) and state.renderer_failures == 0


def test_coming_back_on_air_gets_one_poll_of_grace():
    """A page that was paused resumes on the switch, but its next heartbeat can
    be up to 15s away — so the first probe after the room returns can still
    read the pre-pause beat as frozen. That probe is not counted; the next is."""
    config = WatchdogConfig()
    state = WatchdogState(streaming=True)
    tick(_room("event-focus", False), state, config, now=0.0)
    tick(_room("world-focus", False), state, config, now=30.0)
    assert state.renderer_failures == 0
    tick(_room("world-focus", False), state, config, now=60.0)
    assert state.renderer_failures == 1


def test_failures_do_not_carry_across_visits():
    """Two failures in one visit and one in the next are not three consecutive
    failures of a room on screen."""
    config = WatchdogConfig()
    state = WatchdogState(streaming=True)
    t = 0.0
    for scene, ok in [("world-focus", False), ("world-focus", False),
                      ("event-focus", False),
                      ("world-focus", False), ("world-focus", False)]:
        _s, actions = tick(_room(scene, ok), state, config, now=t)
        assert not _records(actions)
        t += 30.0


def test_the_room_scene_in_config_is_the_scene_the_spec_puts_it_in():
    """Both sides of the seam: the scenes the rule treats as "room on air" must
    be exactly the scenes stream_scene.py puts `renderer_source` in."""
    from stream.obs import scene as stream_scene

    config = WatchdogConfig()
    holding = {
        scene["scene"]
        for scene in stream_scene.scenes_spec()
        for source in scene["sources"]
        if source["name"] == config.renderer_source
    }
    assert holding == set(config.renderer_scenes)
