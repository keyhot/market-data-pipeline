"""Market reads shared across groups (bars, closes, corporate events, news).

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from datetime import datetime

from core.db.pool import get_pool
from core.db.sql import _as_float

# Every current fetch produces daily bars; the API's TimeRange is the fetch
# range, not bar granularity (docs/postgres-schema-spike.md).
BAR_INTERVAL = "1d"


def get_price_bars(
    symbol: str, interval: str = BAR_INTERVAL, limit: int = 100
) -> list[dict]:
    """Latest `limit` bars for a symbol, oldest first (chart-friendly)."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT bar_timestamp, open, high, low, close, volume FROM price_bars"
            " WHERE symbol = %s AND interval = %s"
            " ORDER BY bar_timestamp DESC LIMIT %s",
            (symbol.upper(), interval, limit),
        ).fetchall()
    return [
        {
            "timestamp": ts.isoformat(),
            "open": _as_float(open_),
            "high": _as_float(high),
            "low": _as_float(low),
            "close": _as_float(close),
            # NUMERIC comes back as Decimal; coerce to float for JSON like OHLC.
            "volume": _as_float(volume),
        }
        for ts, open_, high, low, close, volume in reversed(rows)
    ]


def get_latest_closes(symbols: list[str]) -> list[dict]:
    """Newest daily close per symbol; symbols without bars are absent."""
    if not symbols:
        return []
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (symbol) symbol, bar_timestamp, close"
            " FROM price_bars WHERE symbol = ANY(%s) AND interval = %s"
            " ORDER BY symbol, bar_timestamp DESC",
            ([s.upper() for s in symbols], BAR_INTERVAL),
        ).fetchall()
    return [
        {"symbol": symbol, "timestamp": ts.isoformat(), "close": _as_float(close)}
        for symbol, ts, close in rows
    ]


def get_bar_close(
    symbol: str, interval: str, bar_timestamp: datetime
) -> float | None:
    """Close of one exact stored bar; None when that bar is missing."""
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT close FROM price_bars WHERE symbol = %s AND interval = %s"
            " AND bar_timestamp = %s",
            (symbol.upper(), interval, bar_timestamp),
        ).fetchone()
    return _as_float(row[0]) if row else None


def get_corporate_events(
    symbol: str, event_type: str | None = None, limit: int = 100
) -> list[dict]:
    """Latest `limit` events for a symbol, oldest first. None = all types."""
    sql = (
        "SELECT event_date, event_type, value FROM corporate_events"
        " WHERE symbol = %s"
    )
    params: list = [symbol.upper()]
    if event_type is not None:
        sql += " AND event_type = %s"
        params.append(event_type)
    sql += " ORDER BY event_date DESC LIMIT %s"
    params.append(limit)

    with get_pool().connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {"date": event_date.isoformat(), "event_type": kind, "value": _as_float(value)}
        for event_date, kind, value in reversed(rows)
    ]


def get_news_items(symbol: str, limit: int = 20) -> list[dict]:
    """Latest `limit` news items for a symbol, newest first."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT id, title, publisher, url, published_at, summary"
            " FROM news_items WHERE symbol = %s"
            " ORDER BY published_at DESC NULLS LAST LIMIT %s",
            (symbol.upper(), limit),
        ).fetchall()
    return [
        {
            "id": id_,
            "title": title,
            "publisher": publisher,
            "url": url,
            "published_at": published_at.isoformat() if published_at else None,
            "summary": summary,
        }
        for id_, title, publisher, url, published_at, summary in rows
    ]
