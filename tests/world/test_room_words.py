"""S24 T23 fix round: words that say what a thing means. Which price is old, what the
height of a tube is, what the bottom strip and the big callout say. Pure."""

import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from world.captions import (
    FORBIDDEN_WORDS,
    PRICE_SLACK,
    room_facts,
    verdict_facts,
    waiting_facts,
)
from world.market_facts import TUBE_SCALE, range_facts, tube_height
from world.monitors import STALE_AFTER_SECONDS
from world.room import build_room_block, stage_event
from world.state import _mood

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
CLOCK = NOW + timedelta(seconds=37)           # the words' clock has whole minutes only
BTC, ETH = "BTCUSDT", "ETHUSDT"
STATE = {"prices": {BTC: 97412.3, ETH: 3421.5}, "symbols": {BTC: None, ETH: None}}


def _facts(ages, state=STATE, **kw):
    times = {s: (CLOCK - timedelta(seconds=a)).isoformat() for s, a in ages.items()}
    return room_facts(state, now=NOW, clock=CLOCK, price_times=times, **kw)


# --- a price that is old (M3) ------------------------------------------------------


@pytest.mark.parametrize("age, old", [(0, False), (125, False), (179, False),
                                      (180, False), (181, True), (1400, True)])
def test_a_price_is_old_from_three_minutes_by_the_servers_own_clock(age, old):
    """The same rule and the same number as the candles under it."""
    item = _facts({BTC: age, ETH: 60})["screens"][BTC]
    assert (item["old"] is not None) == old
    assert item["value"] == "97,412"                    # the number itself stays
    if old:
        assert item["old"]["value"] == "No new price"
        assert item["old"]["detail"] == f"last one {age // 60} min ago"


def test_a_price_nobody_can_date_is_not_shown_as_new_nor_called_old():
    for times in ({}, {BTC: None}, {BTC: "yesterday"}):
        facts = room_facts(STATE, now=NOW, clock=CLOCK, price_times=times)
        item = facts["screens"][BTC]
        assert item["old"]["value"] == "Price may be old"
        assert item["old"]["detail"] is None
    # A caller that has no times at all makes no claim about age.
    assert room_facts(STATE, now=NOW)["screens"][BTC]["old"] is None


def test_the_answer_says_how_long_it_may_be_believed_without_another_one():
    """A page that has lost its connection cannot ask how old a price is."""
    for age in range(0, 600, 7):
        item = _facts({BTC: age, ETH: 60})["screens"][BTC]
        left = max(0, STALE_AFTER_SECONDS - age) + PRICE_SLACK
        assert item["keeps"] == left
        # A healthy page asks again every 60 s: it never runs out. A price is at the
        # very most this old when the page gives up on it.
        assert item["keeps"] > 60 and age + left <= max(age, 180) + PRICE_SLACK
        assert item["later"]["value"] == "No new price"
        assert item["later"]["detail"] == "for a few minutes"


def test_the_robot_does_not_beam_beside_an_old_price():
    assert _facts({BTC: 60, ETH: 60})["robot_mood"] is None
    for ages in ({BTC: 900, ETH: 60}, {BTC: 60, ETH: 900}, {BTC: 900, ETH: 900}):
        assert _facts(ages)["robot_mood"] == "neutral"


# --- the height of a tube (F1, F2) ---------------------------------------------------


def _day(ratio, *, price=97412.0, usual=0.02, gap=0, age=1, days=31):
    """Raw day stats of a coin whose last 24 hours swung `ratio` times a usual day."""
    low = price * (1 - usual * ratio / 2)
    return ({"high": low + price * usual * ratio, "low": low, "first_open": price,
             "last_close": price, "count": 1440 - gap,
             "first_ts": NOW - timedelta(hours=24),
             "last_ts": NOW - timedelta(minutes=age)},
            [{"open": 100.0, "high": 100.0 * (1 + usual), "low": 100.0}] * days)


def _block(ratios, state=STATE, ages=None, **kw):
    days = {s: _day(r, **kw) for s, r in ratios.items()}
    stats = {"bars": {s: d[0] for s, d in days.items()},
             "daily": {s: d[1] for s, d in days.items()}}
    times = {s: (CLOCK - timedelta(seconds=(ages or {}).get(s, 60))).isoformat()
             for s in state.get("prices", {})}
    return build_room_block(state, now=NOW, clock=CLOCK, watched=[BTC, ETH],
                            day_stats=stats, price_times=times)["facts"]


def test_a_usual_day_stands_exactly_at_the_middle_mark():
    marks = {m["word"]: m["height"] for m in TUBE_SCALE}
    assert list(marks) == ["WILD", "USUAL", "CALM"]
    assert marks["USUAL"] == 0.5 == tube_height(1.0)
    assert marks["CALM"] < 0.25 and marks["WILD"] > 0.75
    assert marks["WILD"] - 0.5 == pytest.approx(0.5 - marks["CALM"])


def test_the_height_rises_with_the_swing_and_never_leaves_the_glass():
    rng = random.Random(8)
    ratios = sorted([0.0, 1e-9, 1e9, *(10 ** rng.uniform(-3, 3) for _ in range(500))])
    heights = [tube_height(r) for r in ratios]
    assert heights == sorted(heights)
    assert min(heights) >= 0.1 and max(heights) <= 0.9
    near = [tube_height(0.3 + i / 10) for i in range(40)]
    assert len(set(near)) == len(near)              # no flat stretch where days are
    for r in (0.5, 0.8, 0.95):                      # half is as calm as double is wild
        assert tube_height(r) + tube_height(1 / r) == pytest.approx(1, abs=0.002)


def test_the_words_the_marks_and_the_height_of_a_tube_agree():
    rng = random.Random(23)
    for _ in range(400):
        ratio = 2 ** rng.uniform(-3, 3.5)
        tube = _block({BTC: ratio})["tubes"][BTC]
        assert tube["height"] == tube_height(ratio) or \
            tube["height"] == pytest.approx(tube_height(ratio), abs=0.002)
        word = tube["value"]
        assert (word == "wilder than usual") == (tube["height"] >= tube_height(1.25))
        assert (word == "calmer than usual") == (tube["height"] <= tube_height(0.8))
        assert word in ("wilder than usual", "calmer than usual",
                        "a usual day")


def _moved(kind="big_move", minutes=3, symbol=BTC, **payload):
    return {"id": 5, "event_type": kind, "symbol": symbol, "severity": 13.9, "tier": 3,
            "occurred_at": (NOW - timedelta(minutes=minutes)).isoformat(),
            "payload": payload}


def _state(mood, *events):
    pressure = {"bullish": 3.0, "bearish": -3.0}.get(mood, 0.0)
    agitation = 7.0 if mood == "panicked" else 0.0
    assert _mood(pressure, agitation) == mood
    return {**STATE, "recent": list(events),
            "symbols": {BTC: {"pressure": pressure, "agitation": agitation,
                              "mood": mood}}}


DROP, JUMP = {"return": -0.05}, {"return": 0.05}


@pytest.mark.parametrize("mood, event, said", [
    ("bearish", _moved(**DROP), "falling now"),
    ("bullish", _moved(**JUMP), "rising now"),
    ("bearish", _moved("streak", direction="down", bars=9), "falling now"),
    ("panicked", _moved("volatility_spike", ratio=5), "jumpy now"),
    ("bearish", _moved(minutes=16, **DROP), None),    # its "now" is over
    ("bearish", _moved(**JUMP), None),        # the last move went the other way
    ("bearish", _moved(symbol=ETH, **DROP), None), ("bearish", None, None),
    ("calm", _moved(**DROP), None), ("calm", None, None)])
def test_a_plate_names_a_direction_or_an_alarm_only_while_it_is_true(mood, event, said):
    """A mood fades with the next events, not with time (KI-041's cousin): the word on
    the plate asks how long ago it really moved."""
    tube = _block({BTC: 1.0}, _state(mood, *([event] if event else [])))["tubes"][BTC]
    assert (tube["mood"] and tube["mood"]["value"]) == said
    if said:
        assert tube["mood"]["tone"] == ("good" if said == "rising now" else "bad")
    assert tube["value"] == "a usual day"          # whatever happens just now
    words = json.dumps(tube).lower()
    assert "quiet" not in words and '"calm' not in words and '"wild"' not in words


def test_the_odd_mixes_say_when_each_thing_is_true():
    fall = _block({BTC: 1.0, ETH: 2.6}, _state("bearish", _moved(**DROP)))["tubes"]
    assert fall[BTC]["value"] == "a usual day"
    assert fall[BTC]["mood"]["value"] == "falling now"
    assert (fall[ETH]["value"], fall[ETH]["mood"]) == ("wilder than usual", None)
    assert fall[ETH]["height"] > fall[BTC]["height"] == 0.5


@pytest.mark.parametrize("facts", [
    lambda: _block({}), lambda: _block({BTC: 1.4}, days=5),
    lambda: _block({BTC: 1.4}, ages={BTC: 200}),          # the price itself is old
    lambda: _block({BTC: 1.4}, age=40)],
    ids=["none", "few days", "old price", "old bars"])
def test_a_tube_nobody_can_measure_claims_nothing(facts):
    tube = facts()["tubes"][BTC]
    assert tube["title"] == "BITCOIN"
    assert tube["height"] is tube["value"] is tube["mood"] is None


def test_the_plain_words_hold_and_a_waiting_room_has_no_scale():
    text = json.dumps([TUBE_SCALE, _block({BTC: 3.0, ETH: 0.3})["tubes"]]).lower()
    assert not any(bad in text for bad in (*FORBIDDEN_WORDS, "push"))
    waits = waiting_facts([BTC])
    assert "tube_scale" not in waits and waits["tubes"][BTC].get("height") is None


# --- the lowest and the highest price of 24 hours (F3) -------------------------------


def test_the_range_screen_shows_low_high_and_where_the_price_is():
    got = _block({BTC: 1.0, ETH: 1.0})["range_24h"][BTC]
    assert got["title"] == "BITCOIN 24 H"
    assert got["over"] == ["lowest", "highest"]
    assert got["ends"] == [["96,438", "98,386"], ["96.4k", "98.4k"]]
    gauge = got["gauge"]
    assert gauge["min"] < gauge["value"] < gauge["max"]
    share = (gauge["value"] - gauge["min"]) / (gauge["max"] - gauge["min"])
    assert share == pytest.approx(0.5, abs=0.01)


def test_the_range_is_really_of_the_last_24_hours_or_not_there():
    assert BTC in _block({BTC: 1.0}, gap=15)["range_24h"]
    for bad in (dict(gap=16), dict(age=31)):
        assert _block({BTC: 1.0}, **bad)["range_24h"] == {}, bad
    late = _block({BTC: 1.0}, ages={BTC: 200})                         # "No new price"
    assert late["range_24h"] == late["change_24h"] == {}
    # It needs no usual day to compare with.
    few = _block({BTC: 1.0}, days=3)
    assert BTC in few["range_24h"] and few["tubes"][BTC]["height"] is None


def test_a_price_never_stands_outside_its_own_range():
    for last in (90.0, 100.0, 104.0, 120.0):
        bars = {**_day(1.0, price=100.0)[0], "last_close": last}
        got = range_facts({"bars": {BTC: bars}}, NOW)[BTC]["gauge"]
        assert got["min"] <= got["value"] <= got["max"]


def test_a_flat_day_has_no_range_to_show():
    bars, _ = _day(0.0)
    assert range_facts({"bars": {BTC: bars}}, NOW) == {}


# --- the span of a chart, the log, the bubble (F4, F5, F6) ---------------------------


def test_the_chart_gets_its_span_in_words_unless_its_price_is_old():
    assert _facts({BTC: 60, ETH: 900})["screens"][BTC]["span"] == "last # min"
    assert _facts({BTC: 60, ETH: 900})["screens"][ETH]["span"] is None


@pytest.mark.parametrize("text, said", [
    ("A 14 sigma push on BTCUSDT.", "A 14 sigma push on Bitcoin."),
    ("ETHUSDT gapped, BTCUSDT did not", "Ethereum gapped, Bitcoin did not"),
    ("In on BTC/USDT", "In on Bitcoin"), ("SOLUSDT woke up", "SOL woke up")])
def test_a_bubble_calls_a_coin_by_its_name(text, said):
    event = _event("commentary_spoken", 0, text=text, character="optimist")
    got = stage_event(event, now=NOW)
    assert got["room"] == {"said": said, "by": "trader"}
    assert got["payload"]["text"] == text             # the director's own stays


def test_a_bubble_without_a_coin_is_left_alone():
    event = _event("commentary_spoken", 0, None, text="Called it. USD is not a coin.")
    assert stage_event(event, now=NOW) == {**event, "room": {"by": "robot"}}
    broken = _event("commentary_spoken", 0, None)
    assert stage_event(broken, now=NOW) == {**broken, "room": {"by": "robot"}}


# --- the strip, the desk, the callout ------------------------------------------


def _record(wins, losses):
    acc = {"window": 50, "resolved": 100, "wins": wins, "losses": losses}
    return room_facts({"model": {"accuracy": acc}}, now=NOW)["strip"]


def test_the_strip_says_the_robots_record_in_one_sentence():
    strip = _record(26, 24)
    assert (strip["title"], strip["value"]) == (
        "Robot's last 50 guesses:", "26 right, 24 wrong")
    assert _record(1, 0)["title"] == "Robot's last guess:"
    none = room_facts({}, now=NOW)["strip"]
    assert (none["title"], none["value"]) == ("Robot:", "no guesses judged yet")
    assert _record(0, 0) == none
    assert waiting_facts([BTC])["strip"]["value"] == "waiting for data"


def test_a_bare_zero_is_not_called_the_profit_of_all_trades():
    """The state starts the total at 0.0 before it has heard one (KI-127)."""
    for pct, told in ((0.0, None), (0.001, None), (-0.001, None),
                      (0.8, "+0.80%"), (-10.0, "-10.00%")):
        state = {"trader": {"open_trades": 1, "profit_pct": pct}}
        side = room_facts(state, now=NOW)["boards"]["desk"]["side"]
        assert (side and side["value"].replace("\u2212", "-")) == told, pct


def test_the_traders_profit_says_what_it_is_over():
    desk = room_facts({"trader": {"open_trades": 1, "profit_pct": 0.8}}, now=NOW)
    assert desk["boards"]["desk"]["side"]["title"] == "profit on all closed trades"


def _event(kind, severity, symbol=BTC, **payload):
    return {"id": 1, "event_type": kind, "symbol": symbol, "severity": severity,
            "occurred_at": NOW, "payload": payload}


def test_a_big_event_carries_the_sentence_of_the_log_as_its_headline():
    def room(event):
        return stage_event(event, now=NOW).get("room", {})
    assert room(_event("big_move", 13.9, **{"return": -0.05}))["headline"] == \
        "Bitcoin dropped 5.0%"
    assert room(_event("streak", 16, direction="up", bars=16))["headline"] == \
        "Bitcoin kept rising: 16 in a row"
    assert room(_event("model_losing_streak", 3.0, None, streak=9))["headline"] == \
        "Robot missed 9 guesses in a row"
    # Nothing that can be said plainly: then at least the coin's name.
    assert room(_event("big_move", 13.9)) == {"coin": "Bitcoin", "trader": "look"}
    assert room(_event("stream_dropped", 9, None)) == {}
    small = _event("big_move", 5.0, **{"return": -0.01})
    assert stage_event(small, now=NOW) == small


def test_a_verdict_brings_the_line_that_is_shown_until_it_is_told():
    told = verdict_facts(_event("signal_resolved", 20, direction="down", outcome="win",
                                realized_return=-0.002), now=NOW)
    assert told["line"]["value"] == "Robot's guess: down"
    assert told["line"]["detail"] == "checking now"
    assert "right" not in json.dumps(told["line"]).lower()


def test_the_block_hands_the_price_times_on():
    old = (CLOCK - timedelta(minutes=23)).isoformat()
    block = build_room_block(STATE, now=NOW, clock=CLOCK, price_times={BTC: old})
    assert block["facts"]["screens"][BTC]["old"]["detail"] == "last one 23 min ago"


def test_the_facts_say_how_long_they_keep_and_what_to_show_afterwards():
    """The page has no words of its own: what an outage reads like is decided here."""
    facts = build_room_block(STATE, now=NOW, clock=CLOCK, watched=[BTC, ETH])["facts"]
    later = facts["later"]
    assert 120 < facts["keeps"] <= 180            # one missed answer: 120 s
    assert later["calls"] == {} and set(later["call_lines"]) == {BTC, ETH}
    lines = {item["value"] for item in later["call_lines"].values()}
    assert lines == {"Robot: guess not known"}
    assert set(later["panels"]) <= set(facts["panels"])
    # Each stands in for a key that is really there.
    assert set(later) <= set(facts) and set(later["boards"]) <= set(facts["boards"])
