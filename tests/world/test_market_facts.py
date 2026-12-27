"""T35: the market facts for more screens. Pure: no network, no Postgres.

Each test grades a rule over many generated inputs (age, size, side, counts), not
one hand-picked example, so it cannot pass because today's numbers happen to fit."""

import json
import random
import re
import statistics
from datetime import datetime, timedelta, timezone

import pytest

from world.captions import FORBIDDEN_WORDS, SHORT_MAX
from world.market_facts import (
    CALM_AT,
    MIN_DAY_BARS,
    MIN_DAYS,
    WILD_AT,
    day_facts,
    fear_item,
    market_facts,
    tube_height,
    wiped_out_item,
)
from world.room import build_room_block

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
H = timedelta(hours=1)


def _walk(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)
    else:
        yield value


def _check_item(item):
    assert {"key", "title", "value", "short", "tone", "detail"} <= set(item)
    assert 0 < len(item["short"]) <= SHORT_MAX
    assert item["tone"] in ("good", "bad", "neutral")


# --- market fear ---------------------------------------------------------------

def _fear(as_of=NOW - 5 * H, fetched=NOW - H, number=29, word="Fear"):
    return {"number": number, "classification": word, "as_of": as_of,
            "fetched_at": fetched}


def test_fear_names_its_source_and_its_scope_and_gauges_0_to_100():
    item = fear_item(_fear(), NOW)
    _check_item(item)
    assert item["source"] == "alternative.me"
    assert item["scope"] == "Bitcoin only" and item["title"] == "FEAR OR GREED"
    assert item["credit"] == "Bitcoin, alternative.me"      # what stands by the number
    assert item["value"] == "Fear"                  # the site's own word
    assert item["number"] == 29
    assert item["gauge"] == {"value": 29, "min": 0, "max": 100}


@pytest.mark.parametrize("age_h", [x / 2 for x in range(0, 200)])
def test_fear_is_absent_exactly_when_reading_or_copy_is_over_48_hours_old(age_h):
    age = timedelta(hours=age_h)
    for fresh_reading, fresh_copy in ((True, True), (False, True), (True, False)):
        item = fear_item(_fear(as_of=NOW - (age if not fresh_reading else H),
                               fetched=NOW - (age if not fresh_copy else H)), NOW)
        stale = age > timedelta(hours=48)
        assert (item is None) == (stale and not (fresh_reading and fresh_copy))


def test_fear_is_absent_when_never_fetched_or_malformed():
    assert fear_item(None, NOW) is None
    assert fear_item({}, NOW) is None
    for bad in (_fear(number=101), _fear(number=-1), _fear(number="29"),
                _fear(number=True), _fear(number=29.5), _fear(word=""),
                _fear(word=None), _fear(as_of="yesterday"),
                _fear(as_of=NOW + timedelta(hours=2)), _fear(fetched=None)):
        assert fear_item(bad, NOW) is None, bad


def test_the_fear_screen_never_claims_to_describe_the_whole_market():
    item = fear_item(_fear(), NOW)
    words = " ".join(str(item[k]) for k in ("title", "value", "credit",
                                            "detail", "scope")).lower()
    assert "bitcoin" in words and "market" not in words


# --- swing and 24 h change -----------------------------------------------------

def _daily(n=31, rng=0.02):
    return [{"open": 100.0, "high": 100.0 * (1 + rng), "low": 100.0}
            for _ in range(n)]


def _bars(high=102.0, low=100.0, first=100.0, last=101.0, count=1440,
          age=timedelta(minutes=1)):
    return {"high": high, "low": low, "first_open": first, "last_close": last,
            "count": count, "first_ts": NOW - timedelta(hours=24, minutes=-1),
            "last_ts": NOW - age}


def _stats(**kw):
    return {"bars": {"BTCUSDT": _bars(**kw.pop("bars", {}))},
            "daily": {"BTCUSDT": kw.pop("daily", _daily())}}


def test_swing_word_follows_the_ratio_to_the_median_day_over_many_inputs():
    rng = random.Random(3)
    for _ in range(400):
        usual_pct = rng.uniform(0.005, 0.06)
        span = rng.uniform(0.002, 0.2)
        daily = _daily(rng=usual_pct)
        # a few outlier days must not move the MEDIAN
        daily[0]["high"], daily[1]["high"] = 400.0, 300.0
        swing, _ = day_facts(_stats(bars={"high": 100 * (1 + span)}, daily=daily), NOW)
        ratio = span / usual_pct
        item = swing["BTCUSDT"]
        _check_item(item)
        expected = ("wilder than usual" if ratio >= WILD_AT else
                    "calmer than usual" if ratio <= CALM_AT else "a usual day")
        assert item["value"] == expected, (ratio,)
        assert item["detail"] == f"{ratio:.1f}x a normal day"
        assert item["number"] == pytest.approx(ratio, abs=0.01)
        assert item["height"] == tube_height(ratio) or \
            item["height"] == pytest.approx(tube_height(ratio), abs=0.002)


@pytest.mark.parametrize("ratio,word", [
    (0.5, "calmer than usual"), (0.79, "calmer than usual"),
    (0.85, "a usual day"), (1.0, "a usual day"),
    (1.2, "a usual day"), (1.3, "wilder than usual"),
    (2.1, "wilder than usual")])
def test_the_documented_cuts_are_the_ones_in_the_plan(ratio, word):
    """Pinned on their own: 1.25 and above is wilder, 0.8 and below is calmer."""
    swing, _ = day_facts(_stats(bars={"high": 100 * (1 + 0.02 * ratio)}), NOW)
    assert swing["BTCUSDT"]["value"] == word


def test_the_usual_day_is_the_median_not_the_mean():
    ranges = [0.01] * 20 + [0.5] * 11
    daily = [{"open": 100.0, "high": 100 * (1 + r), "low": 100.0} for r in ranges]
    swing, _ = day_facts(_stats(bars={"high": 102.0}, daily=daily), NOW)
    assert swing["BTCUSDT"]["usual_pct"] == pytest.approx(
        statistics.median(ranges) * 100)


@pytest.mark.parametrize("make", [
    lambda: _stats(bars={"count": MIN_DAY_BARS - 1}),          # too few bars
    lambda: _stats(bars={"age": timedelta(minutes=31)}),        # newest bar is old
    lambda: _stats(daily=_daily(MIN_DAYS - 1)),                 # too few days
    lambda: _stats(daily=_daily(rng=0.0)),                      # no usual range
    lambda: _stats(bars={"high": 99.0}),                        # high under low
    lambda: _stats(bars={"first": 0.0}),
    lambda: {"bars": {"BTCUSDT": None}, "daily": {}},
    lambda: {"bars": {"BTCUSDT": "x"}, "daily": {"BTCUSDT": 5}},
])
def test_swing_is_absent_when_the_data_is_thin_old_or_broken(make):
    swing, _ = day_facts(make(), NOW)
    assert swing == {}


def test_a_coin_with_bars_but_no_daily_history_still_gets_its_change_not_a_swing():
    swing, change = day_facts(_stats(daily=[]), NOW)
    assert swing == {} and "BTCUSDT" in change


def test_nothing_known_gives_nothing():
    for stats in (None, {}, {"bars": {}}, "x", []):
        assert day_facts(stats, NOW) == ({}, {})


def test_change_is_signed_and_toned_by_its_sign():
    rng = random.Random(5)
    for _ in range(300):
        first = rng.uniform(1, 90000)
        pct = rng.uniform(-30, 30)
        last = first * (1 + pct / 100)
        _, change = day_facts(_stats(bars={"first": first, "last": last,
                                           "high": max(first, last) * 1.01,
                                           "low": min(first, last) * 0.99}), NOW)
        item = change["BTCUSDT"]
        _check_item(item)
        shown = f"{pct:+.1f}%"
        if shown in ("+0.0%", "-0.0%"):
            assert item["value"] == "0.0%" and item["tone"] == "neutral"
        else:
            assert item["value"] == shown
            assert item["tone"] == ("good" if pct > 0 else "bad")
        assert item["number"] == pytest.approx(pct, abs=0.01)


# --- bets wiped out ------------------------------------------------------------

def _venue(up=1000.0, down=500.0, covered=60, missing=0):
    return {"covered": covered, "up_lost": up, "down_lost": down, "missing": missing}


def _wipe(**venues):
    return {"minutes": 60, "venues": venues}


def test_a_gap_in_coverage_leaves_the_exchange_out_and_unnamed():
    rng = random.Random(9)
    for _ in range(200):
        covered = rng.randrange(0, 70)
        item = wiped_out_item(_wipe(binance=_venue(covered=60),
                                    okx=_venue(up=7e9, covered=covered)))
        assert item is not None
        if covered == 60:
            assert item["exchanges"] == ["Binance", "OKX"]
        else:
            assert item["exchanges"] == ["Binance"] and item["number"] == 1500.0
            assert "OKX" not in json.dumps(item)


def test_with_no_exchange_fully_covered_the_fact_is_absent_not_zero():
    assert wiped_out_item(_wipe(binance=_venue(covered=59, up=0, down=0))) is None
    assert wiped_out_item(_wipe()) is None
    assert wiped_out_item(None) is None
    assert wiped_out_item({"minutes": 60, "venues": []}) is None
    assert wiped_out_item({"venues": {"binance": _venue()}}) is None  # no window


def test_a_row_without_a_value_would_undercount_so_its_exchange_is_left_out():
    item = wiped_out_item(_wipe(binance=_venue(), okx=_venue(missing=1, up=9e6)))
    assert item["exchanges"] == ["Binance"]
    assert wiped_out_item(_wipe(okx=_venue(missing=3))) is None


def test_which_side_lost_most_follows_the_numbers():
    rng = random.Random(1)
    for _ in range(300):
        up, down = round(rng.uniform(0, 4e6), 2), round(rng.uniform(0, 4e6), 2)
        item = wiped_out_item(_wipe(binance=_venue(up=up, down=down)))
        _check_item(item)
        assert item["number"] == pytest.approx(up + down, abs=0.02)
        assert item["up_lost"] == pytest.approx(up, abs=0.01)
        if up + down < 0.5:
            assert item["value"] == "none" and item["side"] is None
        elif up > down:
            assert item["side"] == "up" and "bets on up lost most" in item["detail"]
        elif down > up:
            assert item["side"] == "down" and "bets on down lost most" in item["detail"]


def test_a_covered_quiet_hour_is_a_true_zero_and_says_which_exchange():
    item = wiped_out_item(_wipe(kraken=_venue(up=0, down=0)))
    assert item["value"] == "none"
    assert "Kraken" in item["detail"] and "BTC and ETH" in item["detail"]


def test_the_exchanges_and_the_scope_are_always_named_not_the_whole_market():
    item = wiped_out_item(_wipe(binance=_venue(), okx=_venue(), bybit=_venue()))
    assert item["where"] == "BTC and ETH on Binance, OKX and Bybit"
    assert item["where"] in item["detail"]


@pytest.mark.parametrize("total,text", [(0.4, None), (999, "$999"), (1500, "$1.5K"),
                                        (123456, "$123K"), (2_300_000, "$2.3M")])
def test_money_is_short_and_plain(total, text):
    item = wiped_out_item(_wipe(binance=_venue(up=total, down=0)))
    if text:
        assert item["value"] == text
        assert len(item["short"]) <= SHORT_MAX


# --- events -------------------------------------------------------------------

TYPES = ("big_move", "streak", "volatility_spike", "volume_anomaly", "gap_open",
         "signal_resolved", "model_losing_streak", "trader_opened", "trader_closed",
         "trader_milestone", "stream_started", "scene_switched")
LONG_NAMES = {"BTCUSDT": "Wonderfulcoinwithanextremelylongname",
              "ETHUSDT": "Ethereumclassicplusplusmaximum"}


def _event(i, kind, rng, minutes_ago=None):
    symbol = rng.choice(["BTCUSDT", "ETHUSDT", "SOLUSDT", None])
    payload = {"direction": rng.choice(["up", "down"]),
               "outcome": rng.choice(["win", "loss"]),
               "return": rng.uniform(-0.5, 0.5), "streak": rng.randrange(0, 999),
               "bars": rng.randrange(0, 9999)}
    return {"id": i, "occurred_at": (NOW - timedelta(
        minutes=minutes_ago if minutes_ago is not None else rng.randrange(0, 5000))
        ).isoformat(), "event_type": kind, "symbol": symbol, "payload": payload}


# --- assembly ------------------------------------------------------------------

def test_every_key_is_present_and_unknowns_are_empty_not_missing():
    facts = market_facts({}, now=NOW)
    assert facts == {"market_fear": None, "swing": {}, "range_24h": {},
                     "wiped_out": None,
                     "change_24h": {}}


def test_a_builder_that_raises_drops_its_own_fact_only(monkeypatch):
    import world.market_facts as mf

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(mf, "fear_item", boom)
    facts = market_facts({}, now=NOW, fear=_fear(), wipeout=_wipe(binance=_venue()),
                         day_stats=_stats())
    assert facts["market_fear"] is None
    assert facts["wiped_out"] and facts["change_24h"] and facts["swing"]


def test_the_robots_score_and_every_old_fact_stay():
    state = {"model": {"accuracy": {"wins": 3, "losses": 2}}, "symbols": {}}
    block = build_room_block(state, now=NOW, fear=_fear(), day_stats=_stats(),
                             wipeout=_wipe(binance=_venue()))
    facts = block["facts"]
    for key in ("screens", "tubes", "score", "last_verdict", "events", "boards",
                "calls", "call_lines", "trader", "trader_profit", "memory"):
        assert key in facts
    assert facts["score"]["value"] == "3 right, 2 wrong"
    for key in ("market_fear", "range_24h", "wiped_out", "change_24h", "panels"):
        assert key in facts
    assert "swing" not in facts                # it is the tube's height and words
    json.dumps(block)


def test_no_jargon_or_markup_anywhere_in_the_new_facts():
    rng = random.Random(4)
    events = [_event(i, rng.choice(TYPES), rng) for i in range(30)]
    facts = market_facts({"recent": events}, now=NOW, fear=_fear(word="Extreme Greed"),
                         day_stats=_stats(), wipeout=_wipe(binance=_venue(),
                                                           kraken=_venue()))
    for text in (v for v in _walk(facts) if isinstance(v, str)):
        assert not any(w in text.lower() for w in FORBIDDEN_WORDS), text
        assert not re.search(r"[<>&\"`\\{}]", text), text


def test_deterministic():
    args = dict(fear=_fear(), day_stats=_stats(), wipeout=_wipe(binance=_venue()))
    assert market_facts({}, now=NOW, **args) == market_facts({}, now=NOW, **args)
