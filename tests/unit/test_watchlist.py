import pytest

from scheduler.watchlist import (
    DEFAULT_WATCHLIST_PATH,
    EventJobSpec,
    TickerJobSpec,
    WatchlistError,
    load_watchlist,
)


def write_yaml(tmp_path, content):
    path = tmp_path / "watchlist.yaml"
    path.write_text(content)
    return path


def test_load_valid_watchlist(tmp_path):
    path = write_yaml(
        tmp_path,
        """
interval_seconds: 120
tickers:
  - symbol: aapl
    time_ranges: [1d, 5d]
events:
  - symbol: AAPL
    event_types: [dividends]
""",
    )

    watchlist = load_watchlist(path)

    assert watchlist.interval_seconds == 120
    assert watchlist.tickers == (
        TickerJobSpec("AAPL", "1d"),
        TickerJobSpec("AAPL", "5d"),
    )
    assert watchlist.events == (EventJobSpec("AAPL", "dividends"),)


def test_interval_defaults_when_omitted(tmp_path):
    path = write_yaml(tmp_path, "tickers:\n  - symbol: AAPL\n    time_ranges: [1d]\n")

    assert load_watchlist(path).interval_seconds == 300


def test_missing_file_rejected(tmp_path):
    with pytest.raises(WatchlistError, match="not found"):
        load_watchlist(tmp_path / "nope.yaml")


def test_checked_in_watchlist_is_valid():
    watchlist = load_watchlist(DEFAULT_WATCHLIST_PATH)

    assert watchlist.tickers


def test_crypto_market_parsed(tmp_path):
    path = write_yaml(
        tmp_path,
        "tickers:\n"
        "  - symbol: BTCUSDT\n"
        "    time_ranges: [1d]\n"
        "    market: crypto\n"
        "  - symbol: AAPL\n"
        "    time_ranges: [1d]\n",
    )

    watchlist = load_watchlist(path)

    assert watchlist.tickers[0].market == "crypto"
    assert watchlist.tickers[1].market == "equity"


@pytest.mark.parametrize(
    ("content", "match"),
    [
        pytest.param(
            "tickers:\n  - symbol: AAPL\n    time_ranges: [7w]\n",
            "7w",
            id="invalid_time_range_rejected",
        ),
        pytest.param(
            "events:\n  - symbol: AAPL\n    event_types: [ipo]\n",
            "ipo",
            id="invalid_event_type_rejected",
        ),
        pytest.param(
            "tickers:\n  - time_ranges: [1d]\n", "symbol", id="missing_symbol_rejected"
        ),
        pytest.param(
            "interval_seconds: -5\n", "positive", id="negative_interval_rejected"
        ),
        pytest.param(
            "tickers:\n  - symbol: BTCUSDT\n    time_ranges: [1d]\n    market: forex\n",
            "market",
            id="invalid_market_rejected",
        ),
    ],
)
def test_invalid_watchlist_rejected(tmp_path, content, match):
    path = write_yaml(tmp_path, content)

    with pytest.raises(WatchlistError, match=match):
        load_watchlist(path)
