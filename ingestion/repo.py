"""Ingestion's own writes: bars, corporate events, news, and the guarded `write_*`.

Moved out of the old `storage.postgres_store` and `storage.writes` (P8, design 4.5/4.6).
"""

from datetime import datetime

import pandas as pd

from core.contracts.market import BAR_INTERVAL
from core.db.guard import _write
from core.db.pool import get_pool
from core.db.sql import _as_date, _as_datetime, _as_float, _as_str, _executemany

EVENT_TYPES = ("dividends", "splits")

# DO UPDATE (not DO NOTHING): Yahoo revises recent bars — the latest fetch
# wins, and the row count still can't grow.
_PRICE_BARS_SQL = """
    INSERT INTO price_bars
        (symbol, bar_timestamp, interval, open, high, low, close, volume)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (symbol, bar_timestamp, interval) DO UPDATE SET
        open = EXCLUDED.open,
        high = EXCLUDED.high,
        low = EXCLUDED.low,
        close = EXCLUDED.close,
        volume = EXCLUDED.volume,
        fetched_at = now()
"""

_CORPORATE_EVENTS_SQL = """
    INSERT INTO corporate_events (symbol, event_date, event_type, value)
    VALUES (%s, %s, %s, %s)
    ON CONFLICT (symbol, event_date, event_type) DO UPDATE SET
        value = EXCLUDED.value,
        fetched_at = now()
"""

_NEWS_SQL = """
    INSERT INTO news_items
        (id, symbol, title, publisher, url, published_at, summary)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (id, symbol) DO UPDATE SET
        title = EXCLUDED.title,
        publisher = EXCLUDED.publisher,
        url = EXCLUDED.url,
        published_at = EXCLUDED.published_at,
        summary = EXCLUDED.summary,
        fetched_at = now()
"""


def upsert_price_bars(symbol: str, interval: str, bars: pd.DataFrame) -> int:
    """Upsert fetcher-shaped history: datetime index, Open/High/Low/Close/Volume."""
    rows = [
        (
            symbol.upper(),
            _as_datetime(ts),
            interval,
            _as_float(bar.get("Open")),
            _as_float(bar.get("High")),
            _as_float(bar.get("Low")),
            _as_float(bar.get("Close")),
            # Float, not int: crypto base-asset volume is fractional and int()
            # truncated it (sub-1-unit minutes became 0). Column is NUMERIC.
            _as_float(bar.get("Volume")),
        )
        for ts, bar in bars.iterrows()
    ]
    return _executemany(_PRICE_BARS_SQL, rows)


def upsert_corporate_events(
    symbol: str, event_type: str, events: pd.DataFrame
) -> int:
    """Upsert fetcher-shaped events: datetime index, single value column."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unsupported event type: {event_type}")

    values = events.iloc[:, 0]
    rows = [
        (symbol.upper(), _as_date(ts), event_type, float(value))
        for ts, value in values.items()
        if not pd.isna(value)
    ]
    return _executemany(_CORPORATE_EVENTS_SQL, rows)


def upsert_events_snapshot(symbol: str, event_type: str, events: pd.DataFrame) -> int:
    """Upsert any fetcher-shaped events snapshot, decomposing 'actions'
    (Dividends + Stock Splits side by side) into the two stored types."""
    if event_type != "actions":
        return upsert_corporate_events(symbol, event_type, events)

    written = 0
    for column, single_type in (("Dividends", "dividends"), ("Stock Splits", "splits")):
        if column in events.columns:
            written += upsert_corporate_events(
                symbol, single_type, events[events[column] != 0][[column]]
            )
    return written


def latest_bar_timestamp(symbol: str, interval: str = BAR_INTERVAL) -> datetime | None:
    """Newest stored bar for a symbol/interval; None when nothing is stored.
    Used by the websocket ingester to bound its reconnect gap backfill."""
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT max(bar_timestamp) FROM price_bars"
            " WHERE symbol = %s AND interval = %s",
            (symbol.upper(), interval),
        ).fetchone()
    return row[0] if row else None


def upsert_news(symbol: str, news: pd.DataFrame) -> int:
    """Upsert fetcher-shaped news (NEWS_COLUMNS from ingestion.news_fetcher)."""
    rows = []
    for item in news.to_dict("records"):
        if pd.isna(item.get("id")) or pd.isna(item.get("title")):
            continue
        rows.append(
            (
                item["id"],
                symbol.upper(),
                item["title"],
                _as_str(item.get("publisher")),
                _as_str(item.get("url")),
                _as_datetime(item.get("published_at")),
                _as_str(item.get("summary")),
            )
        )
    return _executemany(_NEWS_SQL, rows)


def write_price_bars(
    symbol: str, bars: pd.DataFrame, interval: str | None = None
) -> None:
    _write(
        "price_bars",
        lambda: upsert_price_bars(
            symbol, interval or BAR_INTERVAL, bars
        ),
    )


def write_events(symbol: str, event_type: str, events: pd.DataFrame) -> None:
    _write(
        "corporate_events",
        lambda: upsert_events_snapshot(
            symbol, str(event_type), events
        ),
    )


def write_news(symbol: str, news: pd.DataFrame) -> None:
    _write("news_items", lambda: upsert_news(symbol, news))
