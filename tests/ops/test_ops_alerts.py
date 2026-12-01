"""The alert path (KI-049 / KI-057 / KI-086): five durable failure records had
no path to a human. These pin the pure half — what counts as failing, and when
an email goes out — with no network, no clock and no mail server."""

from datetime import datetime, timedelta, timezone

import pytest

from ops.alerts.rules import (
    GAP_AFTER,
    Check,
    check_backup,
    check_broadcast,
    check_world,
    decide,
)
from stream.broadcast.service import REFUSED_TRANSITION_ALERT_AT

NOW = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)


# --- backup (KI-049) --------------------------------------------------------

def _backup(stamp="2026-09-26T01-10-01Z", ok=True, error=None):
    # The exact shape backup_postgres.sh writes — stamp uses dashes in the time.
    return {
        "stamp": stamp,
        "ok": ok,
        "bytes": 18996233,
        "path": f"backups/market_data_{stamp}.dump",
        "trigger": "cron",
        "error": error,
    }


@pytest.mark.parametrize("status, base, checks, needle", [
    pytest.param(_backup(), NOW, [(0, False)], None,
        id="a_verified_backup_from_last_night_is_healthy"),
    pytest.param(_backup(ok=False, error="service postgres is not running"), NOW,
        [(0, True)], "postgres is not running",
        id="a_failed_backup_is_failing_and_says_why"),
    # A backup that never ran leaves no status at all — the 2026-08-18 night.
    pytest.param(None, NOW, [(0, True)], None, id="no_status_file_is_failing"),
    # Nightly at 01:10Z: 26h is a missed night, not a late one.
    pytest.param(_backup(stamp="2026-09-25T01-10-01Z"),
        datetime(2026, 9, 25, 1, 10, 1, tzinfo=timezone.utc),
        [(26, False), (28, True)], None,
        id="an_ok_backup_that_is_too_old_is_failing"),
    pytest.param(_backup(stamp="garbage"), NOW, [(0, True)], None,
        id="an_unparseable_stamp_is_failing_not_a_crash"),
])
def test_backup_check_rules(status, base, checks, needle):
    for hours, failing in checks:
        check = check_backup(status, base + timedelta(hours=hours))
        assert check.failing is failing
        if needle is not None:
            assert needle in check.summary


# --- world (KI-057) ---------------------------------------------------------

def _health(world, reason=None):
    return {
        "status": 200,
        "data": {"world": world, "world_unavailable_reason": reason},
    }


@pytest.mark.parametrize("health, kw, failing, needle", [
    pytest.param(
        _health({"signal_age_s": 120.0, "event_age_s": 60.0, "stale": False}),
        {}, False, None, id="a_fresh_world_is_healthy"),
    pytest.param(
        _health({"signal_age_s": 3 * 86400.0, "event_age_s": 7200.0, "stale": True}),
        {}, True, "72.0h", id="a_stale_world_is_failing_with_its_ages"),
    # "we could not look" is not "we looked and it was fine" (KI-057's pair).
    pytest.param(
        _health(None, "not_connected"), {}, True, "not_connected",
        id="a_world_nobody_could_read_is_failing_and_names_the_reason"),
    pytest.param(None, {"error": "Connection refused"}, True, None,
        id="an_unreachable_api_is_failing"),
])
def test_world_check_rules(health, kw, failing, needle):
    check = check_world(health, **kw)
    assert check.failing is failing
    if needle is not None:
        assert needle in check.summary


# --- broadcast (KI-086) -----------------------------------------------------

def _bstatus(updated=NOW, refused=0, tick_failures=0):
    return {
        "updated_at": updated.isoformat(),
        "refused_transitions": refused,
        "consecutive_tick_failures": tick_failures,
        "lifecycle": "live",
        "broadcast_id": "abc",
    }


@pytest.mark.parametrize("cases", [
    pytest.param([(_bstatus(), False)], id="a_quiet_live_broadcast_is_healthy"),
    # The benign settle (51 on 08-18 and 09-15) must not email anyone.
    pytest.param([
        (_bstatus(refused=REFUSED_TRANSITION_ALERT_AT), True),
        (_bstatus(refused=REFUSED_TRANSITION_ALERT_AT - 1), False),
    ], id="a_refusal_streak_at_the_log_threshold_is_failing"),
    # Crashed, fail-closed on a missing OAuth secret, or hung.
    pytest.param([
        (_bstatus(updated=NOW - timedelta(minutes=11)), True), (None, True),
    ], id="a_manager_that_stopped_ticking_is_failing"),
    pytest.param([
        (_bstatus(tick_failures=20), True), (_bstatus(tick_failures=19), False),
    ], id="a_manager_whose_every_tick_fails_is_failing"),
])
def test_broadcast_check_rules(cases):
    for status, failing in cases:
        assert check_broadcast(status, NOW).failing is failing


# --- decide: when mail goes out --------------------------------------------

def _run(ticks, state=None, start=NOW, step=timedelta(minutes=5), **kw):
    """Feed a sequence of per-tick check lists; return every tick's alerts."""
    state = state or {}
    out = []
    for i, checks in enumerate(ticks):
        alerts, state = decide(checks, state, start + i * step, **kw)
        out.append(alerts)
    return out, state


BAD = [Check("world", True, "world stale")]
GOOD = [Check("world", False, "ok")]


def test_one_failing_tick_sends_nothing():
    # Every `up -d --build api` makes /health unreachable for a tick or two.
    out, _ = _run([BAD, BAD, GOOD])
    assert out == [[], [], []]


def test_a_confirmed_failure_fires_once_then_stays_quiet():
    out, _ = _run([BAD] * 6)
    kinds = [[a.kind for a in tick] for tick in out]
    assert kinds == [[], [], ["firing"], [], [], []]


def test_a_firing_check_is_reminded_daily():
    out, _ = _run([BAD] * 3 + [BAD] * 300)  # 5-min ticks, > 24h
    kinds = [a.kind for tick in out for a in tick]
    assert kinds.count("firing") == 1
    assert kinds.count("reminder") == 1


def test_recovery_sends_resolved_once():
    out, _ = _run([BAD] * 3 + [GOOD] * 3)
    kinds = [[a.kind for a in tick] for tick in out]
    assert kinds[3] == ["resolved"]
    assert kinds[4:] == [[], []]


def test_a_check_that_never_fired_resolves_silently():
    out, _ = _run([BAD, BAD, GOOD])
    assert all(tick == [] for tick in out)


def test_a_gap_between_runs_is_reported_after_the_fact():
    # KI-088: the host slept and so did every alerter on it. The first run
    # after waking says how long nobody was looking.
    _, state = _run([GOOD])
    alerts, _ = decide(GOOD, state, NOW + timedelta(hours=60))
    assert [a.kind for a in alerts] == ["gap"]
    assert "60.0h" in alerts[0].summary


def test_a_steady_cadence_never_reports_a_gap_and_the_gap_clock_advances():
    # F4 (audit 4): decide stamps last_run_at on every run. A stamp that never
    # moves (`new.get("last_run_at") or now`) reads every run after 30 min of
    # uptime as a gap and mails "was the host asleep?" each time. The old gap
    # test ran once and then once after a long wait, and the runner tests never
    # chained more than 30 min of 5-min steps.
    step = timedelta(minutes=5)
    assert 6 * step == GAP_AFTER  # 13 runs = 60 min = twice the gap threshold
    state: dict = {}
    for i in range(13):
        alerts, state = decide(GOOD, state, NOW + i * step)
        assert [a.kind for a in alerts] == [], f"run {i} reported a gap"
        assert state["last_run_at"] == (NOW + i * step).isoformat()

    last = NOW + 12 * step
    # Measured from the LATEST run: 29 min after it is not a gap (it would be,
    # 89 min after the first run, if the stamp had never moved)...
    alerts, _ = decide(GOOD, state, last + GAP_AFTER - timedelta(minutes=1))
    assert alerts == []
    # ...and 31 min after it is, quoting the latest run's stamp, not the first's.
    alerts, _ = decide(GOOD, state, last + GAP_AFTER + timedelta(minutes=1))
    assert [a.kind for a in alerts] == ["gap"]
    assert last.isoformat() in alerts[0].summary
    assert NOW.isoformat() not in alerts[0].summary


def test_a_gap_of_exactly_the_threshold_is_not_a_gap_one_microsecond_more_is():
    # Residual of audit 4 (F4): the 29 min / 31 min probes never reach the edge,
    # so `gap > gap_after` -> `>=` stayed green. The comparison is strict: a run
    # exactly GAP_AFTER after the last one is a late cron tick, not a sleeping
    # host. Both stamps come from decide itself, so the gap is exact.
    _, state = decide(GOOD, {}, NOW)
    alerts, _ = decide(GOOD, state, NOW + GAP_AFTER)
    assert alerts == []
    alerts, _ = decide(GOOD, state, NOW + GAP_AFTER + timedelta(microseconds=1))
    assert [a.kind for a in alerts] == ["gap"]


def test_a_custom_gap_after_replaces_the_default_threshold():
    # Same edge with a threshold that is not GAP_AFTER (30 min): a decide that
    # ignored `gap_after` would find 10 min quiet and 11 min a gap only if it
    # read the argument.
    ten = timedelta(minutes=10)
    _, state = decide(GOOD, {}, NOW)
    alerts, _ = decide(GOOD, state, NOW + ten, gap_after=ten)
    assert alerts == []
    alerts, _ = decide(GOOD, state, NOW + ten + timedelta(seconds=1), gap_after=ten)
    assert [a.kind for a in alerts] == ["gap"]
    # 45 min is a gap under the default and not under a wider threshold.
    wide = timedelta(hours=2)
    alerts, _ = decide(GOOD, state, NOW + timedelta(minutes=45), gap_after=wide)
    assert alerts == []


def test_a_long_failing_then_recovering_run_sends_only_firing_and_resolved():
    # F4 (audit 4): the daily-reminder test counts only firing/reminder kinds,
    # so a stuck gap clock hid behind it. Assert the complete mail sequence.
    out, _ = _run([BAD] * 3 + [GOOD] * 10)
    kinds = [[a.kind for a in tick] for tick in out]
    assert kinds == [[], [], ["firing"], ["resolved"]] + [[]] * 9


def test_the_first_run_ever_is_not_a_gap():
    alerts, _ = decide(GOOD, {}, NOW)
    assert alerts == []


def test_decide_does_not_mutate_the_state_it_was_given():
    # The runner keeps the OLD state when delivery fails, so the same alert is
    # retried next tick — that only works if decide never touched it.
    _, state = _run([BAD, BAD])
    snapshot = repr(state)
    decide(BAD, state, NOW + timedelta(minutes=15))
    assert repr(state) == snapshot


@pytest.mark.parametrize("name", ["backup", "world", "broadcast"])
def test_checks_are_tracked_independently(name):
    other = "world" if name != "world" else "backup"
    ticks = [[Check(name, True, "x"), Check(other, False, "ok")]] * 3
    out, _ = _run(ticks)
    assert [(a.kind, a.check) for a in out[2]] == [("firing", name)]
