"""KI-012, KI-133: one honest record on screen. `get_model_accuracy` (the Pixi room's
now-band) counts the same rows as the 3D room's record screen and the signals strip: the
newest judged guesses of all coins together, not so many per coin."""

from core.contracts import signals


def _judged(outcomes):
    return [{"symbol": symbol, "outcome": outcome} for symbol, outcome in outcomes]


def test_the_record_counts_the_newest_judged_guesses_of_all_coins(monkeypatch):
    asked = []

    def judged(symbols, limit, interval):
        asked.append((symbols, limit, interval))
        return _judged([("BTCUSDT", "win"), ("BTCUSDT", "win"),
                        ("BTCUSDT", "loss"), ("ETHUSDT", "win")])

    monkeypatch.setattr(signals, "get_judged_calls", judged)
    acc = signals.get_model_accuracy(["btcusdt", "ETHUSDT", "SOLUSDT"])
    assert asked == [(["btcusdt", "ETHUSDT", "SOLUSDT"], 100, "1m")]
    assert (acc["window"], acc["resolved"]) == (100, 4)
    assert (acc["wins"], acc["losses"]) == (3, 1)
    assert acc["hit_rate"] == 0.75
    assert acc["per_symbol"] == {
        "BTCUSDT": {"resolved": 3, "wins": 2, "hit_rate": 2 / 3},
        "ETHUSDT": {"resolved": 1, "wins": 1, "hit_rate": 1.0},
        "SOLUSDT": {"resolved": 0, "wins": 0, "hit_rate": None},
    }


def test_the_room_and_the_record_screen_count_as_many(monkeypatch):
    from world.screens import MARKS

    monkeypatch.setattr(signals, "get_judged_calls", lambda *a: [])
    assert signals.get_model_accuracy(["BTCUSDT"])["window"] == MARKS


def test_model_accuracy_empty_when_nothing_resolved(monkeypatch):
    monkeypatch.setattr(signals, "get_judged_calls", lambda *a: [])
    acc = signals.get_model_accuracy(["BTCUSDT"])
    assert acc["resolved"] == 0 and acc["hit_rate"] is None
