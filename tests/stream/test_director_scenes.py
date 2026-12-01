"""Scene selection is a pure policy over world state. The dwell guard (no
flapping under a burst) and decay-to-home (settle back to calm) are the
register's safety-critical pieces — both pinned here, the dwell mutation-checked."""

from datetime import datetime, timedelta, timezone

import pytest

from stream.director.policy import DirectorConfig, DirectorState
from stream.director.scenes import choose_scene

BASE = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)


def _ev(event_type, tier, minute=0, symbol="BTCUSDT"):
    return {
        "id": minute + 1,
        "event_type": event_type,
        "tier": tier,
        "symbol": symbol,
        "occurred_at": (BASE + timedelta(minutes=minute)).isoformat(),
        "payload": {},
    }


def _state(recent):
    return {"recent": recent, "symbols": {}, "stream": {"state": "live"}}


@pytest.mark.parametrize("current,last_offset_s,events,checks", [
    pytest.param(
        "world-focus", -300, [("big_move", 3)], [(0, "chart-focus")],
        id="high_tier_market_event_selects_chart_focus",
    ),
    pytest.param(
        "chart-focus", -300, [("signal_resolved", 3)], [(0, "world-focus")],
        id="model_or_trader_event_selects_world_focus",
    ),
    # A dramatic event arrives 10s after the last switch; dwell is 60s (held).
    pytest.param(
        "world-focus", 0, [("big_move", 3)], [(10, "world-focus")],
        id="minimum_dwell_blocks_a_switch_before_the_dwell_elapses",
    ),
    pytest.param(
        "world-focus", 0, [("big_move", 3)], [(60, "chart-focus")],
        id="switch_allowed_after_dwell_elapses",
    ),
    # tier 1 is below the switch threshold — a calm ripple, not a swell.
    pytest.param(
        "chart-focus", -300, [("big_move", 1)], [(0, "chart-focus")],
        id="low_tier_event_does_not_interrupt",
    ),
    # Quiet world: recently switched away holds (don't snap back instantly); lingered
    # away decays back to the calm home scene.
    pytest.param(
        "event-focus", 0, [], [(30, "event-focus"), (180, "chart-focus")],
        id="quiet_world_holds_briefly_then_decays_to_home",
    ),
    pytest.param(
        "chart-focus", -300, [], [(0, "chart-focus")],
        id="quiet_world_on_home_scene_stays_home",
    ),
])
def test_choose_scene_policy(current, last_offset_s, events, checks):
    ds = DirectorState(
        current_scene=current,
        last_switch=BASE + timedelta(seconds=last_offset_s),
    )
    for now_offset_s, expected in checks:
        state = _state([_ev(kind, tier) for kind, tier in events])
        now = BASE + timedelta(seconds=now_offset_s)
        assert choose_scene(state, ds, now, DirectorConfig()) == expected
