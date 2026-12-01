"""Shared SQL helpers: batch execute and the pandas -> Python value coercions.

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from datetime import date, datetime

import pandas as pd

from core.db.pool import get_pool


def _executemany(sql: str, rows: list[tuple]) -> int:
    if not rows:
        return 0
    with get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
    return len(rows)


def _as_datetime(value) -> datetime | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).to_pydatetime()


def _as_date(value) -> date:
    return pd.Timestamp(value).date()


def _as_float(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _as_int(value) -> int | None:
    return None if value is None or pd.isna(value) else int(value)


def _as_str(value) -> str | None:
    return None if value is None or pd.isna(value) else str(value)
