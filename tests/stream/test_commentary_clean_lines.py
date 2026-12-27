"""No spoken line may carry a hole: the trader's events have no `symbol` by
design (world/trader_events.py), so the coin has to come from the payload's
pair, and with no coin at all the line must simply not name one."""

import random
import re

import pytest

from stream.director.commentary import _render, line_for
from stream.director.phrases import PHRASES
from world.trader_events import diff_trader_state

TRADE = {"trade_id": 7, "pair": "BTC/USDT", "open_rate": 64000.0}
OPEN = {"open_trades": [TRADE], "profit_closed_percent": 0.0}
CLOSED_STATE = {"open_trade_ids": [7], "open_pairs": {7: "BTC/USDT"},
                "profit_closed_percent": 0.0}


def _real(kind):
    """The events the sidecar mirror really writes, symbol None and all."""
    if kind == "opened":
        return diff_trader_state(CLOSED_STATE | {"open_trade_ids": []}, OPEN)[0]
    return diff_trader_state(
        CLOSED_STATE, {"open_trades": [], "profit_closed_percent": 1.5})[0]


BAD = re.compile(r"None|nan|[{}]|\s{2}")


@pytest.mark.parametrize("kind", ["opened", "closed"])
@pytest.mark.parametrize("character", sorted(PHRASES))
def test_trader_lines_never_say_none(kind, character):
    ev = _real(kind)
    assert ev["symbol"] is None
    for seed in range(20):
        line = line_for(character, ev, 1, random.Random(seed), [])
        assert line is None or not BAD.search(line), line


def test_opened_names_the_coin_the_way_other_lines_do():
    ev = _real("opened")
    seen = {line_for("anxious", ev, 1, random.Random(s), []) for s in range(5)}
    assert any("Bitcoin" in (x or "") for x in seen), seen


def test_futures_style_pair_is_the_same_coin():
    ev = _real("opened")
    ev["payload"]["pair"] = "ETH/USDT:USDT"
    line = line_for("anxious", ev, 1, random.Random(0), [])
    assert "Ethereum" in line and "None" not in line


@pytest.mark.parametrize("pair", [None, "", "  "])
def test_no_coin_known_picks_a_line_without_a_coin(pair):
    ev = _real("opened")
    ev["payload"]["pair"] = pair
    for character in PHRASES:
        for seed in range(10):
            line = line_for(character, ev, 1, random.Random(seed), [])
            assert line is None or not BAD.search(line), line
            assert line is None or "market" not in line


PAYLOADS = {"sigmas": 4.2, "bars": 5, "direction": "up", "outcome": "win",
            "pair": "BTC/USDT", "streak": 3}


@pytest.mark.parametrize("symbol", ["BTCUSDT", None, ""])
def test_every_phrase_of_every_character_renders_clean(symbol):
    for character, banks in PHRASES.items():
        for event_type, tiers in banks.items():
            for tier, templates in tiers.items():
                for template in templates:
                    ev = {"event_type": event_type, "symbol": symbol,
                          "payload": dict(PAYLOADS)}
                    line = _render(template, ev)
                    assert not BAD.search(line), (character, event_type, line)


PLAIN_EVENTS = [
    ("big_move", {"sigmas": 14.2}), ("volatility_spike", {"ratio": 3.0}),
    ("gap_open", {"gap": 0.01}), ("volume_anomaly", {"volume_zscore": 6.0}),
    ("streak", {"bars": 9, "direction": "up"}),
    ("signal_resolved", {"outcome": "win"}), ("signal_resolved", {"outcome": "loss"}),
    ("model_losing_streak", {"streak": 4}),
    ("trader_opened", {"pair": "BTC/USDT"}), ("trader_closed", {"pair": "BTC/USDT"}),
    ("trader_milestone", {}), ("stream_started", {}), ("stream_stopped", {}),
    ("stream_dropped", {}), ("stream_reconnected", {}), ("broadcast_live", {}),
    ("broadcast_ended", {}),
]
JARGON = re.compile(
    r"sigma|σ|regime|distribution|deviation|\btail\b|volatility|momentum|resolved"
    r"|position|ingest|USDT|\bwin\b|\bloss\b", re.IGNORECASE)


def _spoken_lines():
    """Every line the director can say, through the real render path: each
    character, tier and symbol (or none), over each event's payload."""
    for character, banks in PHRASES.items():
        for event_type, payload in PLAIN_EVENTS:
            for tier in range(4):
                for symbol in ("BTCUSDT", "ETHUSDT", None):
                    event = {"event_type": event_type, "symbol": symbol,
                             "payload": dict(payload)}
                    for seed in range(6):
                        line = line_for(character, event, tier, random.Random(seed), [])
                        if line:
                            yield character, event_type, symbol, line


def test_no_spoken_line_has_jargon_or_raw_symbols():
    lines = list(_spoken_lines())
    assert len(lines) > 100
    for character, event_type, symbol, line in lines:
        assert not JARGON.search(line), (character, event_type, line)
        assert not BAD.search(line), line


def test_the_coin_is_said_by_its_name_and_unknown_ones_as_they_are():
    ev = {"event_type": "volume_anomaly", "symbol": "BTCUSDT", "payload": {}}
    assert "Bitcoin" in line_for("statistician", ev, 2, random.Random(0), [])
    ev["symbol"] = "DOGEUSDT"
    assert "DOGEUSDT" in line_for("statistician", ev, 2, random.Random(0), [])


def test_a_verdict_is_right_or_wrong_and_a_move_is_in_usual_steps():
    ev = {"event_type": "signal_resolved", "symbol": "BTCUSDT",
          "payload": {"outcome": "loss"}}
    assert line_for("statistician", ev, 2, random.Random(0), []) == (
        "That guess was wrong. One more for the record.")
    big = {"event_type": "big_move", "symbol": "BTCUSDT", "payload": {"sigmas": 14.2}}
    assert line_for("statistician", big, 2, random.Random(0), []) == (
        "Bitcoin moved 14.2 times its usual step. That is notable.")


def test_no_line_blames_the_market_data_for_the_video_connection():
    """`stream_*` events are about OBS and YouTube. "The data feed dropped" would tell
    viewers that prices were missing."""
    lines = [line for bank in PHRASES.values() for kind, tiers in bank.items()
             if kind.startswith("stream_") for said in tiers.values() for line in said]
    assert lines
    assert not [line for line in lines
                if re.search(r"\b(data|feed|prices?)\b", line, re.IGNORECASE)]
