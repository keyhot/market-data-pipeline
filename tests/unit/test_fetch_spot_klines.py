"""The archive fetcher's month range and its exit status (no network)."""

import pandas as pd
import pytest

from scripts import fetch_spot_klines as fetcher


@pytest.fixture
def asked(monkeypatch, tmp_path):
    """Records every month asked for; `asked.outcome` answers."""
    class Asked(list):
        outcome = "fetched"

    log = Asked()

    def fake(symbol, interval, month, dest):
        log.append((symbol, interval, str(month)))
        return log.outcome

    monkeypatch.setattr(fetcher, "_fetch_month", fake)
    monkeypatch.setattr(fetcher, "report", lambda *a, **k: None)
    log.argv = ["--dest", str(tmp_path), "--symbols", "BTCUSDT",
                "--intervals", "1m"]
    return log


def test_only_the_asked_months_are_fetched(asked):
    assert fetcher.main([*asked.argv, "--start", "2025-11", "--end", "2025-12"]) == 0
    assert sorted(asked) == [("BTCUSDT", "1m", "2025-11"), ("BTCUSDT", "1m", "2025-12")]


def test_without_a_range_it_runs_from_the_listing_to_the_last_full_month(asked):
    fetcher.main(asked.argv)
    months = sorted(m for _, _, m in asked)
    assert months[0] == "2017-08"
    assert months[-1] == str(fetcher.last_complete_month())


@pytest.mark.parametrize("outcome", ["missing", "checksum-failed"])
def test_a_month_that_did_not_arrive_is_an_error(asked, outcome):
    asked.outcome = outcome
    assert fetcher.main([*asked.argv, "--start", "2025-12", "--end", "2025-12"]) == 1


def test_the_default_intervals_do_not_pull_years_of_minutes():
    assert "1m" not in fetcher.INTERVALS
    assert pd.Period("2017-08") <= fetcher.last_complete_month()
