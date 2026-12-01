from datetime import UTC, datetime
from pathlib import Path

from core.paths import DATA_DIR

_DATA_ROOT = DATA_DIR


def utc_timestamp_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")


def sanitize_ticker(ticker: str) -> str:
    return ticker.upper().replace("^", "").replace("/", "_").replace(".", "_")


def raw_data_path(ticker, interval, timestamp=None) -> Path:
    ticker = sanitize_ticker(ticker)
    if timestamp is None:
        timestamp = utc_timestamp_str()
    return _DATA_ROOT / "raw" / "tickers" / f"{ticker}_{interval}_{timestamp}.csv"


def raw_event_path(ticker, event_type, timestamp=None) -> Path:
    ticker = sanitize_ticker(ticker)
    if timestamp is None:
        timestamp = utc_timestamp_str()
    return _DATA_ROOT / "raw" / "events" / f"{ticker}_{event_type}_{timestamp}.csv"


def raw_news_path(ticker, timestamp=None) -> Path:
    ticker = sanitize_ticker(ticker)
    if timestamp is None:
        timestamp = utc_timestamp_str()
    return _DATA_ROOT / "raw" / "news" / f"{ticker}_news_{timestamp}.csv"
