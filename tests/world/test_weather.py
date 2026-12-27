"""T28: weather decided in Python, from the market and the clock only."""

import random
from datetime import datetime, timedelta, timezone

from world.weather import KIND_RANK, KINDS, market_heat, weather_for

BASE = datetime(2026, 7, 14, 8, 0, tzinfo=timezone.utc)   # a summer morning
WINTER = datetime(2026, 1, 14, 8, 0, tzinfo=timezone.utc)


def _ev(at, tier, etype="big_move", i=0):
    return {"id": i, "occurred_at": at.isoformat(), "event_type": etype,
            "symbol": "BTCUSDT", "tier": tier, "payload": {}}


def _state(events=()):
    return {"recent": list(events), "symbols": {}}


def test_shape_and_ranges_over_random_states():
    rng = random.Random(1)
    for _ in range(300):
        at = BASE + timedelta(minutes=rng.randint(0, 600000))
        evs = [_ev(at - timedelta(minutes=rng.randint(0, 200)), rng.randint(0, 3),
                   i=i) for i in range(rng.randint(0, 12))]
        w = weather_for(_state(evs), at)
        assert set(w) == {"kind", "intensity", "wind"}
        assert w["kind"] in KINDS
        assert 0.0 <= w["intensity"] <= 1.0 and 0.0 <= w["wind"] <= 1.0


def test_same_input_same_weather_and_independent_of_process_state():
    a = weather_for(_state([_ev(BASE, 1)]), BASE + timedelta(minutes=3))
    for _ in range(5):
        assert weather_for(_state([_ev(BASE, 1)]), BASE + timedelta(minutes=3)) == a


def test_quiet_market_choice_is_seeded_and_changes_every_few_hours():
    seen = set()
    for hours in range(0, 24 * 40, 4):
        w = weather_for(_state(), BASE + timedelta(hours=hours))
        assert w["intensity"] <= 0.5 and w["kind"] != "storm"
        seen.add(w["kind"])
    assert {"clear", "haze", "rain"} <= seen


def test_quiet_weather_holds_within_a_block_of_hours():
    start = datetime(2026, 7, 14, 4, 0, tzinfo=timezone.utc)   # a block boundary
    first = weather_for(_state(), start)
    for minute in range(0, 119):
        assert weather_for(_state(), start + timedelta(minutes=minute)) == first


def test_snow_only_in_winter_months_but_does_happen_in_winter():
    summer, winter = set(), set()
    for day in range(0, 365):
        for hour in (0, 4, 8, 12, 16, 20):
            at = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(
                days=day, hours=hour)
            kind = weather_for(_state(), at)["kind"]
            month = at.month
            (winter if month in (12, 1, 2) else summer).add(kind)
    assert "snow" not in summer and "snow" in winter


def test_more_agitation_never_gives_calmer_weather():
    rng = random.Random(5)
    for _ in range(200):
        at = BASE + timedelta(minutes=rng.randint(0, 900000))
        evs = [_ev(at - timedelta(minutes=rng.randint(0, 90)), rng.randint(0, 3), i=i)
               for i in range(rng.randint(0, 8))]
        prev = None
        for extra in range(0, 6):
            more = evs + [_ev(at - timedelta(minutes=1), 2, i=100 + k)
                          for k in range(extra)]
            w = weather_for(_state(more), at)
            key = (KIND_RANK[w["kind"]], w["intensity"], w["wind"])
            if prev:
                assert key[0] >= prev[0] and key[1] >= prev[1] and key[2] >= prev[2]
            prev = key


def test_a_higher_tier_event_never_calms_the_weather():
    for tier in range(3):
        lo = weather_for(_state([_ev(BASE, tier)]), BASE)
        hi = weather_for(_state([_ev(BASE, tier + 1)]), BASE)
        assert (KIND_RANK[hi["kind"]], hi["intensity"], hi["wind"]) >= (
            KIND_RANK[lo["kind"]], lo["intensity"], lo["wind"])


def test_top_tier_means_storm_and_quiet_means_no_storm():
    assert weather_for(_state([_ev(BASE, 3)]), BASE)["kind"] == "storm"
    assert weather_for(_state([_ev(BASE, 0)]), BASE)["kind"] != "storm"
    assert weather_for(_state(), BASE)["wind"] < 0.3


def test_agitation_brings_wind_and_heavier_rain_than_a_quiet_market():
    quiet = weather_for(_state(), BASE)
    busy = weather_for(_state([_ev(BASE, 1, i=1), _ev(BASE, 1, i=2)]), BASE)
    assert busy["kind"] == "rain" and busy["wind"] > quiet["wind"]
    assert busy["intensity"] > 0.4


def test_calm_after_the_storm_never_flips_back_without_a_new_event():
    """With the log frozen, weather may only calm down as time passes, once per
    refresh step it never goes calm -> stormy -> calm (no flapping)."""
    rng = random.Random(9)
    for _ in range(40):
        t0 = datetime(2026, 7, 14, 4, 0, tzinfo=timezone.utc)   # block start
        evs = [_ev(t0, rng.randint(0, 3), i=i) for i in range(rng.randint(1, 4))]
        ranks = []
        for second in range(0, 3 * 3600, 15):   # a refresh every 15 s, 3 h
            w = weather_for(_state(evs), t0 + timedelta(seconds=second))
            if second < 2 * 3600:               # inside one 4-hour block
                ranks.append((KIND_RANK[w["kind"]], w["intensity"]))
        assert ranks == sorted(ranks, reverse=True), "flapped"


def test_a_storm_is_held_ten_minutes_then_eases_to_rain():
    burst = _ev(BASE, 3)
    kinds = {m: weather_for(_state([burst]), BASE + timedelta(minutes=m))["kind"]
             for m in (0, 1, 10, 15, 20, 22, 25, 60)}
    # full strength for ten minutes, then a 30-minute half-life: the storm line
    # (heat 6 of 8) is crossed at about 22 and a half minutes.
    assert set(kinds[m] for m in (0, 1, 10, 15, 20, 22)) == {"storm"}
    assert kinds[25] == "rain" and kinds[60] != "storm"
    assert market_heat(_state([burst]), BASE + timedelta(minutes=5)) == 8.0


def test_junk_events_are_ignored():
    evs = [{"occurred_at": "nope", "tier": 3, "event_type": "big_move"},
           {"occurred_at": BASE.isoformat(), "tier": "x", "event_type": "big_move"},
           {"occurred_at": BASE.isoformat(), "tier": 3, "event_type": "stream_started"},
           _ev(BASE + timedelta(hours=1), 3)]    # in the future: not yet happened
    assert market_heat(_state(evs), BASE) == 0.0
    assert market_heat({}, BASE) == 0.0
