"""The world event log is the bus: world, director, broadcast and stream all write it.

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from datetime import datetime

from core.db.pool import get_pool
from core.db.sql import _as_datetime, _executemany

_WORLD_EVENTS_SQL = """
    INSERT INTO world_events (occurred_at, event_type, symbol, severity, payload)
    VALUES (%s, %s, %s, %s, %s)
"""


def append_world_events(events: list[dict]) -> int:
    """Append-only by design: the world's memory has no update or delete
    path anywhere in application code (docs/world-memory.md)."""
    import json as _json

    rows = [
        (
            _as_datetime(e["occurred_at"]),
            e["event_type"],
            # `or ""` (not the .get default): symbol-less events set the key to
            # None explicitly (scene_switched, stream_*), so .get returns None and
            # None.upper() would crash — one such row fails the whole batch.
            (e.get("symbol") or "").upper() or None,
            float(e["severity"]),
            _json.dumps(e.get("payload", {})),
        )
        for e in events
    ]
    return _executemany(_WORLD_EVENTS_SQL, rows)


def get_world_events(
    limit: int = 50,
    event_type: str | None = None,
    symbol: str | None = None,
    since: datetime | None = None,
) -> list[dict]:
    """Latest world events, newest first."""
    clauses, params = [], []
    if event_type is not None:
        clauses.append("event_type = %s")
        params.append(event_type)
    if symbol is not None:
        clauses.append("symbol = %s")
        params.append(symbol.upper())
    if since is not None:
        clauses.append("occurred_at > %s")
        params.append(since)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT id, occurred_at, event_type, symbol, severity, payload"
            f" FROM world_events{where} ORDER BY occurred_at DESC, id DESC LIMIT %s",
            (*params, limit),
        ).fetchall()
    return [
        {
            "id": event_id,
            "occurred_at": occurred.isoformat(),
            "event_type": etype,
            "symbol": sym,
            "severity": severity,
            "payload": payload,
        }
        for event_id, occurred, etype, sym, severity, payload in rows
    ]


def latest_world_event_time(event_type: str, symbol: str | None) -> datetime | None:
    """Newest occurrence of an event type (per symbol) — the salience
    cooldown guard derives its state from here, not from process memory."""
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT max(occurred_at) FROM world_events"
            " WHERE event_type = %s AND symbol IS NOT DISTINCT FROM %s",
            (event_type, symbol.upper() if symbol else None),
        ).fetchone()
    return row[0] if row else None
