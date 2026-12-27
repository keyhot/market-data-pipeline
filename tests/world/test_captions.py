"""T28: plain-word facts for the room. Pure, deterministic, never invents.

Properties are asserted over many seeded random states, not one hand-made example,
so a mutant that only breaks an uncommon shape still dies."""

import json
import random
import re
from datetime import datetime, timedelta, timezone

import pytest

from world.captions import (
    FORBIDDEN_WORDS,
    SHORT_MAX,
    _price_text,
    open_call_facts,
    room_facts,
    verdict_facts,
)

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
MOODS = ("calm", "bullish", "bearish", "panicked")
TYPES = ("big_move", "streak", "volatility_spike", "volume_anomaly", "gap_open",
         "signal_resolved", "model_losing_streak", "trader_opened",
         "trader_closed", "trader_milestone", "stream_started", "scene_switched")


def _symbol(mood="calm", agitation=0.0, pressure=0.0):
    return {"pressure": pressure, "agitation": agitation, "mood": mood, "tier": 0}


def _state(**kw):
    state = {
        "symbols": {"BTCUSDT": _symbol(), "ETHUSDT": _symbol("bullish", 2.0, 2.0)},
        "model": {"wins": 5, "losses": 5, "resolved": 10, "hit_rate": 0.5,
                  "accuracy": {"window": 50, "resolved": 100, "wins": 52,
                               "losses": 48, "hit_rate": 0.52}},
        "trader": {"open_trades": 2, "profit_pct": 1.234, "mood": "proud"},
        "recent": [{"id": 3, "occurred_at": (NOW - timedelta(minutes=5)).isoformat(),
                    "event_type": "signal_resolved", "symbol": "BTCUSDT",
                    "payload": {"direction": "up", "outcome": "loss"}}],
        "history": {"total_events": 500, "first_seen": "2026-12-24T01:00:00+00:00"},
        "prices": {"BTCUSDT": 97412.3, "ETHUSDT": 3401.55},
    }
    state.update(kw)
    return state


def _walk(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)
    else:
        yield value


def _items(facts, tubes=True):
    out = list(facts["screens"].values())
    if tubes:           # one with nothing to say has no words (test_room_words.py)
        out += facts["tubes"].values()
    out += facts["events"] + [c for c in facts["calls"].values() if c]
    out += [v for v in (facts["score"], facts["last_verdict"], facts["trader"],
                        facts["trader_profit"], facts["memory"]) if v]
    out += [*facts["call_lines"].values(), *facts["boards"].values()]
    return out


def _random_state(rng):
    events = []
    for i in range(rng.randint(0, 8)):
        et = rng.choice(TYPES)
        events.append({
            "id": i, "event_type": et,
            "occurred_at": (NOW - timedelta(
                seconds=rng.randint(-30, 90000))).isoformat(),
            "symbol": rng.choice(["BTCUSDT", "ETHUSDT", "DOGEUSDT", None]),
            "payload": rng.choice([{}, {"return": rng.uniform(-.05, .05)},
                                   {"direction": rng.choice(["up", "down", "x"]),
                                    "outcome": rng.choice(["win", "loss", None]),
                                    "bars": rng.randint(1, 20), "streak": 6}]),
        })
    state = _state(recent=events)
    for key in rng.sample(["model", "trader", "history", "prices"], rng.randint(0, 4)):
        state[key] = rng.choice([None, {}, state[key]])
    return state


def test_every_item_has_the_whole_shape_and_a_short_form():
    facts = room_facts(_state(), now=NOW)
    items = _items(facts, tubes=False)
    assert items
    for item in items:
        assert {"key", "title", "value", "short", "tone", "detail"} <= set(item)
        assert item["tone"] in ("good", "bad", "neutral")
        assert isinstance(item["value"], str) and item["value"]
        assert 0 < len(item["short"]) <= SHORT_MAX
        assert item["detail"] is None or isinstance(item["detail"], str)


def test_every_watched_coin_has_its_name_and_its_lines_with_no_event_at_all():
    """Whatever has or has not happened, a coin the room shows is named."""
    for seen in ({}, {"BTCUSDT": _symbol()}, {"DOGEUSDT": _symbol("panicked", 9.0)}):
        facts = room_facts(_state(symbols=seen, recent=[]), now=NOW, open_calls=[],
                           watched=["ETHUSDT", "BTCUSDT"])
        for symbol, name in (("BTCUSDT", "BITCOIN"), ("ETHUSDT", "ETHEREUM")):
            assert facts["screens"][symbol]["title"] == name
            assert facts["tubes"][symbol]["title"] == name
            assert facts["calls"][symbol] is None
            assert facts["call_lines"][symbol]["value"] == "Robot: no guess right now"
    # a hostile or empty name on the watchlist is not a coin
    odd = room_facts(_state(), now=NOW, watched=["<b>", "", None])
    assert set(odd["tubes"]) == {"BTCUSDT", "ETHUSDT"}


def _open_row(**kw):
    return {"symbol": "BTCUSDT", "interval": "1m", "horizon_bars": 15,
            "direction": "up", "probability": 0.55,
            "signal_timestamp": NOW - timedelta(minutes=5), **kw}


def test_the_line_under_a_chart_says_guess_none_or_unknown_and_nothing_else():
    def line(calls):
        return room_facts(_state(), now=NOW, open_calls=calls)["call_lines"]["BTCUSDT"]
    for way in ("up", "down"):
        said = line([_open_row(direction=way)])
        assert said["value"] == f"Robot's guess: {way}"
        assert said["detail"] == "answer in 10 min"
    due = line([_open_row(signal_timestamp=NOW - timedelta(minutes=20))])
    assert due["detail"] == "checking now"
    assert line([])["value"] == "Robot: no guess right now"
    # Nobody could look: that is not the same as there being none.
    assert "no guess" not in line(None)["value"]
    for calls in ([_open_row()], [], None):
        assert "guess" in line(calls)["value"].lower()


def test_each_board_always_has_something_true_to_say():
    full = room_facts(_state(), now=NOW)
    boards = full["boards"]
    assert boards["score"] == full["score"]
    assert boards["last_verdict"] == full["last_verdict"]
    assert boards["desk"]["value"] == "2 open trades"
    assert boards["desk"]["side"] == {"title": "profit on all closed trades",
                                      "value": "+1.23%", "tone": "good"}
    for n, words in ((0, "no open trades"), (1, "1 open trade"),
                     (12, "12 open trades")):
        desk = room_facts(_state(trader={"open_trades": n}), now=NOW)["boards"]["desk"]
        assert (desk["value"], desk["side"]) == (words, None)
    bare = room_facts({}, now=NOW)["boards"]
    assert [bare[k]["value"] for k in ("score", "last_verdict", "desk")] == [
        "no score yet", "none judged lately", "no news yet"]
    assert bare["desk"]["side"] is None


def test_the_memory_is_worded_as_the_newest_events_not_as_all_of_them():
    """KI-120: the state is folded over a window, 500 events by default."""
    item = room_facts(_state(), now=NOW)["memory"]
    assert item["value"] == "latest 500 events" and "RECENT" in item["title"]


def test_the_example_calm_state_reads_in_plain_words():
    facts = room_facts(_state(), now=NOW)
    assert facts["screens"]["BTCUSDT"]["title"] == "BITCOIN"
    assert facts["screens"]["BTCUSDT"]["value"] == "97,412"
    assert facts["score"]["value"] == "52 right, 48 wrong"
    assert facts["score"]["detail"] == "out of 100 guesses"
    assert facts["last_verdict"]["value"] == "Bitcoin up: wrong"
    assert facts["last_verdict"]["tone"] == "bad"
    assert facts["trader"]["value"] == "2 open"
    assert facts["trader_profit"]["value"] == "+1.23%"
    assert facts["memory"]["value"] == "latest 500 events"


def test_no_jargon_no_markup_over_random_states():
    rng = random.Random(7)
    for _ in range(300):
        facts = room_facts(_random_state(rng), now=NOW)
        for text in (v for v in _walk(facts) if isinstance(v, str)):
            low = text.lower()
            assert not any(w in low for w in FORBIDDEN_WORDS), text
            assert not re.search(r"[<>&\"`]|\\|\{|\}", text), text


def test_hostile_symbol_names_cannot_inject_markup():
    state = _state(symbols={"<B>X&Y": _symbol()}, prices={"<B>X&Y": 1.0})
    facts = room_facts(state, now=NOW)
    for text in (v for v in _walk(facts) if isinstance(v, str)):
        assert not re.search(r"[<>&\"]", text)


def test_deterministic_and_json_safe():
    rng = random.Random(3)
    for _ in range(50):
        state = _random_state(rng)
        a, b = room_facts(state, now=NOW), room_facts(state, now=NOW)
        assert a == b
        json.dumps(a, allow_nan=False)


def test_missing_data_drops_the_item_and_never_invents():
    facts = room_facts({"symbols": {}, "recent": []}, now=NOW)
    assert facts["screens"] == {} and facts["tubes"] == {} and facts["events"] == []
    assert facts["score"] is None and facts["last_verdict"] is None
    assert facts["trader"] is None and facts["trader_profit"] is None
    assert facts["memory"] is None and facts["calls"] == {}
    facts = room_facts(_state(prices={}, trader=None), now=NOW)
    assert "BTCUSDT" not in facts["screens"]      # no price, no price title
    assert "BTCUSDT" in facts["tubes"]            # the mood is still known
    assert facts["trader"] is None
    # no resolved guesses at all: no score, whichever source is asked
    state = _state()
    state["model"] = {"wins": 0, "losses": 0, "resolved": 0, "accuracy":
                      {"resolved": 0, "wins": 0, "losses": 0}}
    assert room_facts(state, now=NOW)["score"] is None


def test_a_win_loss_count_that_does_not_add_up_is_not_shown():
    state = _state()
    state["model"]["accuracy"].update(wins=3, losses=3, resolved=99)
    facts = room_facts(state, now=NOW)
    assert facts["score"] is None or facts["score"]["detail"] != "out of 99 guesses"


def test_score_tone_stays_neutral_when_the_robot_is_close_to_a_coin_flip():
    state = _state()
    state["model"]["accuracy"].update(wins=52, losses=48, resolved=100)
    assert room_facts(state, now=NOW)["score"]["tone"] == "neutral"
    state["model"]["accuracy"].update(wins=80, losses=20, resolved=100)
    assert room_facts(state, now=NOW)["score"]["tone"] == "good"
    state["model"]["accuracy"].update(wins=20, losses=80, resolved=100)
    assert room_facts(state, now=NOW)["score"]["tone"] == "bad"


def test_score_falls_back_to_the_fold_when_accuracy_is_missing():
    state = _state()
    del state["model"]["accuracy"]
    assert room_facts(state, now=NOW)["score"]["value"] == "5 right, 5 wrong"


def test_last_verdict_is_the_newest_resolution_not_the_first_listed():
    old = {"id": 1, "occurred_at": (NOW - timedelta(hours=2)).isoformat(),
           "event_type": "signal_resolved", "symbol": "ETHUSDT",
           "payload": {"direction": "down", "outcome": "win"}}
    new = {"id": 2, "occurred_at": (NOW - timedelta(minutes=1)).isoformat(),
           "event_type": "signal_resolved", "symbol": "BTCUSDT",
           "payload": {"direction": "up", "outcome": "win"}}
    for order in ([old, new], [new, old]):
        verdict = room_facts(_state(recent=order), now=NOW)["last_verdict"]
        assert verdict["value"] == "Bitcoin up: right" and verdict["tone"] == "good"


def test_events_are_newest_first_capped_and_aged_in_words():
    recent = [{"id": i, "occurred_at":
               (NOW - timedelta(minutes=10 * i + 1)).isoformat(),
               "event_type": "big_move", "symbol": "BTCUSDT",
               "payload": {"return": 0.02 if i % 2 else -0.02}} for i in range(9)]
    facts = room_facts(_state(recent=list(reversed(recent))), now=NOW)
    events = facts["events"]
    assert len(events) == 4
    ages = [e["detail"] for e in events]
    assert ages[0] == "1 min ago" and ages[1] == "11 min ago"
    assert events[0]["value"] == "Bitcoin dropped 2.0%" and events[0]["tone"] == "bad"
    assert events[1]["value"] == "Bitcoin jumped 2.0%" and events[1]["tone"] == "good"


def test_unknown_or_malformed_events_are_skipped_not_described():
    junk = [
        {"id": 1, "occurred_at": NOW.isoformat(), "event_type": "scene_switched",
         "symbol": None, "payload": {}},
        {"id": 2, "occurred_at": "not a date", "event_type": "big_move",
         "symbol": "BTCUSDT", "payload": {"return": 0.1}},
        {"id": 3, "occurred_at": NOW.isoformat(), "event_type": "big_move",
         "symbol": "BTCUSDT", "payload": {}},
        {"id": 4, "occurred_at": NOW.isoformat(), "event_type": "signal_resolved",
         "symbol": "BTCUSDT", "payload": {"direction": "sideways", "outcome": "win"}},
    ]
    facts = room_facts(_state(recent=junk), now=NOW)
    assert facts["events"] == [] and facts["last_verdict"] is None


def test_a_future_event_never_reads_as_negative_age():
    ev = {"id": 1, "occurred_at": (NOW + timedelta(minutes=3)).isoformat(),
          "event_type": "big_move", "symbol": "BTCUSDT", "payload": {"return": 0.01}}
    assert room_facts(_state(recent=[ev]), now=NOW)["events"][0]["detail"] == "just now"


def test_unnamed_symbol_shows_its_ticker():
    facts = room_facts(_state(symbols={"SOLUSDT": _symbol()}, prices={}), now=NOW)
    assert facts["tubes"]["SOLUSDT"]["title"] == "SOL"


def test_trader_profit_sign_sets_the_tone_and_flat_is_neutral():
    for pct, tone, text in ((2.0, "good", "+2.00%"), (-0.5, "bad", "-0.50%"),
                            (0.0, "neutral", "0.00%")):
        state = _state(trader={"open_trades": 0, "profit_pct": pct})
        item = room_facts(state, now=NOW)["trader_profit"]
        assert (item["tone"], item["value"]) == (tone, text)
        assert room_facts(state, now=NOW)["trader"]["value"] == "no trade now"


# --- the robot's open calls ------------------------------------------------

def _row(**kw):
    row = {"symbol": "BTCUSDT", "interval": "1m", "horizon_bars": 15,
           "direction": "up", "probability": 0.53,
           "signal_timestamp": NOW - timedelta(minutes=5)}
    row.update(kw)
    return row


def test_an_open_call_states_when_made_and_when_judged():
    call = open_call_facts([_row()], now=NOW)["BTCUSDT"]
    assert call["direction"] == "up"
    assert call["made_at"] == (NOW - timedelta(minutes=5)).isoformat()
    assert call["judge_at"] == (NOW + timedelta(minutes=10)).isoformat()
    assert call["value"] == "Up guess" and call["detail"] == "answer in 10 min"
    assert call["made_ago"] == "5 min ago" and call["status"] == "open"
    assert call["tone"] == "neutral"


def test_no_open_call_is_null_and_junk_rows_are_dropped():
    assert open_call_facts([], now=NOW) == {}
    junk = [_row(direction="sideways"), _row(interval="7d"), _row(horizon_bars=0),
            _row(signal_timestamp=None), _row(symbol=None)]
    assert open_call_facts(junk, now=NOW) == {}
    facts = room_facts(_state(), now=NOW, open_calls=[])
    assert facts["calls"] == {"BTCUSDT": None, "ETHUSDT": None}


def test_the_newest_open_call_per_coin_wins_and_stale_ones_vanish():
    rows = [_row(direction="down", signal_timestamp=NOW - timedelta(minutes=2)),
            _row(direction="up", signal_timestamp=NOW - timedelta(minutes=9))]
    for order in (rows, rows[::-1]):
        assert open_call_facts(order, now=NOW)["BTCUSDT"]["direction"] == "down"
    stale = _row(signal_timestamp=NOW - timedelta(hours=9))
    assert open_call_facts([stale], now=NOW) == {}
    due = _row(signal_timestamp=NOW - timedelta(minutes=20))
    got = open_call_facts([due], now=NOW)["BTCUSDT"]
    assert got["status"] == "due" and got["detail"] == "checking now"


def test_confidence_is_only_ever_said_as_a_coin_flip():
    for p, expect in ((0.50, True), (0.55, True), (0.59, True), (0.6, False),
                      (0.9, False), (None, False), (1.7, False)):
        call = open_call_facts([_row(probability=p)], now=NOW)["BTCUSDT"]
        assert (call["confidence"] is not None) == expect
        if expect:
            assert "coin flip" in call["confidence"]
    # No advice words anywhere, and no probability number leaks out.
    text = json.dumps(open_call_facts([_row()], now=NOW)).lower()
    assert not any(w in text for w in ("buy", "sell", "advice", "sure", "0.53"))


def test_open_calls_never_invent_for_a_coin_the_room_does_not_show():
    facts = room_facts(_state(), now=NOW,
                       open_calls=[_row(symbol="DOGEUSDT"), _row()])
    assert set(facts["calls"]) == {"BTCUSDT", "ETHUSDT"}
    assert facts["calls"]["ETHUSDT"] is None and facts["calls"]["BTCUSDT"]


def test_long_tickers_are_clipped_for_narrow_places_never_dropped():
    long_sym = "DOGEINUUSDT"
    ev = [{"id": 1, "occurred_at": NOW.isoformat(), "event_type": "signal_resolved",
           "symbol": long_sym, "payload": {"direction": "down", "outcome": "loss"}}]
    state = _state(symbols={long_sym: _symbol()}, prices={long_sym: 0.0123}, recent=ev)
    facts = room_facts(state, now=NOW)
    for item in _items(facts, tubes=False):
        assert 0 < len(item["short"]) <= SHORT_MAX
    assert facts["last_verdict"]["value"] == "DOGEINU down: wrong"


def test_a_room_that_knows_nothing_says_so_in_words_on_every_screen_and_plate():
    from world.captions import waiting_facts

    facts = waiting_facts(["BTCUSDT", "ETHUSDT", "DOGEUSDT"], {"DOGEUSDT": "Doge"})
    for kind in ("tubes", "call_lines", "change_24h", "range_24h"):
        assert list(facts[kind]) == ["BTCUSDT", "ETHUSDT", "DOGEUSDT"], kind
    assert facts["tubes"]["BTCUSDT"]["title"] == "BITCOIN"
    assert facts["tubes"]["DOGEUSDT"]["title"] == "DOGE"
    assert facts["change_24h"]["ETHUSDT"]["title"] == "ETHEREUM 24 H"
    kinds = ("tubes", "call_lines", "change_24h", "range_24h")
    items = [*(i for k in kinds for i in facts[k].values()),
             facts["market_fear"], facts["wiped_out"],
             facts["boards"]["desk"], facts["boards"]["last_verdict"]]
    for item in items:
        starts = item["key"].startswith("call_line:")     # the only words on show (R2)
        assert item["value"] == (
            "Robot is starting up" if starts else "waiting for data")
        assert 0 < len(item["short"]) <= SHORT_MAX
        text = json.dumps(item).lower()
        assert not any(word in text for word in FORBIDDEN_WORDS) and "<" not in text
    assert facts["boards"]["desk"]["side"] is None


def test_waiting_facts_leave_out_what_is_not_a_symbol():
    from world.captions import waiting_facts

    facts = waiting_facts(["BTCUSDT", "<b>", 7], None)
    assert list(facts["tubes"]) == ["BTCUSDT"]
    assert waiting_facts([])["tubes"] == {}


# --- the guess and its verdict (S24 T33) ------------------------------------------


def _resolved(**payload):
    return {
        "id": 3,
        "event_type": "signal_resolved",
        "symbol": "BTCUSDT",
        "severity": 20.0,
        "occurred_at": NOW - timedelta(minutes=2),
        "payload": {
            "direction": "up",
            "outcome": "win",
            "realized_return": 0.0021,
            **payload,
        },
    }


def test_a_guess_says_its_way_and_the_minutes_it_has_left():
    def call(ago, **kw):
        return open_call_facts(
            [_row(signal_timestamp=NOW - timedelta(minutes=ago), **kw)], now=NOW
        )["BTCUSDT"]

    assert [call(2)["mark"], call(2, direction="down")["mark"]] == ["UP?", "DOWN?"]
    left = [call(ago)["gauge"]["value"] for ago in range(0, 20)]
    assert left == sorted(left, reverse=True) and left[0] == 15 and left[-1] == 0
    for ago in range(0, 15):
        one = call(ago)  # the bar and the words tell the same time
        assert one["detail"] == f"answer in {one['gauge']['value']} min"
        assert one["gauge"]["max"] == 15
    assert [call(ago)["soon"] for ago in (2, 11, 12, 14)] == [False, False, True, True]
    # Only one that was made just now may be acted out, and never one that is due.
    assert [call(ago)["fresh"] for ago in (1, 6, 7, 16)] == [True, True, False, False]
    assert call(2)["before"]["value"] == "Robot is thinking"


@pytest.mark.parametrize(
    "way, outcome, move, said, went",
    [
        ("up", "win", 0.0021, "guessed up, it rose 0.21%", "up"),
        ("up", "loss", -0.0034, "guessed up, it fell 0.34%", "down"),
        ("down", "win", -0.0021, "guessed down, it fell 0.21%", "down"),
        ("down", "loss", 0.0034, "guessed down, it rose 0.34%", "up"),
        ("up", "win", 0.00001, "guessed up, it hardly moved", "up"),
        ("down", "loss", 0.0, "guessed down, it hardly moved", "flat"),
    ],
)
def test_a_verdict_says_right_or_wrong_and_what_the_price_did(
    way, outcome, move, said, went
):
    got = verdict_facts(
        _resolved(direction=way, outcome=outcome, realized_return=move), now=NOW
    )
    right = outcome == "win"
    assert got["value"] == f"Robot was {'right' if right else 'wrong'}"
    assert (got["mark"], got["tone"]) == (
        ("RIGHT", "good") if right else ("WRONG", "bad")
    )
    assert got["detail"] == said and got["went"] == went and got["direction"] == way
    assert got["judged_at"] == (NOW - timedelta(minutes=2)).isoformat()
    # The board gets the very item it will get from the state a minute later.
    assert got["board"]["value"] == f"Bitcoin {way}: {'right' if right else 'wrong'}"
    json.dumps(got)


def test_a_verdict_is_only_ever_what_the_result_says():
    for bad in (
        {"outcome": None},
        {"outcome": "void"},
        {"outcome": ""},
        {"direction": "sideways"},
        {"direction": None},
        {"realized_return": -0.002},  # right, though it went the other way
        {"outcome": "loss"},
    ):  # wrong, though it went that way
        assert verdict_facts(_resolved(**bad), now=NOW) is None, bad
    # Not knowing how far is no reason to be silent, and none to say a number.
    for unknown in (None, "far", float("nan")):
        got = verdict_facts(_resolved(realized_return=unknown), now=NOW)
        assert (
            got["value"] == "Robot was right"
            and got["detail"] is None
            and got["went"] is None
        )
    assert verdict_facts({**_resolved(), "event_type": "big_move"}, now=NOW) is None
    assert verdict_facts({**_resolved(), "occurred_at": None}, now=NOW) is None


@pytest.mark.parametrize("price", [97412.4, 312.0, 12.3, 0.52, 0.1, 0.0999, 0.012,
                                   0.0004567, 0.0000123, 4.5e-8, 1.2e-8])
def test_a_price_above_nothing_never_reads_as_nothing(price):
    text, short = _price_text(price)
    assert float(text.replace(",", "")) == pytest.approx(price, rel=0.01)
    assert len(short) <= SHORT_MAX and re.search(r"[1-9]", short)


def test_a_price_too_small_for_its_place_is_said_in_words_and_none_is_zero():
    assert _price_text(3e-13) == ("almost 0", "almost 0")
    assert _price_text(0.0) == ("0.00", "0.00")
    assert _price_text(0.0000123)[0] == "0.0000123"
