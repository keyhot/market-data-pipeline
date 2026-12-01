"""Endpoint tests patch api.routers.world.get_world_events — the projection itself is
covered by unit tests, so these assert wiring and the established error shape.

The route also enriches its state from two Postgres lookups (the model accuracy and
the latest prices). Offline those lookups hit the suite's database refusal and the
route swallows it, which would let any test that does not stub them pass whatever the
enrichment does to the state. The `lookups` fixture stubs both at the seam the route
imports them by, so the enrichment really runs."""

import copy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def _event(event_id, event_type="big_move", severity=6.0, payload=None):
    return {
        "id": event_id,
        "occurred_at": f"2026-07-20T12:{event_id:02d}:00+00:00",
        "event_type": event_type,
        "symbol": "BTCUSDT",
        "severity": severity,
        "payload": payload if payload is not None else {"return": 0.03},
    }


# What get_model_accuracy returns (core/contracts/signals.py). The numbers differ from
# every event fold below, so a result that lands in the wrong field, or replaces one,
# cannot pass for the fold.
_ACCURACY = {
    "window": 20,
    "resolved": 20,
    "wins": 14,
    "losses": 6,
    "hit_rate": 0.7,
    "per_symbol": {"BTCUSDT": {"resolved": 20, "wins": 14, "hit_rate": 0.7}},
}


@pytest.fixture
def lookups(monkeypatch):
    """Stub the route's two Postgres lookups instead of leaning on the suite's DB
    refusal (which the route swallows). Returns the list of symbol lists the
    accuracy lookup was called with."""
    import api.routers.world as world

    accuracy_calls = []

    def fake_accuracy(symbols):
        accuracy_calls.append(list(symbols))
        return copy.deepcopy(_ACCURACY)  # fresh each call, like a real lookup

    monkeypatch.setattr(world, "get_model_accuracy", fake_accuracy)
    monkeypatch.setattr(
        world, "get_price_bars", lambda symbol, interval="1m", limit=1: []
    )
    return accuracy_calls


def test_world_state_returns_projection(lookups):
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        response = client.get("/world/state")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["event_count"] == 1
    assert "BTCUSDT" in data["symbols"]
    assert data["recent"][0]["reaction"]["animation"] == "jolt"
    assert len(lookups) == 1  # the enrichment ran, and left the projection alone


def test_world_state_includes_model_record(lookups, monkeypatch):
    import api.routers.world as world

    events = [
        _event(1, "signal_resolved", 0.8, {"outcome": "win"}),
        _event(2, "signal_resolved", 1.4, {"outcome": "loss"}),
    ]
    with patch("api.routers.world.get_world_events", return_value=events):
        data = client.get("/world/state").json()["data"]

    # The record folded from the events ...
    assert data["model"]["wins"] == 1
    assert data["model"]["losses"] == 1
    # ... carries the KI-012 accuracy next to it, looked up for the predicted symbols.
    assert data["model"]["accuracy"] == _ACCURACY
    assert len(lookups) == 1 and "BTCUSDT" in lookups[0]

    # Accuracy is enrichment: when its lookup fails the room still gets the folded
    # record, only without the accuracy block.
    def pg_down(symbols):
        raise RuntimeError("pg down")

    monkeypatch.setattr(world, "get_model_accuracy", pg_down)
    with patch("api.routers.world.get_world_events", return_value=events):
        degraded = client.get("/world/state")
    assert degraded.status_code == 200
    model = degraded.json()["data"]["model"]
    assert (model["wins"], model["losses"]) == (1, 1)
    assert "accuracy" not in model


def test_world_state_404_when_empty():
    with patch("api.routers.world.get_world_events", return_value=[]):
        response = client.get("/world/state")

    assert response.status_code == 404


def test_world_state_503_when_postgres_down():
    with patch(
        "api.routers.world.get_world_events", side_effect=RuntimeError("no pool")
    ):
        response = client.get("/world/state")

    assert response.status_code == 503


def test_world_state_rejects_out_of_range_limit():
    assert client.get("/world/state?limit=0").status_code == 422
    assert client.get("/world/state?limit=99999").status_code == 422


def test_world_state_is_stable_across_identical_calls(lookups):
    with patch(
        "api.routers.world.get_world_events", return_value=[_event(1), _event(2)]
    ):
        first = client.get("/world/state").json()["data"]
        second = client.get("/world/state").json()["data"]

    first.pop("generated_at")
    second.pop("generated_at")
    assert len(lookups) == 2  # both calls went through the enrichment
    assert first == second


def test_world_state_carries_latest_prices_for_the_now_band(lookups, monkeypatch):
    """B9: the always-on band shows a price, and the room already fetches
    /world/state — carrying prices here keeps it to ONE request rather than a
    second per symbol. Each of those would be another long-lived connection in
    a browser process that already hit its per-origin limit once (KI-013)."""
    import api.routers.world as world

    monkeypatch.setattr(
        world, "get_price_bars",
        lambda symbol, interval="1m", limit=1: [{"close": 118432.5}],
    )
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        body = client.get("/world/state").json()
    assert body["data"]["prices"]["BTCUSDT"] == 118432.5


def _stub_predict_symbols(monkeypatch, *symbols):
    """Pin the symbols the route looks prices up for. The route reads them from
    the real watchlist; naming them here keeps the cases below independent of
    config/watchlist.yaml (it carries two predicted symbols today)."""
    import api.routers.world as world

    tickers = [SimpleNamespace(symbol=s, predict=True) for s in symbols]
    tickers.append(SimpleNamespace(symbol="AAPL", predict=False))
    monkeypatch.setattr(
        world, "load_watchlist", lambda: SimpleNamespace(tickers=tickers)
    )


def _price_lookup_down(symbol, interval="1m", limit=1):
    raise RuntimeError("pg down")


@pytest.mark.parametrize(
    ("get_price_bars", "expected_prices"),
    [
        pytest.param(
            lambda symbol, interval="1m", limit=1: [], {}, id="no_price_for_any_symbol"
        ),
        pytest.param(
            lambda symbol, interval="1m", limit=1: (
                [{"close": 118432.5}] if symbol == "BTCUSDT" else []
            ),
            {"BTCUSDT": 118432.5},
            id="a_price_for_only_one_symbol",
        ),
        pytest.param(
            lambda symbol, interval="1m", limit=1: [{"close": 118432.5}],
            {"BTCUSDT": 118432.5, "ETHUSDT": 118432.5},
            id="a_price_for_every_symbol",
        ),
        pytest.param(_price_lookup_down, {}, id="the_price_lookup_fails"),
    ],
)
def test_world_state_envelope_status_is_200_whatever_the_prices_are(
    lookups, monkeypatch, get_price_bars, expected_prices
):
    """The envelope's `status` mirrors the HTTP code and the projection is there,
    so it is 200 however many prices got attached. Prices are enrichment: none,
    some or all of them, or a failed lookup, is a missing line in the band, never a
    503 in the body behind a 200 on the wire (the HTTP code alone would not show it,
    and a client that reads `status` from the body would take it for an outage)."""
    import api.routers.world as world

    _stub_predict_symbols(monkeypatch, "BTCUSDT", "ETHUSDT")
    monkeypatch.setattr(world, "get_price_bars", get_price_bars)
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        response = client.get("/world/state")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == 200
    assert body["message"] is None
    assert body["data"]["prices"] == expected_prices
    assert body["data"]["event_count"] == 1  # the projection rode along intact


def test_world_state_keeps_later_prices_when_an_earlier_symbol_has_no_bars(
    lookups, monkeypatch
):
    """An empty bar lookup for an earlier predicted symbol must be skipped rather
    than indexing into an empty list and aborting the loop before later symbols
    get their prices (the empty lookup is for the FIRST symbol; a later one has
    bars)."""
    import api.routers.world as world

    _stub_predict_symbols(monkeypatch, "BTCUSDT", "ETHUSDT")
    monkeypatch.setattr(
        world,
        "get_price_bars",
        lambda symbol, interval="1m", limit=1: (
            [{"close": 3450.25}] if symbol == "ETHUSDT" else []
        ),
    )
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        response = client.get("/world/state")

    assert response.status_code == 200
    prices = response.json()["data"]["prices"]
    assert "BTCUSDT" not in prices
    assert prices["ETHUSDT"] == 3450.25
