"""The E19 report script: what it loads, and that the one read stays one."""

import json

import numpy as np
import pandas as pd
import pytest

from model import move_size as ms
from scripts import move_size_report as report


def test_the_confirmation_window_is_the_frozen_one():
    w = report.CONFIRM
    assert (str(w.load_from), str(w.score_from), str(w.end)) == (
        "2026-09-28 00:00:00+00:00", "2026-10-06 00:00:00+00:00",
        "2026-12-28 00:00:00+00:00")
    assert str(w.train_until) == "2026-01-01 00:00:00+00:00"
    ms.refuse_sealed(pd.DatetimeIndex([w.load_from, w.end]))


def test_the_rehearsal_uses_only_used_years():
    assert report.REHEARSAL.end <= ms.SEALED[0]
    assert report.REHEARSAL.train_until <= report.REHEARSAL.score_from


def test_the_one_read_refuses_to_run_twice(tmp_path):
    done = tmp_path / "e19_confirm.json"
    done.write_text("{}")
    with pytest.raises(SystemExit, match="already"):
        report.confirm(tmp_path, out=done, window=report.CONFIRM)
    assert done.read_text() == "{}"


def _bars(start, end, seed=1):
    index = pd.date_range(start, end, freq="1min", tz="UTC", inclusive="left")
    rng = np.random.default_rng(seed)
    calm = np.repeat(rng.normal(0, 0.8, len(index) // 60 + 1), 60)[: len(index)]
    close = 100 * np.exp(np.cumsum(rng.normal(0, 3e-4, len(index)) * np.exp(calm)))
    return pd.DataFrame({"close": close, "volume": 1.0}, index=index)


def test_judged_rows_end_where_the_window_ends():
    """The last judged close is the last bar of the window, and warm-up rows are
    not scored."""
    window = report.Window(
        train_until=pd.Timestamp("2024-03-01", tz="UTC"),
        load_from=pd.Timestamp("2024-03-01", tz="UTC"),
        score_from=pd.Timestamp("2024-03-09", tz="UTC"),
        end=pd.Timestamp("2024-03-12", tz="UTC"))
    rows = report.scored_rows(_bars("2024-03-01", "2024-03-12"), window)
    assert rows.index[0] == window.score_from
    assert rows.index[-1] == pd.Timestamp("2024-03-11 23:44", tz="UTC")
    assert rows["big"].notna().all()


@pytest.mark.parametrize("early, late", [("1D", "0D"), ("0D", "1min")])
def test_bars_from_outside_the_window_are_refused(early, late):
    window = report.REHEARSAL
    bars = _bars(window.load_from - pd.Timedelta(early),
                 window.end + pd.Timedelta(late))
    with pytest.raises(ValueError, match="outside"):
        report.scored_rows(bars, window)


def test_training_answers_end_before_the_cut():
    until = pd.Timestamp("2024-01-15", tz="UTC")
    rows = report.training_rows(ms.table(_bars("2024-01-01", "2024-01-20")), until)
    assert rows.index[-1] == until - pd.Timedelta("16min")


def test_the_leaked_control_scores_near_perfect_and_the_shuffled_one_does_not():
    table = report.with_answer_ahead(_bars("2024-01-01", "2024-02-20"))
    leaked, shuffled = report.controls(
        table, until=pd.Timestamp("2024-02-10", tz="UTC"),
        start=pd.Timestamp("2024-02-10", tz="UTC"),
        end=pd.Timestamp("2024-02-20", tz="UTC"))
    assert leaked > 0.97
    assert 0.35 < shuffled < 0.65


def test_results_are_plain_json(tmp_path):
    path = tmp_path / "x.json"
    report.write(path, {"a": np.float64(1.5), "b": np.bool_(True), "n": np.int64(3)})
    assert json.loads(path.read_text()) == {"a": 1.5, "b": True, "n": 3}
