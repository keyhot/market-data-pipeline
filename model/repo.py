"""The model group's own table: `size_guesses`, the hidden run of E19 (Sprint 25 T6).

No other module names the table, so nothing on air can read a hidden guess
(`tests/unit/test_size_shadow.py` holds that).
"""

from datetime import datetime

from core.db.guard import _write
from core.db.pool import get_pool
from core.db.sql import _executemany

_COLUMNS = ("symbol", "guess_timestamp", "rule_version", "horizon_minutes",
            "chance_big", "cutoff", "usual", "close", "confident", "published")

# DO NOTHING, not DO UPDATE: the first guess for a minute is the record.
_INSERT = (f"INSERT INTO size_guesses ({', '.join(_COLUMNS)})"
           f" VALUES ({', '.join(['%s'] * len(_COLUMNS))})"
           " ON CONFLICT (symbol, guess_timestamp, rule_version) DO NOTHING")

_ANSWER = ("UPDATE size_guesses SET resolved_at = now(), move = %s, big = %s"
           " WHERE symbol = %s AND guess_timestamp = %s AND rule_version = %s"
           " AND resolved_at IS NULL")


def write_size_guess(guess: dict) -> None:
    row = tuple(guess[name] for name in _COLUMNS)
    _write("size_guesses", lambda: _executemany(_INSERT, [row]))


def last_published(symbol: str) -> datetime | None:
    """Stamp of the coin's newest published guess."""
    with get_pool().connection() as conn:
        return conn.execute(
            "SELECT max(guess_timestamp) FROM size_guesses"
            " WHERE symbol = %s AND published", (symbol,)).fetchone()[0]


def due_size_guesses(limit: int = 1000) -> list[dict]:
    """Unanswered guesses whose last bar is stored and traded, with its close as
    `later`. The join keeps guesses that can never be answered out of the limit."""
    names = ("symbol", "guess_timestamp", "rule_version", "close", "usual", "later")
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT g.symbol, g.guess_timestamp, g.rule_version, g.close, g.usual,"
            " b.close::float8 FROM size_guesses g JOIN price_bars b"
            " ON b.symbol = g.symbol AND b.interval = '1m' AND b.volume > 0"
            " AND b.bar_timestamp = g.guess_timestamp"
            " + g.horizon_minutes * interval '1 minute'"
            " WHERE g.resolved_at IS NULL ORDER BY g.guess_timestamp LIMIT %s",
            (limit,)).fetchall()
    return [dict(zip(names, row, strict=True)) for row in rows]


def write_size_answers(answers: list[dict]) -> None:
    rows = [(a["move"], a["big"], a["symbol"], a["guess_timestamp"],
             a["rule_version"]) for a in answers]
    _write("size_guesses", lambda: _executemany(_ANSWER, rows))


def read_size_guesses(symbol: str, rule_version: str) -> list[dict]:
    """Every stored guess of one coin and rule, oldest first, for the replay check."""
    names = ("stamp", "chance_big", "usual", "cutoff", "published", "big", "created")
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT guess_timestamp, chance_big, usual, cutoff, published, big,"
            " created_at FROM size_guesses WHERE symbol = %s AND rule_version = %s"
            " ORDER BY guess_timestamp", (symbol, rule_version)).fetchall()
    return [dict(zip(names, row, strict=True)) for row in rows]
