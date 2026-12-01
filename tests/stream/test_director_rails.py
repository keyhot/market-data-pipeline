"""A 24/7 autonomous director needs brakes that don't require a redeploy:
per-minute switch/line budgets (sliding 60s window), a global mute, and
counters. Budgets are enforced in the runner's _apply, keyed off tick's
proposed action — a runaway tick can't flap OBS or spam TTS."""

from datetime import datetime, timedelta, timezone

import pytest

from stream.director.policy import (
    DirectorAction,
    DirectorConfig,
    DirectorMetrics,
    DirectorState,
    within_line_budget,
    within_switch_budget,
)
from stream.director.service import _apply, director_muted

BASE = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)


class _FakeObs:
    def __init__(self):
        self.scene = None

    def set_current_program_scene(self, name):
        self.scene = name


def _ds(**kw):
    base = {"current_scene": "chart-focus", "last_switch": BASE - timedelta(minutes=5)}
    base.update(kw)
    return DirectorState(**base)


@pytest.mark.parametrize("checks", [
    # 2 in last 60s, cap 2
    pytest.param(
        [((10, 20), False), ((10,), True)],
        id="switch_budget_caps_within_the_minute",
    ),
    # both older than 60s
    pytest.param([((90, 120), True)], id="old_switches_fall_out_of_the_window"),
])
def test_switch_budget_window(checks):
    cfg = DirectorConfig(max_switches_per_minute=2)
    for ages, expected in checks:
        ds = _ds(recent_switch_times=[BASE - timedelta(seconds=s) for s in ages])
        assert within_switch_budget(ds, BASE, cfg) is expected


def test_line_budget_caps_within_the_minute():
    cfg = DirectorConfig(max_lines_per_minute=1)
    ds = _ds(recent_line_times=[BASE - timedelta(seconds=5)])
    assert within_line_budget(ds, BASE, cfg) is False


@pytest.mark.parametrize("cfg_kw,ages,scene,obs_scene,suppressed,switches", [
    # held — over budget
    pytest.param(
        {"max_switches_per_minute": 1}, [10], "chart-focus", None, 1, 0,
        id="apply_suppresses_switch_over_budget",
    ),
    pytest.param(
        {}, None, "world-focus", "world-focus", 0, 1,
        id="apply_switches_when_within_budget",
    ),
])
def test_apply_switch_budget(cfg_kw, ages, scene, obs_scene, suppressed, switches):
    cfg = DirectorConfig(**cfg_kw)
    times = [BASE - timedelta(seconds=s) for s in ages] if ages is not None else None
    ds = _ds(recent_switch_times=times) if times is not None else _ds()
    obs, m = _FakeObs(), DirectorMetrics()
    _apply(
        DirectorAction(scene="world-focus"),
        ds, BASE, obs, lambda *a: True, lambda e: None, cfg, m,
    )
    assert ds.current_scene == scene and obs.scene == obs_scene
    assert m.switches_suppressed == suppressed and m.scene_switches == switches


def test_apply_caps_lines_and_counts_suppressed():
    cfg = DirectorConfig(max_lines_per_minute=1)
    ds = _ds(last_switch=BASE)
    m = DirectorMetrics()
    lines = [
        {"character": "optimist", "text": "a", "voice": "v", "event_id": 1},
        {"character": "anxious", "text": "b", "voice": "v", "event_id": 2},
    ]
    _apply(
        DirectorAction(lines=lines),
        ds,
        BASE,
        _FakeObs(),
        lambda *a: True,
        lambda e: None,
        cfg,
        m,
    )
    assert m.lines_spoken == 1 and m.lines_suppressed == 1


def test_multiple_lines_in_a_tick_get_distinct_timestamps():
    # Several characters react to the same (symbol, event) in one tick. They
    # share event_type + symbol, so if they also shared occurred_at the rows
    # would collide on world_events' natural-key unique index
    # (uq_world_events_natural) and the whole batch would fail to persist —
    # observed live 2026-07-27 as "Postgres unreachable" spooling. Distinct
    # sub-timestamps keep genuinely-separate utterances apart.
    cfg = DirectorConfig()
    ds = _ds(last_switch=BASE)
    m = DirectorMetrics()
    lines = [
        {"character": "statistician", "text": "a", "voice": "v",
         "event_id": 9, "symbol": "ETHUSDT"},
        {"character": "anxious", "text": "b", "voice": "v",
         "event_id": 9, "symbol": "ETHUSDT"},
    ]
    recorded = []
    _apply(DirectorAction(lines=lines), ds, BASE, _FakeObs(),
           lambda *a: True, recorded.extend, cfg, m)
    commentary = [e for e in recorded if e["event_type"] == "commentary_spoken"]
    assert len(commentary) == 2
    natural_keys = {(e["event_type"], e["occurred_at"], e["symbol"])
                    for e in commentary}
    assert len(natural_keys) == 2, "same natural key collides on the unique index"


def test_tts_failure_is_counted_but_line_still_recorded():
    cfg = DirectorConfig()
    ds = _ds(last_switch=BASE)
    m = DirectorMetrics()
    lines = [{"character": "optimist", "text": "a", "voice": "v", "event_id": 1}]
    recorded = []
    _apply(
        DirectorAction(lines=lines),
        ds,
        BASE,
        _FakeObs(),
        lambda *a: False,
        recorded.extend,
        cfg,
        m,
    )
    assert m.tts_failures == 1 and m.lines_spoken == 1
    assert recorded and recorded[0]["event_type"] == "commentary_spoken"


def test_director_muted_env(monkeypatch):
    monkeypatch.delenv("DIRECTOR_MUTED", raising=False)
    assert director_muted() is False
    monkeypatch.setenv("DIRECTOR_MUTED", "1")
    assert director_muted() is True
