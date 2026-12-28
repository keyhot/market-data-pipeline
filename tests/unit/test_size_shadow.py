"""The hidden run of E19's rule (Sprint 25 T6): what is asked, stored and judged."""

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from model import move_size as ms
from model import size_shadow

ROOT = Path(__file__).resolve().parents[2]
START = pd.Timestamp("2026-12-01", tz="UTC")


def make_bars(n=ms.HISTORY_BARS, seed=0):
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 4e-4, n)))
    index = pd.date_range(START, periods=n, freq="1min")
    return pd.DataFrame({"timestamp": [t.isoformat() for t in index],
                         "close": close, "volume": 1.0})


@pytest.fixture
def table(monkeypatch):
    """The store as the module sees it: bars to read, rows written, last call."""
    class Table:
        bars = make_bars()
        rows: list = []
        last = None
        asked: list = []

        @property
        def now(self):  # five seconds after the newest bar closed
            return pd.Timestamp(self.bars["timestamp"].iloc[-1]) + pd.Timedelta("65s")

    fake = Table()
    fake.rows, fake.asked = [], []

    def read(symbol, interval, limit):
        fake.asked.append((symbol, interval, limit))
        return fake.bars.tail(limit).to_dict("records")

    monkeypatch.setattr(size_shadow, "get_price_bars", read)
    monkeypatch.setattr(size_shadow, "last_published", lambda symbol: fake.last)
    monkeypatch.setattr(size_shadow, "write_size_guess", fake.rows.append)
    return fake


def gate(monkeypatch, cutoff):
    version, rules = size_shadow.load_rules()
    rules = {s: {**r, "cutoff": cutoff} for s, r in rules.items()}
    monkeypatch.setattr(size_shadow, "load_rules", lambda: (version, rules))


# --- the rule that runs is the rule that was tested -----------------------------

def test_the_shipped_rules_are_the_confirmed_ones():
    confirmed = json.loads((ROOT / "scripts/results/e19_confirm.json").read_text())
    version, rules = size_shadow.load_rules()
    assert confirmed["result"] == "PASS"
    assert rules == {c["symbol"]: c["rule"] for c in confirmed["coins"]}
    assert version


def test_the_live_path_does_not_need_sklearn():
    # The image installs main dependencies only, and sklearn is a dev one.
    code = ("import sys; sys.modules['sklearn'] = None\n"
            "from model.public import guess_size, judge_sizes\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# --- a guess --------------------------------------------------------------------

def test_the_row_is_the_rules_own_guess(table):
    version, rules = size_shadow.load_rules()
    want = ms.guess(table.bars, rules["BTCUSDT"])
    result = size_shadow.guess_size("btcusdt", now=table.now)
    (row,) = table.rows
    assert row["symbol"] == "BTCUSDT" and row["rule_version"] == version
    assert row["guess_timestamp"] == want["stamp"]
    assert row["chance_big"] == want["chance_big"] and row["usual"] == want["usual"]
    assert row["cutoff"] == rules["BTCUSDT"]["cutoff"]
    assert row["confident"] == want["confident"]
    assert row["horizon_minutes"] == 15
    assert row["usual"] * row["close"] == pytest.approx(want["line"], rel=1e-12)
    assert result["rows"] == 1


def test_it_reads_exactly_the_history_the_rule_needs(table):
    size_shadow.guess_size("BTCUSDT", now=table.now)
    assert table.asked == [("BTCUSDT", "1m", ms.HISTORY_BARS)]


@pytest.mark.parametrize("late, stored", [
    pytest.param("0s", 1, id="the_minute_that_just_closed"),
    pytest.param("54s", 1, id="picked_up_late_in_the_same_minute"),
    pytest.param("55s", 0, id="one_minute_behind"),
    pytest.param("1h", 0, id="an_hour_behind_after_sleep"),
])
def test_a_stale_bar_is_no_guess(table, late, stored):
    result = size_shadow.guess_size("BTCUSDT", now=table.now + pd.Timedelta(late))
    assert len(table.rows) == result["rows"] == stored
    assert (result.get("held") == "stale_bars") == (not stored)


def test_less_than_a_week_of_bars_is_no_guess(table):
    table.bars = make_bars(ms.HISTORY_BARS - 1)
    result = size_shadow.guess_size("BTCUSDT", now=table.now)
    assert table.rows == [] and result == {"rows": 0, "held": "no_history"}


def test_no_bars_at_all_is_no_guess(table):
    now, table.bars = table.now, table.bars.iloc[:0]
    assert size_shadow.guess_size("BTCUSDT", now=now)["held"] == "no_history"


def test_a_coin_without_a_rule_is_skipped(table):
    assert size_shadow.guess_size("DOGEUSDT", now=table.now)["held"] == "no_rule"
    assert table.rows == []


@pytest.mark.parametrize("cutoff, minutes_since_last, published", [
    pytest.param(0.0, None, True, id="confident_and_nothing_open"),
    pytest.param(0.0, 14, False, id="confident_but_the_last_one_is_open"),
    pytest.param(0.0, 15, True, id="confident_and_the_last_one_just_ended"),
    pytest.param(0.0, 0, False, id="the_same_minute_twice"),
    pytest.param(0.51, None, False, id="not_confident"),
])
def test_every_minute_is_stored_and_only_some_are_published(
    table, monkeypatch, cutoff, minutes_since_last, published
):
    gate(monkeypatch, cutoff)
    if minutes_since_last is not None:
        table.last = (pd.Timestamp(table.bars["timestamp"].iloc[-1])
                      - pd.Timedelta(minutes=minutes_since_last)).to_pydatetime()
    size_shadow.guess_size("BTCUSDT", now=table.now)
    (row,) = table.rows
    assert row["published"] is published
    assert row["confident"] is (cutoff == 0.0)


# --- the answer -----------------------------------------------------------------

def test_the_judge_agrees_with_the_report_on_every_minute(monkeypatch):
    bars = make_bars(ms.HISTORY_BARS + 2000, seed=4)
    rows = ms.table(bars)
    rows = rows.assign(later=rows["close"].shift(-15)).dropna(subset=["big"])
    due = [{"symbol": "BTCUSDT", "guess_timestamp": t, "rule_version": "v",
            "close": r.close, "usual": r.usual, "later": r.later}
           for t, r in rows.iterrows()]
    judged = []
    monkeypatch.setattr(size_shadow, "due_size_guesses", lambda: due)
    monkeypatch.setattr(size_shadow, "write_size_answers", judged.extend)
    assert size_shadow.judge_sizes() == {"rows": len(due)}
    assert [a["big"] for a in judged] == [bool(b) for b in rows["big"]]
    assert 0.2 < np.mean([a["big"] for a in judged]) < 0.8
    assert [a["guess_timestamp"] for a in judged] == list(rows.index)


def test_a_tie_is_quiet(monkeypatch):
    judged = []
    due = [{"symbol": "X", "guess_timestamp": START, "rule_version": "v",
            "close": 100.0, "usual": 0.25, "later": later} for later in (125.0, 126.0)]
    monkeypatch.setattr(size_shadow, "due_size_guesses", lambda: due)
    monkeypatch.setattr(size_shadow, "write_size_answers", judged.extend)
    size_shadow.judge_sizes()
    assert [(a["move"], a["big"]) for a in judged] == [(0.25, False), (0.26, True)]


# --- nobody else knows the table --------------------------------------------------

def test_only_the_models_own_repo_names_the_table():
    # The rule that keeps the hidden run hidden: no query outside model/repo.py can
    # reach a row. core/db/guard.py holds the write counter of the same name.
    names = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"],
                           cwd=ROOT, capture_output=True, text=True, check=True
                           ).stdout.split("\0")
    code = [n for n in names if n.endswith((".py", ".html", ".js", ".sh", ".yml"))
            and not n.startswith(("tests/", "api/static/three-0.188.0/"))]
    assert len(code) > 100
    naming = {n for n in code if (ROOT / n).is_file()
              and re.search(r"\bsize_guesses\b",
                            (ROOT / n).read_text(encoding="utf-8"))}
    assert naming == {"model/repo.py", "core/db/guard.py"}
    store = (ROOT / "model/repo.py").read_text(encoding="utf-8")
    assert "signals" not in store and "world_events" not in store
