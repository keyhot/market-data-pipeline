"""Raw CSV snapshots under data/raw: file naming and writing (restructure P9).

`storage/naming.py` and `storage/filesystem.py` merged here, the code of each block
unchanged. `_DATA_ROOT` is the one place the raw root is read: `raw_data_path`,
`raw_event_path` and `raw_news_path` look it up in this module's globals at call
time, and tests/conftest.py redirects it to a per-test tmp dir.
"""

import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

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


RETENTION_COUNT = 5
# Timestamp suffix appended to filenames: "_" + "2024-01-01T12-00-00Z" = 21 chars
_TIMESTAMP_SUFFIX_LEN = 21


def save_csv(path: Path, df: pd.DataFrame, keep: int = RETENTION_COUNT) -> None:
    ensure_dir(path.parent)
    df.to_csv(path)
    _prune_files(path, keep)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _prune_files(path: Path, keep: int) -> None:
    prefix = path.stem[:-_TIMESTAMP_SUFFIX_LEN]
    matches = sorted(path.parent.glob(f"{prefix}_*.csv"))
    for old in matches[: max(0, len(matches) - keep)]:
        old.unlink()


CSV_WRITE_ENABLED_ENV = "CSV_WRITE_ENABLED"


def csv_write_enabled() -> bool:
    raw = os.environ.get(CSV_WRITE_ENABLED_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in {"0", "false", "no"}
