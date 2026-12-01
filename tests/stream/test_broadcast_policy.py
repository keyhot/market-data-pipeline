"""Broadcast lifecycle `tick()` is a pure function over YouTube + OBS state.

The runner (stream/broadcast/service.py) calls `tick`, then *applies* the returned
actions. No I/O here, no google imports, no clock — everything injected. These
tests pin that purity and cover the six cardinal cases (no broadcast →
create+bind; complete → recreate; backoff; ready→live grace; live→noop;
lifecycle transition recording).
"""

from datetime import datetime, timedelta, timezone

import pytest

from stream.broadcast.policy import (
    BroadcastConfig,
    BroadcastState,
    select_broadcast,
    tick,
)

BASE = datetime(2026, 8, 10, 12, 0, tzinfo=timezone.utc)
CFG = BroadcastConfig(grace_seconds=30, create_backoff_seconds=120)
STREAM_ACTIVE = {"id": "s1", "status": "active"}


def _st(**kw):
    base = {
        "current_broadcast_id": None,
        "current_lifecycle": None,
        "last_create_at": None,
        "stream_active_since": None,
    }
    base.update(kw)
    return BroadcastState(**base)


@pytest.mark.parametrize("broadcast,cur_id", [
    pytest.param(None, None, id="no_broadcast_and_streaming_creates_and_binds"),
    pytest.param(
        {"id": "b1", "lifecycle": "complete", "bound_stream_id": "s1"}, "b1",
        id="complete_broadcast_is_recreated",
    ),
])
def test_tick_creates_and_binds_broadcast(broadcast, cur_id):
    yt = {"broadcast": broadcast, "stream": STREAM_ACTIVE}
    _, actions = tick(yt, True, _st(current_broadcast_id=cur_id), CFG, BASE)
    assert ("create_and_bind",) in actions


@pytest.mark.parametrize("elapsed,expected", [
    # < 120 backoff
    pytest.param(60, False, id="create_respects_backoff"),
    # `>=` not `>` on backoff: at exact create_backoff_seconds, retry is
    # permitted (mutation check the plan calls out).
    pytest.param(120, True, id="create_at_exact_backoff_boundary_is_allowed"),
])
def test_create_backoff_boundary(elapsed, expected):
    yt = {"broadcast": None, "stream": STREAM_ACTIVE}
    st = _st(last_create_at=BASE - timedelta(seconds=elapsed))
    _, actions = tick(yt, True, st, CFG, BASE)
    assert (("create_and_bind",) in actions) is expected


@pytest.mark.parametrize("elapsed,check", [
    pytest.param(
        31, lambda acts: ("transition_live", "b1") in acts,
        id="ready_broadcast_transitions_live_after_grace_while_active",
    ),
    pytest.param(
        10, lambda acts: not any(a[0] == "transition_live" for a in acts),
        id="ready_broadcast_holds_within_grace",
    ),
])
def test_ready_broadcast_grace_window(elapsed, check):
    yt = {
        "broadcast": {"id": "b1", "lifecycle": "ready", "bound_stream_id": "s1"},
        "stream": STREAM_ACTIVE,
    }
    st = _st(
        current_broadcast_id="b1",
        stream_active_since=BASE - timedelta(seconds=elapsed),
    )
    _, actions = tick(yt, True, st, CFG, BASE)
    assert check(actions)


def test_live_and_active_is_noop():
    yt = {
        "broadcast": {"id": "b1", "lifecycle": "live", "bound_stream_id": "s1"},
        "stream": STREAM_ACTIVE,
    }
    _, actions = tick(
        yt, True, _st(current_broadcast_id="b1", current_lifecycle="live"), CFG, BASE
    )
    assert [a for a in actions if a[0] in ("create_and_bind", "transition_live")] == []


def test_going_live_records_broadcast_live_once():
    yt = {
        "broadcast": {"id": "b1", "lifecycle": "live", "bound_stream_id": "s1"},
        "stream": STREAM_ACTIVE,
    }
    st = _st(
        current_broadcast_id="b1",
        current_lifecycle="ready",  # was ready, now live
    )
    new, actions = tick(yt, True, st, CFG, BASE)
    assert ("record", "broadcast_live", {"broadcast_id": "b1"}) in actions
    assert new.current_lifecycle == "live"


def test_recreated_broadcast_records_created_after_a_completed_one():
    """The recreate path: after an ended broadcast the state carries
    current_lifecycle='complete', so a `broadcast_created` gated only on
    `current_lifecycle is None` would fire exactly once in the manager's life
    (first boot) and never again — every self-heal would go unrecorded."""
    yt = {
        "broadcast": {"id": "b2", "lifecycle": "ready", "bound_stream_id": "s1"},
        "stream": STREAM_ACTIVE,
    }
    st = _st(current_broadcast_id="b2", current_lifecycle="complete")
    _, actions = tick(yt, True, st, CFG, BASE)
    assert ("record", "broadcast_created", {"broadcast_id": "b2"}) in actions


# --- select_broadcast: list -> the one `tick` reasons about ---


@pytest.mark.parametrize("lc,extra", [
    pytest.param("live", [{"id": "zz", "lifecycle": "ready"}],
                 id="select_prefers_the_broadcast_we_created"),
    # Returning None for `complete` hides broadcast_ended, making uptime fold
    # count it live to window end and overstate uptime. Never drop an ending.
    pytest.param("complete", [],
                 id="select_keeps_our_completed_broadcast_so_the_end_is_recorded"),
])
def test_select_known_broadcast(lc, extra):
    ours = {"id": "b1", "lifecycle": lc}
    assert select_broadcast([*extra, ours], "b1") == ours


@pytest.mark.parametrize("specs,runs,kw", [
    # Cold start must not pick stale `complete` — tick would recreate every
    # backoff, burning the quota backoff protects.
    pytest.param(
        [("old", "complete"), ("b1", "live")], [([0, 1], 1)], {},
        id="select_ignores_stale_completed_broadcasts_on_a_cold_start",
    ),
    pytest.param(
        [("old", "complete")], [([0], None), ([], None)], {},
        id="select_returns_none_when_nothing_is_usable",
    ),
    # Lists all broadcasts (`persistent` hides ones with scheduledStartTime);
    # never adopt another stream's broadcast and transition it live.
    pytest.param(
        [("x", "ready", "other"), ("b1", "ready", "s1")],
        [([0, 1], 1), ([0], None)], {"stream_id": "s1"},
        id="select_requires_our_stream_binding_when_one_is_known",
    ),
    # API gives no ordering: with a duplicate, restart must prefer live over
    # waiting regardless of list order.
    pytest.param(
        [("b1", "ready", "s1"), ("dup", "live", "s1")],
        [([0, 1], 1), ([1, 0], 1)], {"stream_id": "s1"},
        id="select_cold_start_prefers_the_live_broadcast_on_our_key",
    ),
])
def test_select_broadcast_cold_start(specs, runs, kw):
    pool = [dict(zip(("id", "lifecycle", "bound_stream_id"), s)) for s in specs]
    for idxs, exp in runs:
        got = select_broadcast([pool[i] for i in idxs], None, **kw)
        assert (got is None) if exp is None else (got == pool[exp])


@pytest.mark.parametrize("other_id,other_stream,checks,exp", [
    # KI-086: one ingest key feeds one live broadcast; with another live on
    # our stream, ours can't leave ready (~16k refused transitions in 6d).
    pytest.param(
        "dup", "s1", [("ready", True), ("testing", True)], 1,
        id="select_adopts_a_live_broadcast_on_our_key_over_our_waiting_one",
    ),
    # Without a known stream there is no way to tell whose it is: keep ours.
    pytest.param(
        "x", "other", [("ready", True), ("ready", False)], 0,
        id="select_never_adopts_a_live_broadcast_on_someone_elses_key",
    ),
    # Adoption is only for a WAITING broadcast; ours ending must still be
    # seen, or broadcast_ended is never recorded.
    pytest.param(
        "dup", "s1", [("complete", True)], 0,
        id="select_keeps_our_completed_broadcast_even_when_another_is_live",
    ),
])
def test_select_broadcast_live_adoption(other_id, other_stream, checks, exp):
    other = {"id": other_id, "lifecycle": "live", "bound_stream_id": other_stream}
    for lc, pass_sid in checks:
        pair = [{"id": "b1", "lifecycle": lc, "bound_stream_id": "s1"}, other]
        kw = {"stream_id": "s1"} if pass_sid else {}
        assert select_broadcast(pair, "b1", **kw) == pair[exp]


def test_tick_is_pure_no_side_effects():
    """Same inputs → same actions; caller's state unchanged after the call."""
    yt = {"broadcast": None, "stream": STREAM_ACTIVE}
    st = _st()
    a1 = tick(yt, True, st, CFG, BASE)
    a2 = tick(yt, True, st, CFG, BASE)
    assert a1 == a2
    # `tick` must not mutate the caller's BroadcastState.
    assert st.current_broadcast_id is None
    assert st.last_create_at is None
