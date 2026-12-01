"""The now-playing read (the writer is `stream.music.repo`).

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from core.db.pool import get_pool


def get_now_playing() -> dict | None:
    """The bed's current track, or None when nothing has ever played."""
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT track_file, title, artist, source, source_url, license,"
            "       duration_seconds, started_at"
            "  FROM music_now_playing WHERE id = 1",
        ).fetchone()
    if not row:
        return None
    return {
        "file": row[0],
        "title": row[1],
        "artist": row[2],
        "source": row[3],
        "source_url": row[4],
        "license": row[5],
        "duration_seconds": float(row[6]) if row[6] is not None else None,
        "started_at": row[7],
    }
