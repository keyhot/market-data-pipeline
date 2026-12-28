"""E19 "big or quiet" (vault Docs/e19-move-size-preregistration.md)."""

import json

import numpy as np
import pandas as pd
import pytest

from model import move_size as ms

WEEK = ms.HISTORY_BARS  # the fewest bars a guess can be made from


def make_bars(n=WEEK + 3000, seed=0, start="2024-03-04"):
    """A price whose restlessness comes and goes, like a real one."""
    rng = np.random.default_rng(seed)
    calm = np.sin(np.arange(n) / 400.0) + np.repeat(
        rng.normal(0, 0.6, n // 60 + 1), 60)[:n]
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 3e-4, n) * np.exp(calm)))
    index = pd.date_range(start, periods=n, freq="1min", tz="UTC")
    return pd.DataFrame({"open": close, "high": close, "low": close,
                         "close": close, "volume": 1.0}, index=index)


@pytest.fixture(scope="module")
def bars():
    return make_bars()


@pytest.fixture(scope="module")
def long_bars():
    return make_bars(WEEK + 60_000, seed=3)


@pytest.fixture(scope="module")
def model(long_bars):
    return ms.fit(ms.table(long_bars))


# --- what may be known ----------------------------------------------------------

def test_later_bars_change_nothing_earlier(bars):
    t = WEEK + 1234
    changed = bars.copy()
    changed.iloc[t + 1:, :4] *= 1.7
    before, after = ms.inputs(bars), ms.inputs(changed)
    pd.testing.assert_frame_equal(before.iloc[: t + 1], after.iloc[: t + 1])
    assert not np.allclose(before.iloc[t + 1:], after.iloc[t + 1:], equal_nan=True)


def test_the_price_level_does_not_matter(bars):
    times_ten = bars.copy()
    times_ten.iloc[:, :4] *= 10
    same = [*ms.INPUTS, "usual"]
    pd.testing.assert_frame_equal(
        ms.inputs(bars)[same], ms.inputs(times_ten)[same], rtol=1e-6)


def test_the_usual_move_is_the_median_of_the_672_moves_that_are_over(bars):
    close = bars["close"].to_numpy()
    for t in (WEEK - 1, WEEK + 7, WEEK + 2001):
        ends = t - 15 * np.arange(672)
        by_hand = np.median(np.abs(close[ends] / close[ends - 15] - 1))
        assert ms.inputs(bars)["usual"].iloc[t] == pytest.approx(by_hand, rel=1e-12)


def test_the_inputs_match_the_written_formulas(bars):
    t = WEEK + 77
    row, close = ms.inputs(bars).iloc[t], bars["close"].to_numpy()
    r1 = np.diff(np.log(close[: t + 1]))
    move = abs(close[t] / close[t - 15] - 1)
    assert row["last"] == pytest.approx(np.log(move + 1e-5) - np.log(row["usual"]))
    for w in (15, 60, 1440, 10080):
        rv = np.sqrt(15 * np.mean(r1[-w:] ** 2))
        assert row[f"rv{w}"] == pytest.approx(
            np.log(rv + 1e-5) - np.log(row["usual"]), rel=1e-6)


# --- the answer -----------------------------------------------------------------

def test_the_answer_is_the_next_fifteen_minutes_against_the_usual_move(bars):
    table, close = ms.table(bars), bars["close"].to_numpy()
    t = WEEK + 500
    big = abs(close[t + 15] / close[t] - 1) > table["usual"].iloc[t]
    assert table["big"].iloc[t] == float(big)
    assert table["big"].iloc[-15:].isna().all()
    assert table["big"].dropna().nunique() == 2


def test_an_exact_tie_is_quiet():
    """The price doubles every 15 minutes, so every move equals the usual one."""
    n = WEEK + 40
    frame = make_bars(n)
    frame["close"] = 2.0 ** (np.arange(n) // 15 - 500)
    table = ms.table(frame)
    t = WEEK + 5
    assert table["usual"].iloc[t] == 1.0
    assert table["big"].iloc[t] == 0.0


def test_no_answer_when_the_judging_minute_is_missing(bars):
    t = WEEK + 500
    table = ms.table(bars.drop(bars.index[t + 15]))
    assert np.isnan(table["big"].loc[bars.index[t]])
    assert not np.isnan(table["big"].loc[bars.index[t + 1]])


# --- missing bars ---------------------------------------------------------------

def test_no_guess_before_seven_days_of_bars(bars, model):
    assert ms.guess(bars.iloc[: WEEK - 1], model) is None
    assert ms.guess(bars.iloc[:WEEK], model) is not None


def test_one_missing_minute_does_not_silence_the_robot(bars, model):
    t = WEEK + 900
    holed = bars.iloc[: t + 1].drop(bars.index[t - 2000])
    whole = ms.guess(bars.iloc[: t + 1], model)
    assert ms.guess(holed, model)["chance_big"] == pytest.approx(
        whole["chance_big"], abs=0.01)


def test_too_many_missing_minutes_do(bars, model):
    t = WEEK + 900
    six_percent = bars.index[t - 3000 - WEEK * 6 // 100: t - 3000]
    assert ms.guess(bars.iloc[: t + 1].drop(six_percent), model) is None


def test_the_usual_move_needs_its_own_moves(bars, model):
    """Forty lost bars, all on one minute of the quarter hour: 0.4 % of the
    bars, but 6 % of the moves that guesses on that minute are measured by."""
    t = WEEK + 900
    lost = bars.index[t - 1500 - 15 * np.arange(40)]
    holed = bars.iloc[: t + 1].drop(lost)
    assert ms.guess(holed, model) is None
    assert ms.guess(holed.iloc[:-1], model) is not None


def test_a_minute_without_trades_is_a_missing_minute(bars):
    t = WEEK + 900
    silent = bars.copy()
    silent.iloc[t, silent.columns.get_loc("volume")] = 0.0
    pd.testing.assert_frame_equal(
        ms.inputs(silent), ms.inputs(bars.drop(bars.index[t])))


def test_a_price_that_never_moves_gives_no_guess(bars, model):
    frozen = bars.copy()
    frozen["close"] = 100.0
    assert ms.guess(frozen, model) is None


# --- one path for past and present ----------------------------------------------

@pytest.mark.parametrize("back", [0, 1, 7, 44, 1501])
def test_the_live_guess_is_the_one_the_past_table_gives(bars, model, back):
    """The live job sees only the newest bars; the report sees years."""
    holed = bars.drop(bars.index[[WEEK + 10, WEEK + 1200]])
    end = len(holed) - back
    live = ms.guess(holed.iloc[end - WEEK - 5: end], model)
    stamp = holed.index[end - 1]
    past = ms.inputs(holed).loc[[stamp]]
    assert live["stamp"] == stamp
    assert live["chance_big"] == pytest.approx(
        ms.chance_big(past, model)[0], abs=1e-9)
    assert live["usual"] == pytest.approx(past["usual"].iloc[0], rel=1e-9)
    assert live["line"] == pytest.approx(live["usual"] * holed["close"].loc[stamp])


def test_store_shaped_bars_work_too(bars, model):
    rows = [{"timestamp": ts.isoformat(), **row}
            for ts, row in bars.iloc[:WEEK].to_dict("index").items()]
    assert ms.guess(pd.DataFrame(rows), model) == ms.guess(bars.iloc[:WEEK], model)


# --- the model --------------------------------------------------------------------

def test_the_hour_is_that_of_the_guessed_window():
    monday = pd.DatetimeIndex(["2024-03-04 09:58", "2024-03-04 09:59",
                               "2024-03-10 23:59"], tz="UTC")
    assert ms.hour_of_week(monday).tolist() == [9, 10, 0]


def test_the_rule_finds_restless_hours(long_bars, model):
    table = ms.table(long_bars).dropna()
    p = ms.chance_big(table, model)
    assert table["big"][p > 0.6].mean() > 0.6
    assert table["big"][p < 0.4].mean() < 0.4


def test_the_gate_comes_from_the_last_fifth_that_the_first_fit_did_not_see(long_bars):
    table = ms.table(long_bars).dropna()
    cut = int(len(table) * 0.8)
    first = table[table.index <= table.index[cut] - pd.Timedelta("15min")]
    p = ms.chance_big(table.iloc[cut:], ms.fit_rule(first))
    assert ms.fit(table)["cutoff"] == pytest.approx(
        np.quantile(np.abs(p - 0.5), 0.8), rel=1e-9)


def test_the_model_survives_being_written_to_a_file(bars, model):
    again = json.loads(json.dumps(model))
    assert ms.guess(bars, again) == ms.guess(bars, model)


# --- which guesses go out -----------------------------------------------------------

def test_no_new_guess_while_one_is_open():
    stamps = pd.date_range("2024-01-01", periods=40, freq="1min", tz="UTC")
    p = np.full(40, 0.9)
    p[:3] = 0.55
    out = ms.published(stamps, p, cutoff=0.2)
    assert stamps[out].minute.tolist() == [3, 18, 33]


def test_a_quiet_guess_is_as_confident_as_a_big_one():
    stamps = pd.date_range("2024-01-01", periods=2, freq="15min", tz="UTC")
    assert ms.published(stamps, np.array([0.2, 0.8]), cutoff=0.3).tolist() == [0, 1]


# --- the seal -------------------------------------------------------------------------

@pytest.mark.parametrize("day, ok", [
    ("2025-12-31 23:59", True), ("2026-01-01 00:00", False),
    ("2026-09-27 23:59", False), ("2026-09-28 00:00", True)])
def test_sealed_bars_are_refused(day, ok):
    index = pd.DatetimeIndex([day], tz="UTC")
    if ok:
        ms.refuse_sealed(index)
    else:
        with pytest.raises(ValueError, match="sealed"):
            ms.refuse_sealed(index)
