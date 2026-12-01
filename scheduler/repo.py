"""The scheduler's own table: ingestion run records.

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from datetime import datetime

from core.db.pool import get_pool


def record_ingestion_run(
    job_id: str,
    started_at: datetime,
    finished_at: datetime,
    status: str,
    rows_written: int | None = None,
    error: str | None = None,
) -> None:
    with get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO ingestion_runs"
            " (job_id, started_at, finished_at, status, rows_written, error)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (job_id, started_at, finished_at, status, rows_written, error),
        )


def latest_success_times() -> dict[str, str]:
    """job_id -> ISO timestamp of its newest successful ingestion run."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT job_id, max(started_at) FROM ingestion_runs"
            " WHERE status = 'success' GROUP BY job_id"
        ).fetchall()
    return {job_id: ts.isoformat() for job_id, ts in rows}
