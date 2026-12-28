"""The replay check of the hidden run (Sprint 25 T7, E19 amendment 1)."""

import json

import numpy as np
import pandas as pd
import pytest

from model import move_size as ms
from model import size_shadow
from scripts import size_shadow_check as check

START = pd.Timestamp("2026-12-01", tz="UTC")
RULE = {**size_shadow.load_rules()[1]["BTCUSDT"], "cutoff": 0.05}


@pytest.fixture(scope="module")
def run():
    """Stored bars, and the rows an honest run would have left after the first week."""
    n = ms.HISTORY_BARS + 600
    rng = np.random.default_rng(1)
    index = pd.date_range(START, periods=n, freq="1min")
    bars = pd.DataFrame(
        {"close": 50_000 * np.exp(np.cumsum(rng.normal(0, 4e-4, n))), "volume": 1.0,
         "written": index + pd.Timedelta("61s")}, index=index)
    table = ms.table(bars).dropna(subset=["usual", *ms.INPUTS])
    table = table.drop(table.index[100:140])  # asleep
    chance = ms.chance_big(table, RULE)
    rows = pd.DataFrame({"chance_big": chance, "usual": table["usual"],
                         "cutoff": RULE["cutoff"], "big": table["big"],
                         "created": table.index + pd.Timedelta("65s")})
    rows["published"] = False
    rows.iloc[ms.published(rows.index, chance, RULE["cutoff"]),
              rows.columns.get_loc("published")] = True
    assert rows["published"].sum() > 10
    return rows, bars


def test_an_honest_run_equals_its_replay(run):
    result = check.parity(*run, RULE)
    assert result["rows"] == 561 and result["same"]
    assert result["different"] == [] and result["unanswered"] == 0
    assert result["largest_chance_gap"] < 1e-9


@pytest.mark.parametrize("column, change", [
    ("chance_big", lambda v: v + 1e-4),
    ("usual", lambda v: v * 1.01),
    ("published", lambda v: not v),
    ("big", lambda v: 1.0 - v),
])
def test_one_row_that_differs_is_found_and_named(run, column, change):
    rows, bars = run[0].copy(), run[1]
    stamp = rows.index[50]
    rows.loc[stamp, column] = change(rows.loc[stamp, column])
    result = check.parity(rows, bars, RULE)
    assert not result["same"]
    assert [d["stamp"] for d in result["different"]] == [str(stamp)]


def test_a_difference_says_how_many_of_its_bars_were_written_later(run):
    rows, bars = run[0].copy(), run[1].copy()
    stamp = rows.index[50]
    rows.loc[stamp, "usual"] *= 1.01
    bars.loc[bars.index[[40, 2000]], "written"] = stamp + pd.Timedelta("1h")
    result = check.parity(rows, bars, RULE)
    (found,) = result["different"]
    assert found["bars_written_later"] == 1  # bar 40 is older than the rule's week
    assert result["same"]  # explained by that bar: listed, and no failure


def test_an_answer_that_is_missing_though_the_bar_is_there_is_counted(run):
    rows, bars = run[0].copy(), run[1]
    rows.loc[rows.index[10], "big"] = np.nan
    result = check.parity(rows, bars, RULE)
    assert result["unanswered"] == 1 and not result["same"]


def test_an_answer_that_is_only_just_due_is_not_missing(run):
    # The judge runs once a minute; a read in between must not fail for it.
    rows, bars = run[0].copy(), run[1]
    newest = rows.index[rows["big"].notna()][-1]
    assert newest + pd.Timedelta("15min") == bars.index[-1]
    rows.loc[newest, "big"] = np.nan
    assert check.parity(rows, bars, RULE)["same"]


def test_one_changed_chance_does_not_blame_the_guesses_after_it(run):
    # The run held a minute that its replay would publish, and went on from there.
    rows, bars = run[0].copy(), run[1]
    sure = (rows["chance_big"] - 0.5).abs() >= RULE["cutoff"]
    first = rows.index[rows["published"] & sure.shift(-1, fill_value=False)][0]
    rows.loc[first, "chance_big"] = 0.5
    honest = rows["published"].copy()
    rows["published"] = False
    rows.iloc[ms.published(rows.index, rows["chance_big"].to_numpy(), RULE["cutoff"]),
              rows.columns.get_loc("published")] = True
    assert (rows["published"] != honest).sum() > 1  # a later one really moved
    different = check.parity(rows, bars, RULE)["different"]
    assert [d["stamp"] for d in different] == [str(first)]


def test_parity_says_nothing_about_right_or_wrong(run):
    # It may be run in the first hour, before the window is read.
    assert not {"right", "accuracy", "wins"} & set(check.parity(*run, RULE))


def minutes(*days_and_shares):
    return pd.DatetimeIndex([
        pd.Timestamp(day, tz="UTC") + pd.Timedelta(minutes=m)
        for day, share in days_and_shares for m in range(int(1440 * share))])


def test_the_window_is_the_first_ten_whole_days_that_both_coins_cover():
    days = [f"2026-12-{d:02d}" for d in range(1, 16)]
    btc = minutes(*[(d, 0.79 if d.endswith("05") else 1.0) for d in days])
    eth = minutes(*[(d, 0.5 if d.endswith("07") else 0.8) for d in days])
    now = pd.Timestamp("2026-12-14 12:00", tz="UTC")
    want = [d for d in days[1:13] if d[-2:] not in ("05", "07")]
    assert len(want) == 10
    got = check.window([btc, eth], now)  # day 1 is the day it started
    assert [f"{d:%Y-%m-%d}" for d in got] == want
    # the tenth day counts only when its last guess can have been judged
    early = pd.Timestamp("2026-12-14 00:10", tz="UTC")
    assert len(check.window([btc, eth], early)) == 9


def test_the_verdict_counts_published_guesses_inside_the_window_only(run):
    rows = run[0].copy()
    day = rows.index[0].floor("D")
    result = check.verdict(rows, [day])
    said = rows[rows["published"] & rows["big"].notna()
                & (rows.index.floor("D") == day)]
    right = ((said["chance_big"] >= 0.5) == (said["big"] == 1)).mean()
    assert result["published"] == len(said) and result["right"][0] == right
    assert result["passed"] == (right >= 0.65)
    assert result["minutes_without_a_row"] == 1440 - int(
        (rows.index.floor("D") == day).sum())


def test_the_read_happens_once(tmp_path):
    done = tmp_path / "e19_shadow.json"
    done.write_text("{}")
    with pytest.raises(SystemExit, match="already read"):
        check.read(done)


def test_the_whole_read_from_stored_rows_to_a_result(tmp_path, monkeypatch):
    # The real read happens once, so its first full run is here.
    n = ms.HISTORY_BARS + 12 * 1440
    rng = np.random.default_rng(5)
    index = pd.date_range(START, periods=n, freq="1min")
    bars = pd.DataFrame(
        {"close": 50_000 * np.exp(np.cumsum(rng.normal(0, 4e-4, n))), "volume": 1.0,
         "written": index + pd.Timedelta("61s")}, index=index)
    table = ms.table(bars).dropna(subset=["usual", *ms.INPUTS])
    chance = ms.chance_big(table, RULE)
    rows = pd.DataFrame({"chance_big": chance, "usual": table["usual"],
                         "big": table["big"], "published": False,
                         "created": table.index + pd.Timedelta("65s")})
    rows.iloc[ms.published(rows.index, chance, RULE["cutoff"]),
              rows.columns.get_loc("published")] = True
    coins = {"BTCUSDT": (rows, bars, RULE), "ETHUSDT": (rows, bars, RULE)}
    monkeypatch.setattr(check, "load_all", lambda: coins)
    out = tmp_path / "e19_shadow.json"
    result = check.read(out)
    assert json.loads(out.read_text()) == result
    assert result["days"] == [f"2026-12-{d:02d}" for d in range(9, 19)]
    for part in result["coins"].values():
        assert part["replay"]["same"] and part["minutes_without_a_row"] == 0
        assert part["published"] > 100
    passed = all(p["right"][0] >= 0.65 for p in result["coins"].values())
    assert result["result"] == ("PASS" if passed else "FAIL")
    # too few good days: nothing is written, so nothing was read
    short = {s: (r.iloc[:5000], b, rule) for s, (r, b, rule) in coins.items()}
    monkeypatch.setattr(check, "load_all", lambda: short)
    with pytest.raises(SystemExit, match="nothing was read"):
        check.read(tmp_path / "again.json")
    assert not (tmp_path / "again.json").exists()
