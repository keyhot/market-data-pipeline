"""Restructure P9, review finding 1: ops/check_parity.py has its own copy of the three
snapshot helpers it used to import from scripts/backfill_postgres.py (a cross-group
import of private names). The two copies must behave the same, so this runs both on
the same files: a rename that parses differently, an order that differs, a snapshot
one reads and the other rejects, would fail here."""

import importlib

import pandas as pd
import pytest

from ops import check_parity

backfill_postgres = importlib.import_module("scripts.backfill_postgres")

GOOD = "ts,Open,Close\n2026-01-01T00:00:00+00:00,1,2\n2026-01-02T00:00:00+00:00,2,3\n"


def _tree(tmp_path):
    d = tmp_path / "tickers"
    d.mkdir()
    files = {
        "BTCUSDT_1d_2026-02-01T00-00-00Z.csv": GOOD,
        "BRK_B_1d_2026-01-01T00-00-00Z.csv": GOOD,
        "AAPL_1d_2026-03-01T00-00-00Z.csv": GOOD,
        "BAD_1d_2026-01-05T00-00-00Z.csv": "ts,Open\n1,2\n3,4\n",
        "UGLY_1d_2026-01-06T00-00-00Z.csv": "ts,Open\nnot-a-date,2\n",
        "EMPTY_1d_2026-01-07T00-00-00Z.csv": "",
    }
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    return d


def test_both_copies_list_the_snapshots_in_the_same_order(tmp_path):
    d = _tree(tmp_path)
    assert check_parity._snapshots_oldest_first(d) == (
        backfill_postgres._snapshots_oldest_first(d)
    )
    missing = tmp_path / "nowhere"
    assert check_parity._snapshots_oldest_first(missing) == []
    assert backfill_postgres._snapshots_oldest_first(missing) == []


@pytest.mark.parametrize(
    "name",
    ["AAPL_1d_x.csv", "BRK_B_1d_x.csv", "A_B_C_dividends_x.csv", "BTCUSDT_news_x.csv"],
)
def test_both_copies_parse_a_name_the_same(name, tmp_path):
    path = tmp_path / name
    assert check_parity._parse_name(path) == backfill_postgres._parse_name(path)
    assert check_parity._parse_name(path)[0] != ""


def test_both_copies_read_or_reject_each_snapshot_the_same(tmp_path):
    d = _tree(tmp_path)
    for path in sorted(d.glob("*.csv")):
        backfill_postgres._REJECTIONS.clear()
        check_parity._REJECTIONS.clear()
        old, new = backfill_postgres._read_csv(path), check_parity._read_csv(path)
        assert (old is None) == (new is None), path.name
        if old is not None:
            pd.testing.assert_frame_equal(old, new)
        assert backfill_postgres._REJECTIONS == check_parity._REJECTIONS, path.name
    # the rejecting cases were exercised, not just the good ones
    assert check_parity._read_csv(d / "BAD_1d_2026-01-05T00-00-00Z.csv") is None
    assert check_parity._read_csv(d / "BTCUSDT_1d_2026-02-01T00-00-00Z.csv") is not None
