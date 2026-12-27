# ruff: noqa: E501  (tables of cases)
"""S24 R3: what Python tells the 3D room's two characters."""

from datetime import UTC, datetime

import pytest

from world.captions import speaker_of, spoken_text
from world.reactions import cast_facts, trader_moment
from world.room import stage_event

NOW = datetime(2026, 12, 26, tzinfo=UTC)


@pytest.mark.parametrize("payload, moment", [
    ({"swing_pct": 0.4, "profit_pct": -3.0}, "pleased"), ({"swing_pct": -0.4, "profit_pct": 9.0}, "tense"),
    ({"swing_pct": 0}, "look"), ({"profit_pct": 9.0}, "look"), ({"swing_pct": None}, "look"), ({"swing_pct": "1"}, "look"),
    ({"swing_pct": float("nan")}, "look"), (None, "look"), ([], "look")])
def test_only_the_trade_s_own_result_makes_him_glad_or_tense(payload, moment):
    assert trader_moment("trader_closed", 3, payload) == moment


def test_nothing_but_a_closed_trade_ever_pleases_him():
    from world.salience import KNOWN_EVENT_TYPES
    for kind in KNOWN_EVENT_TYPES | {"nobody_knows_this"}:
        for tier in range(4):
            for payload in ({}, None, {"return": 0.05}, {"return": -0.05}, {"profit_pct": 5.0}, {"outcome": "win"}, {"direction": "up"}):
                assert trader_moment(kind, tier, payload) != "pleased", (kind, tier, payload)


def test_a_big_fall_makes_him_tense_and_a_small_one_does_not():
    assert trader_moment("big_move", 2, {"return": -0.02}) == "tense"
    assert trader_moment("big_move", 3, {"return": 0.02}) == "look"
    assert trader_moment("big_move", 3, {}) == "look"
    assert trader_moment("big_move", 1, {"return": -0.02}) is None
    assert trader_moment("trader_milestone", 3, {"profit_pct": 5.0}) == "look"


@pytest.mark.parametrize("symbols, model, want", [
    ({}, {}, ("quiet", "calm")), (None, None, ("quiet", "calm")),
    ({"A": {"mood": "calm"}, "B": {"mood": "bearish"}}, {"streak_outcome": "win", "current_streak": 9}, ("normal", "calm")),
    ({"A": {"mood": "panicked"}, "B": {"mood": "bullish"}}, {}, ("nervous", "anxious")),
    ({"A": None}, {"streak_outcome": "loss", "current_streak": 2}, ("quiet", "calm")),
    ({"A": {"mood": "panicked"}}, {"streak_outcome": "loss", "current_streak": 3}, ("nervous", "dejected"))])
def test_how_the_two_are_between_events(symbols, model, want):
    assert cast_facts({"symbols": symbols, "model": model}) == {"market": want[0], "robot": want[1]}


def test_a_line_is_put_in_letters_the_room_has_and_given_a_voice():
    assert spoken_text("6σ on BTCUSDT — now…", {"BTCUSDT": "Bitcoin"}) == "6 sigma on Bitcoin - now..."
    assert spoken_text("Plain words.") is None
    assert [speaker_of(p) for p in ({"character": "statistician"}, {"character": "optimist", "text": "Up!"}, {"character": "anxious", "text": "The trader opened."}, None)] \
        == ["robot", "trader", "robot", "robot"]
    event = {"event_type": "commentary_spoken", "severity": 1.0, "payload": {"character": "optimist", "text": "Up!"}}
    assert stage_event(event, now=NOW)["room"] == {"by": "trader"}
