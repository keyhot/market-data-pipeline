"""S24 R2: the words of the seven smaller screens. Pure: no network, no Postgres.

The rules, over many inputs: nothing invented, unknown is never zero, plain words, and
every text comes with a way of saying it that is short enough (the pixels are counted by
tests/api/room3d/test_room3d_screens.py)."""

import json
import random
import re
from datetime import datetime, timedelta, timezone

import pytest

from world.captions import FORBIDDEN_WORDS
from world.market_facts import market_facts
from world.room import build_room_block, stage_event
from world.screens import (
    COLUMN_ROWS,
    LOG_ROWS,
    later_screens,
    log_column,
    log_line,
    log_screen,
    record_screen,
    room_screens,
    trades_screen,
)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
BTC, ETH = "BTCUSDT", "ETHUSDT"
NAMES = {"fear", "log", "record", "day", "swing", "bets", "trades"}


def _call(minutes_ago, outcome="win", symbol=BTC, horizon=15):
    return {
        "symbol": symbol,
        "interval": "1m",
        "horizon_bars": horizon,
        "signal_timestamp": NOW - timedelta(minutes=minutes_ago + horizon),
        "direction": "up",
        "outcome": outcome,
    }


def _event(kind, minutes_ago=5, symbol=BTC, ident=1, **payload):
    return {
        "id": ident,
        "event_type": kind,
        "symbol": symbol,
        "severity": 5.0,
        "occurred_at": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
        "payload": payload,
    }


def _day(ratio=1.0, price=97412.0, gap=0):
    low = price * (1 - 0.01 * ratio)
    return (
        {
            "high": low + price * 0.02 * ratio,
            "low": low,
            "first_open": price * 0.99,
            "last_close": price,
            "count": 1440 - gap,
            "first_ts": NOW - timedelta(hours=24),
            "last_ts": NOW,
        },
        [{"open": 100.0, "high": 102.0, "low": 100.0}] * 31,
    )


def _stats(**coins):
    return {
        "bars": {s: d[0] for s, d in coins.items()},
        "daily": {s: d[1] for s, d in coins.items()},
    }


def _block(stats=None, ages=None, **kw):
    state = {"prices": {BTC: 97412.0, ETH: 3421.5}, "symbols": {}}
    times = {
        s: (NOW - timedelta(minutes=(ages or {}).get(s, 1))).isoformat()
        for s in (BTC, ETH)
    }
    return build_room_block(
        {**state, **kw.pop("state", {})},
        now=NOW,
        watched=[BTC, ETH],
        day_stats=stats,
        price_times=times,
        **kw,
    )["facts"]


def test_with_nothing_known_every_screen_says_so_and_none_shows_a_number():
    screens = _block()["panels"]
    assert set(screens) == NAMES
    for name, screen in screens.items():
        assert screen["title"] and screen["quiet"], name
        words = re.sub("(24|1) H(OURS)?", "", json.dumps(screen))
        assert not re.search(r"\d", words), name


def test_one_missing_source_leaves_the_others_alone():
    wipe = {
        "minutes": 60,
        "venues": {
            "okx": {"covered": 60, "up_lost": 9.0, "missing": 0, "down_lost": 1.0}
        },
    }
    screens = _block(
        _stats(BTCUSDT=_day(), ETHUSDT=_day()), wipeout=wipe, judged=[_call(3)]
    )["panels"]
    assert {n for n, s in screens.items() if s.get("quiet")} == {
        "fear",
        "log",
        "trades",
    }


# --- the robot's record ------------------------------------------------------------


def test_the_grid_is_in_the_order_the_guesses_were_judged_and_the_counts_are_its_own():
    rng = random.Random(3)
    for n in (1, 2, 37, 99, 100):
        rows = [
            _call(
                i,
                rng.choice(["win", "loss"]),
                rng.choice([BTC, ETH]),
                rng.choice([5, 15]),
            )
            for i in range(n)
        ]
        want = [int(r["outcome"] == "win") for r in reversed(rows)]
        rng.shuffle(rows)
        got = record_screen(rows)
        assert got["marks"] == want
        assert got["right"] == sum(want) and got["wrong"] == n - sum(want)
        assert got["note"] == (["last", "100"] if n == 100 else [str(n), "so far"])


def test_no_guess_judged_and_nobody_could_look_are_two_things():
    assert record_screen([])["quiet"] != record_screen(None)["quiet"]
    assert record_screen([_call(1, "void"), {}, None]) == record_screen([])


# --- the day and the swing ------------------------------------------------------------


def test_the_day_shows_where_the_price_stands_between_low_and_high():
    row = _block(_stats(BTCUSDT=_day()))["panels"]["day"]["rows"][0]
    assert (row["low"], row["high"]) == ("96,438", "98,386")
    assert row["at"] == pytest.approx(0.5, abs=0.01) and row["change"] == "+1.0%"


def test_a_coin_without_a_day_says_so_beside_the_one_that_has_one():
    for screen in ("day", "swing"):
        first, second = _block(_stats(BTCUSDT=_day()))["panels"][screen]["rows"]
        assert not first.get("quiet") and second["quiet"] and second["symbol"] == ETH


def test_a_day_with_a_hole_has_a_change_and_no_low_or_high():
    row = _block(_stats(BTCUSDT=_day(gap=100)))["panels"]["day"]["rows"][0]
    assert row["change"] and row["low"] is row["high"] is row["at"] is None


def test_an_old_price_takes_its_coins_day_and_each_row_knows_what_to_say_then():
    stats = _stats(BTCUSDT=_day(), ETHUSDT=_day())
    fresh, old = _block(stats)["panels"], _block(stats, ages={BTC: 23})["panels"]
    for screen in ("day", "swing"):
        assert fresh[screen]["rows"][0]["later"] == old[screen]["rows"][0]
        assert old[screen]["rows"][0]["quiet"][0] == "no new price"
        assert not old[screen]["rows"][1].get("quiet")


@pytest.mark.parametrize("ratio, word", [(0.3, "calm"), (1.0, "usual"), (2.5, "wild")])
def test_the_swing_is_a_word_and_a_usual_day_is_the_middle_of_its_bar(ratio, word):
    row = _block(_stats(BTCUSDT=_day(ratio)))["panels"]["swing"]["rows"][0]
    assert row["word"] == word and (row["share"] > 0.6) == (word == "wild")
    assert row["share"] == pytest.approx(0.5, abs=0.02) or word != "usual"


# --- people's bets -------------------------------------------------------------------


def _bets(up, down, steps=True, covered=60):
    row = {"covered": covered, "up_lost": up, "down_lost": down, "missing": 0}
    if steps:
        row["steps"] = [0.0] * 11 + [up + down]
    return _block(wipeout={"minutes": 60, "venues": {"okx": row}})["panels"]["bets"]


@pytest.mark.parametrize(
    "up, down, total, side",
    [
        (0, 0, "$0", None),
        (3e6, 1.2e6, "$4.2M", "mostly bet up"),
        (0, 1.2e9, "$1.2B", "mostly bet down"),
        (9.9996e8, 0, "$1.0B", "mostly bet up"),
        (5, 5, "$10", "both ways alike"),
        (99_960, 0, "$100K", "mostly bet up"),
        (999_700, 0, "$1.0M", "mostly bet up"),
    ],
)
def test_the_bets_say_how_much_and_which_way(up, down, total, side):
    got = _bets(up, down)
    assert got["sum"] == total and got["side"] == side


def test_a_known_zero_is_a_zero_and_a_gap_is_not():
    assert _bets(0, 0)["sum"] == "$0" and _bets(0, 0)["bars"] is None
    assert "sum" not in _bets(0, 0, covered=59) and _bets(0, 0, covered=59)["quiet"]


def test_the_hourly_shape_is_there_only_when_it_was_counted():
    assert _bets(3, 1)["bars"] == [0.0] * 11 + [1.0]
    assert _bets(3, 1, steps=False)["bars"] is None


# --- the trader ----------------------------------------


def _open(pair="BTC/USDT", rate=None, minutes=125, baseline=False):
    return {
        "pair": pair,
        "open_rate": rate,
        "baseline": baseline,
        "since": NOW - timedelta(minutes=minutes),
    }


def _trades(*trades, profit=None, seen=True, prices=None):
    return trades_screen(
        {"seen": seen, "open": list(trades), "profit_pct": profit},
        {BTC: 100.0} if prices is None else prices,
        NOW,
    )


def test_the_trader_always_says_that_the_money_is_practice_money():
    for screen in (
        _trades(),
        _trades(_open()),
        _trades(seen=False),
        trades_screen(None, {}, NOW),
    ):
        assert screen["note"] == "practice money"


def test_a_trade_shows_its_gain_only_when_both_prices_are_known():
    row = _trades(_open(rate=80.0))["open"][0]
    assert (row["result"], row["tone"]) == (["+25.00%"], "good")
    assert row["later"]["result"] == ["open"]
    assert _trades(_open(rate=80.0), prices={})["open"][0]["result"][0] == "open 2 h"
    assert _trades(_open())["open"][0]["result"][0] == "open 2 h"
    # Seen open when we first looked: nobody knows since when.
    assert _trades(_open(baseline=True))["open"][0]["result"][0] == "open"


def test_a_trade_in_a_coin_with_an_old_price_tells_no_gain():
    book = {"seen": True, "profit_pct": None, "open": [_open(rate=77929.6)]}
    now, late = (_block(ages={BTC: age}, trades=book)["panels"]["trades"]["open"][0]
                 for age in (1, 23))
    assert now["result"] == ["+25.00%"] and late["result"][0] == "open 2 h"
    assert late["tone"] == "neutral"


def test_none_open_none_ever_and_not_known_are_three_things():
    none, never, unknown = _trades(), _trades(seen=False), trades_screen(None, {}, NOW)
    assert none["none"] == "no trade now" and not none.get("quiet")
    assert never["quiet"] != unknown["quiet"]


def test_five_open_trades_show_two_and_count_the_rest():
    got = _trades(*[_open() for _ in range(5)], profit=12.345)
    assert len(got["open"]) == 2 and got["more"] == "+3 more"
    assert got["total"]["value"] == "+12.35%" and got["total"]["tone"] == "good"
    assert _trades(profit=0.0)["total"]["value"] == "0.00%"
    assert _trades()["total"] is None  # none closed: nothing to say


# --- the log ----------------------------------------


def test_the_log_is_newest_first_and_says_how_long_ago():
    events = [
        _event("big_move", m, ident=m + 1, **{"return": 0.002})
        for m in (0, 7, 59, 60, 23 * 60, 3 * 24 * 60, 9, 10, 11, 12)
    ]
    got = log_screen({"recent": events}, NOW)["lines"]
    assert len(got) == LOG_ROWS
    assert [line["when"] for line in got][:6] == [
        "now",
        "7 min",
        "9 min",
        "10 min",
        "11 min",
        "12 min",
    ]
    assert got[-1]["when"] == "59 min" and got[0]["said"][0] == "BTC rose 0.2%"


def test_hours_and_days_are_told_as_such():
    for minutes, told in ((60, "1 h"), (23 * 60 + 59, "23 h"), (24 * 60, "1 d")):
        assert log_line(_event("gap_open", minutes), NOW)["when"] == told


def test_a_move_too_small_for_one_digit_is_never_written_as_zero():
    for move in (0.0002, -0.0004, 0.00001):
        said = log_line(_event("big_move", **{"return": move}), NOW)["said"]
        assert all(re.search(r"[1-9]", text) for text in said), said


def test_the_log_skips_what_it_cannot_say_and_says_so_when_there_is_nothing():
    junk = [
        "x",
        None,
        _event("stream_started"),
        _event("big_move", **{"return": "x"}),
        _event("signal_resolved", direction="up", outcome="void"),
        {**_event("gap_open"), "occurred_at": "soon"},
    ]
    for state in ({"recent": junk}, {}, None):
        assert log_screen(state, NOW)["quiet"] and "lines" not in log_screen(state, NOW)


def test_a_verdict_brings_the_very_line_the_log_will_have():
    event = _event(
        "signal_resolved", 2, direction="up", outcome="loss", realized_return=-0.002
    )
    line = stage_event(event, now=NOW)["room"]["verdict"]["log"]
    assert line["said"][0] == "robot wrong: BTC" and line["tone"] == "bad"
    assert line == log_screen({"recent": [event]}, NOW)["lines"][0]


def test_a_trade_we_did_not_see_begin_is_held_not_bought():
    pair = {"pair": "BTC/USDT"}
    assert (
        "buys" in log_line(_event("trader_opened", symbol=None, **pair), NOW)["said"][0]
    )
    held = log_line(_event("trader_opened", symbol=None, baseline=True, **pair), NOW)
    assert "holds" in held["said"][0]


# --- all of them ----------------------------------------


def test_what_is_left_when_nobody_answers_has_no_time_in_it():
    screens = room_screens({}, market_facts({}, now=NOW), coins=[BTC], now=NOW)
    screens["log"] = log_screen({"recent": [_event("gap_open", 7)]}, NOW)
    later = later_screens(screens)
    assert set(later) == {"bets", "log"} and later["bets"]["quiet"]
    assert (
        later["log"]["lines"][0]["when"] is None and screens["log"]["lines"][0]["when"]
    )


def test_plain_words_only_and_no_markup():
    events = [
        _event(
            kind,
            i,
            ident=i,
            direction="up",
            outcome="win",
            streak=7,
            bars=12,
            pair="BTC/USDT",
            profit_pct=5.1,
            **{"return": 0.1},
        )
        for i, kind in enumerate(
            (
                "big_move",
                "streak",
                "volatility_spike",
                "volume_anomaly",
                "gap_open",
                "signal_resolved",
                "model_losing_streak",
                "trader_opened",
            )
        )
    ]
    evil = {**_event("gap_open", ident=99), "symbol": "<b>X</b>"}
    text = json.dumps(
        _block(
            _stats(BTCUSDT=_day()), state={"recent": [*events, evil]}, judged=[_call(1)]
        )["panels"]
    ).lower()
    assert text.count('"said"') == LOG_ROWS
    assert not any(bad in text for bad in (*FORBIDDEN_WORDS, "<", "buy now", "should"))
    assert "liquidat" not in text


def _stored(minutes, kind, ident, symbol=ETH, **payload):
    then = NOW - timedelta(minutes=minutes)
    return {"id": ident, "event_type": kind, "symbol": symbol, "severity": 2.0,
            "occurred_at": then.isoformat(), "payload": payload}


def test_the_column_says_it_in_sentences_newest_first():
    got = log_column([
        _stored(90, "trader_opened", 1, None, pair="ETH/USDT"),
        _stored(0, "signal_resolved", 5, direction="down", outcome="loss",
                probability=.6),
        _stored(12, "commentary_spoken", 4, None, character="optimist",
                text=" Up we go! "),
        _stored(12, "scene_switched", 3, None, scene="world-focus"),
        _stored(13, "stream_dropped", 2, None, reason="network"),
    ], NOW)
    assert [(r["when"], r["text"], r["tone"]) for r in got["lines"]] == [
        ("just now", "Robot's Ethereum down guess was wrong", "bad"),
        ("12 min ago", '"Up we go!"', "said"),
        ("1 h ago", "Trader buys ETH", "trader"),
    ]
    assert len({r["key"] for r in got["lines"]}) == 3


def test_the_column_keeps_a_key_for_an_event_and_ends_somewhere():
    many = [_stored(i, "signal_resolved", 1000 - i, direction="up", outcome="win",
                   probability=.6) for i in range(60)]
    lines = log_column(many, NOW)["lines"]
    assert len(lines) == COLUMN_ROWS
    later = log_column(many, NOW + timedelta(minutes=5))["lines"]
    assert [r["key"] for r in lines] == [r["key"] for r in later]


def test_the_column_with_nothing_to_say_says_that():
    bad = [_stored(1, "commentary_spoken", 1, None, text=7),
           {"event_type": "commentary_spoken", "payload": None, "occurred_at": "x"},
           _stored(1, "commentary_spoken", 2, None, text="  "),
           _stored(1, "big_move", 3)]
    for events in ([], bad):
        got = log_column(events, NOW)
        assert "lines" not in got and got["quiet"]
