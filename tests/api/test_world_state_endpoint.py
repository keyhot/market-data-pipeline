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
    monkeypatch.setattr(world, "get_judged_calls", lambda symbols: [])
    monkeypatch.setattr(world, "trader_book", lambda: {"seen": False})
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


# --- Sprint 24 T28: the `room` block ----------------------------------------

_OPEN_ROW = {"symbol": "BTCUSDT", "interval": "1m", "horizon_bars": 15,
             "direction": "up", "probability": 0.52,
             "signal_timestamp": __import__("datetime").datetime.now(
                 __import__("datetime").timezone.utc)}


def _state_with(lookups, monkeypatch, open_calls):
    import api.routers.world as world

    calls = []

    def fake_open(symbols):
        calls.append(list(symbols))
        if isinstance(open_calls, Exception):
            raise open_calls
        return open_calls

    monkeypatch.setattr(world, "get_open_calls", fake_open)
    # a database is configured (never dialled: get_open_calls is faked)
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub/never-dialled")
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        body = client.get("/world/state?room=1").json()
    return body, calls


def test_only_the_3d_page_pays_for_the_room_block(lookups, monkeypatch):
    """The Pixi room behaves as before the 3D one: no extra read, no outside call and
    the same keys. It asks for `/world/state`; the 3D page adds `?room=1`."""
    import api.routers.world as world

    asked = []

    def spy(name):
        return lambda *a, **k: asked.append(name)

    names = ("get_open_calls", "get_day_stats", "get_hour_wipeout", "get_fear_greed",
             "get_judged_calls", "trader_book", "build_room_block")
    for name in names:
        monkeypatch.setattr(world, name, spy(name))
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub/never-dialled")
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        for query in ("", "?limit=5", "?room=0"):
            body = client.get("/world/state" + query).json()
            assert asked == [] and "room" not in body["data"], query
        assert set(body["data"]) == {
            "symbols", "model", "trader", "stream", "recent", "history", "prices",
            "generated_at", "event_count"}
        client.get("/world/state?room=1")
    assert sorted(asked) == sorted(names)


def test_room_block_is_one_new_key_and_the_old_keys_are_untouched(
        lookups, monkeypatch):
    body, calls = _state_with(lookups, monkeypatch, [_OPEN_ROW])
    data = body["data"]
    assert set(data["room"]) == {"version", "facts", "weather", "time", "cast"}
    assert data["room"]["facts"]["calls"]["BTCUSDT"]["direction"] == "up"
    assert len(calls) == 1                      # one extra read, once per request
    old = {k: v for k, v in data.items() if k != "room"}
    assert {"symbols", "model", "recent", "history", "prices", "generated_at",
            "trader", "stream", "event_count"} <= set(old)
    assert data["room"]["weather"]["kind"] in ("clear", "haze", "rain", "snow", "storm")


def test_the_open_call_read_failing_keeps_the_rest_of_the_block(lookups, monkeypatch):
    body, _ = _state_with(lookups, monkeypatch, RuntimeError("pool gone"))
    assert body["status"] == 200
    room = body["data"]["room"]
    assert room["facts"]["calls"] == {} and room["weather"] and room["time"]


def test_a_failure_in_the_block_is_logged_and_drops_only_the_block(
        lookups, monkeypatch):
    import api.routers.world as world

    def boom(*a, **k):
        raise ValueError("x")

    monkeypatch.setattr(world, "build_room_block", boom)
    body, _ = _state_with(lookups, monkeypatch, [])
    assert body["status"] == 200
    assert "room" not in body["data"] and "symbols" in body["data"]


def test_every_coin_the_page_draws_is_named_and_no_other(lookups, monkeypatch):
    """The page's own list of coins, not the ones with events or predictions."""
    import api.routers.world as world

    specs = [SimpleNamespace(symbol=s, predict=p, market=m) for s, p, m in (
        ("ETHUSDT", False, "crypto"), ("BTCUSDT", True, "crypto"),
        ("AAPL", False, "equity"))]
    monkeypatch.setattr(world, "load_watchlist",
                        lambda: SimpleNamespace(tickers=specs))
    body, _ = _state_with(lookups, monkeypatch, [])
    facts = body["data"]["room"]["facts"]
    assert set(facts["tubes"]) == set(facts["call_lines"]) == {"ETHUSDT", "BTCUSDT"}
    page = client.get("/world?renderer=three").text
    assert '"symbols": ["ETHUSDT", "BTCUSDT"]' in page


def test_an_old_bar_reaches_the_room_as_an_old_price(lookups, monkeypatch):
    """The newest bar's own time, against the server's clock (S24 T23, M3)."""
    from datetime import datetime, timedelta, timezone

    import api.routers.world as world

    ages = {"BTCUSDT": 23 * 60 + 5, "ETHUSDT": 70}

    def bars(symbol, interval="1m", limit=1):
        when = datetime.now(timezone.utc) - timedelta(seconds=ages.get(symbol, 0))
        return [{"timestamp": when.isoformat(), "close": 97412.0}]

    monkeypatch.setattr(world, "get_price_bars", bars)
    body, _ = _state_with(lookups, monkeypatch, [])
    screens = body["data"]["room"]["facts"]["screens"]
    assert screens["BTCUSDT"]["old"]["detail"] == "last one 23 min ago"
    assert screens["ETHUSDT"]["old"] is None
    assert body["data"]["prices"]["BTCUSDT"] == 97412.0     # what Pixi reads: as ever


def test_no_prediction_symbols_means_no_extra_query(lookups, monkeypatch):
    import api.routers.world as world

    monkeypatch.setattr(world, "load_watchlist",
                        lambda: SimpleNamespace(tickers=[]))
    body, calls = _state_with(lookups, monkeypatch, [])
    assert calls == [] and body["data"]["room"]["facts"]["calls"] == {}


def test_no_open_call_read_when_postgres_is_off(lookups, monkeypatch):
    """Writes off and no DATABASE_URL is "no database at all": the open-call
    read is not attempted (not tried and swallowed), and the block still serves."""
    import api.routers.world as world

    def must_not_run(symbols):
        raise AssertionError("get_open_calls was called with Postgres off")

    monkeypatch.setattr(world, "get_open_calls", must_not_run)
    monkeypatch.setenv("POSTGRES_WRITE_ENABLED", "0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        body = client.get("/world/state?room=1").json()
    assert body["status"] == 200
    assert body["data"]["room"]["facts"]["calls"] == {}
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub/never-dialled")
    monkeypatch.setattr(world, "get_open_calls", lambda symbols: [])
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        assert client.get("/world/state?room=1").json()["status"] == 200


# --- Sprint 24 T35: market facts ----------------------------------------------

def _market_stubs(world, monkeypatch, *, stats=None, wipe=None, fear=None):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    if stats is None:
        from datetime import timedelta
        stats = {"bars": {"BTCUSDT": {
            "high": 102.0, "low": 100.0, "first_open": 100.0, "last_close": 101.0,
            "count": 1440, "first_ts": now - timedelta(hours=23, minutes=59),
            "last_ts": now - timedelta(minutes=1)}},
            "daily": {"BTCUSDT": [{"open": 100.0, "high": 102.0, "low": 100.0}] * 31}}
    monkeypatch.setattr(world, "get_day_stats", lambda symbols, n: stats)
    monkeypatch.setattr(world, "get_hour_wipeout", lambda n: wipe or {
        "minutes": 60, "venues": {"binance": {"covered": 60, "up_lost": 5.0,
                                              "down_lost": 1.0, "missing": 0}}})
    monkeypatch.setattr(world, "get_fear_greed", lambda: fear)


def test_the_market_facts_ride_in_the_room_block(lookups, monkeypatch):
    import api.routers.world as world

    _market_stubs(world, monkeypatch)
    body, _ = _state_with(lookups, monkeypatch, [])
    facts = body["data"]["room"]["facts"]
    assert facts["range_24h"]["BTCUSDT"]["ends"][0] == ["100", "102"]
    assert facts["change_24h"]["BTCUSDT"]["value"] == "+1.0%"
    assert facts["wiped_out"]["number"] == 6.0
    assert facts["market_fear"] is None and facts["panels"]["fear"]["quiet"]
    assert facts["score"] is not None                      # the old facts stay


@pytest.mark.parametrize("read, screen", [
    ("get_judged_calls", "record"), ("trader_book", "trades"),
    ("get_hour_wipeout", "bets"), ("get_day_stats", "day")])
def test_a_failing_read_costs_its_own_screen_and_is_not_a_zero(
        lookups, monkeypatch, read, screen):
    import api.routers.world as world

    def boom(*a):
        raise RuntimeError("db down")

    _market_stubs(world, monkeypatch)
    whole = _state_with(lookups, monkeypatch, [])[0]["data"]["room"]["facts"]["panels"]
    monkeypatch.setattr(world, read, boom)
    got = _state_with(lookups, monkeypatch, [])[0]["data"]["room"]["facts"]["panels"]
    assert got[screen]["quiet"] == ["not known now"]
    also = {"swing"} if screen == "day" else set()
    assert {n for n in got if got[n] != whole[n]} == {screen} | also


def test_a_failing_read_drops_its_own_fact_only(lookups, monkeypatch):
    import api.routers.world as world

    _market_stubs(world, monkeypatch)

    def boom(*a):
        raise RuntimeError("db down")

    monkeypatch.setattr(world, "get_hour_wipeout", boom)
    body, _ = _state_with(lookups, monkeypatch, [_OPEN_ROW])
    facts = body["data"]["room"]["facts"]
    assert facts["wiped_out"] is None
    assert "BTCUSDT" in facts["range_24h"] and facts["calls"]["BTCUSDT"]


def test_no_market_read_when_postgres_is_off(lookups, monkeypatch):
    import api.routers.world as world

    def must_not_run(*a):
        raise AssertionError("a database read ran with Postgres off")

    monkeypatch.setattr(world, "get_day_stats", must_not_run)
    monkeypatch.setattr(world, "get_hour_wipeout", must_not_run)
    monkeypatch.setattr(world, "get_open_calls", must_not_run)
    monkeypatch.setattr(world, "get_judged_calls", must_not_run)
    monkeypatch.setattr(world, "trader_book", must_not_run)
    monkeypatch.setenv("POSTGRES_WRITE_ENABLED", "0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with patch("api.routers.world.get_world_events", return_value=[_event(1)]):
        body = client.get("/world/state?room=1").json()
    facts = body["data"]["room"]["facts"]
    assert facts["range_24h"] == {} and facts["wiped_out"] is None


def test_a_hanging_fear_site_does_not_slow_or_break_the_endpoint(lookups, monkeypatch):
    import threading
    import time

    import api.routers.world as world
    from ingestion.fear_greed import FearGreedCache

    gate = threading.Event()
    cache = FearGreedCache(lambda: (gate.wait(10), "{}")[1])
    _market_stubs(world, monkeypatch)
    monkeypatch.setattr(world, "get_fear_greed", cache.get)
    try:
        for _ in range(3):
            start = time.perf_counter()
            body, _calls = _state_with(lookups, monkeypatch, [])
            assert time.perf_counter() - start < 1.0
            assert body["status"] == 200
            assert body["data"]["room"]["facts"]["market_fear"] is None
    finally:
        gate.set()


def test_a_broken_fear_cache_costs_that_fact_only(lookups, monkeypatch):
    import api.routers.world as world

    _market_stubs(world, monkeypatch)

    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(world, "get_fear_greed", boom)
    body, _ = _state_with(lookups, monkeypatch, [])
    facts = body["data"]["room"]["facts"]
    assert facts["market_fear"] is None and facts["wiped_out"]
