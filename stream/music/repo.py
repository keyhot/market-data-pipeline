"""The now-playing write (one writer: the music bed).

Moved out of the old `storage.postgres_store` (P8, design 4.5).
"""

from datetime import datetime

from core.db.pool import get_pool

_NOW_PLAYING_SQL = """
    INSERT INTO music_now_playing
        (id, track_file, title, artist, source, source_url, license,
         duration_seconds, started_at, updated_at)
    VALUES (1, %s, %s, %s, %s, %s, %s, %s, %s, now())
    ON CONFLICT (id) DO UPDATE SET
        track_file = EXCLUDED.track_file,
        title = EXCLUDED.title,
        artist = EXCLUDED.artist,
        source = EXCLUDED.source,
        source_url = EXCLUDED.source_url,
        license = EXCLUDED.license,
        duration_seconds = EXCLUDED.duration_seconds,
        started_at = EXCLUDED.started_at,
        updated_at = now()
"""


def set_now_playing(
    track_file: str,
    title: str,
    artist: str,
    source: str,
    source_url: str,
    license_name: str,
    duration_seconds: float | None,
    started_at: datetime,
) -> None:
    """Record the track the bed just started.

    The music runner lives on the host (it needs the OBS socket) and the API
    that renders the credit lives in a container, so Postgres is the only thing
    both can reach. One row, updated in place — see db/migrations/migrate_015.sql for
    why this is not a world_event.
    """
    with get_pool().connection() as conn:
        conn.execute(
            _NOW_PLAYING_SQL,
            (
                track_file,
                title,
                artist,
                source,
                source_url,
                license_name,
                duration_seconds,
                started_at,
            ),
        )
