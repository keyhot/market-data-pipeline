"""The `signals` table: two writers (model, world.resolver), so it lives in the kernel.

Moved out of the old `storage.postgres_store` and `storage.writes` (P8, design 4.5/4.6).
"""

from datetime import datetime

from core.contracts.market import BAR_INTERVAL
from core.db.guard import _write
from core.db.pool import get_pool
from core.db.sql import _as_datetime, _executemany

_SIGNALS_SQL = """
    INSERT INTO signals
        (symbol, interval, signal_timestamp, model_version, horizon_bars,
         direction, probability)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (symbol, interval, signal_timestamp, model_version) DO UPDATE SET
        horizon_bars = EXCLUDED.horizon_bars,
        direction = EXCLUDED.direction,
        probability = EXCLUDED.probability
"""


def upsert_signals(signals: list[dict]) -> int:
    """Idempotent signal upsert; re-predicting the same bar never duplicates.
    Resolution columns (resolved_at, outcome) are owned by the Sprint 10
    resolver and deliberately untouched here."""
    rows = [
        (
            s["symbol"].upper(),
            s["interval"],
            _as_datetime(s["signal_timestamp"]),
            s["model_version"],
            int(s["horizon_bars"]),
            s["direction"],
            float(s["probability"]),
        )
        for s in signals
    ]
    return _executemany(_SIGNALS_SQL, rows)


def get_signals(
    symbol: str, interval: str = BAR_INTERVAL, limit: int = 50
) -> list[dict]:
    """Latest signals for a symbol, newest first, outcomes included."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT signal_timestamp, model_version, horizon_bars, direction,"
            " probability, resolved_at, outcome FROM signals"
            " WHERE symbol = %s AND interval = %s"
            " ORDER BY signal_timestamp DESC LIMIT %s",
            (symbol.upper(), interval, limit),
        ).fetchall()
    return [
        {
            "signal_timestamp": ts.isoformat(),
            "model_version": version,
            "horizon_bars": horizon,
            "direction": direction,
            "probability": probability,
            "resolved_at": resolved.isoformat() if resolved else None,
            "outcome": outcome,
        }
        for ts, version, horizon, direction, probability, resolved, outcome in rows
    ]


def get_signal_accuracy(
    symbol: str, interval: str = "1m", window: int = 50
) -> dict:
    """Rolling honesty: hit rate and streak over the last `window` resolved
    signals. Zero resolved signals is a defined empty result, not an error."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT outcome, probability FROM signals"
            " WHERE symbol = %s AND interval = %s AND resolved_at IS NOT NULL"
            " ORDER BY signal_timestamp DESC LIMIT %s",
            (symbol.upper(), interval, window),
        ).fetchall()
    outcomes = [outcome for outcome, _ in rows]
    wins = outcomes.count("win")
    streak = 0
    for outcome in outcomes:  # newest first; count the leading run
        if outcome != outcomes[0]:
            break
        streak += 1
    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "window": window,
        "resolved": len(outcomes),
        "wins": wins,
        "losses": len(outcomes) - wins,
        "hit_rate": wins / len(outcomes) if outcomes else None,
        "current_streak": streak,
        "streak_outcome": outcomes[0] if outcomes else None,
    }


def get_all_signal_accuracy(symbols: list[str], interval: str = "1m") -> list[dict]:
    """Accuracy summaries for many symbols (dashboard/overlay shape)."""
    return [get_signal_accuracy(symbol, interval) for symbol in symbols]


def get_model_accuracy(
    symbols: list[str], interval: str = "1m", window: int = 100
) -> dict:
    """The model's record over the newest `window` judged signals of all `symbols`
    together: the rows of `get_judged_calls`, which the 3D room's record screen and
    the signals strip count too, so every page on air shows one number (KI-012,
    KI-133). It was 50 per symbol, which is another 100 whenever one coin was
    guessed more often than the other."""
    per = {s.upper(): {"resolved": 0, "wins": 0, "hit_rate": None} for s in symbols}
    for row in get_judged_calls(symbols, window, interval):
        own = per[row["symbol"]]
        own["resolved"] += 1
        own["wins"] += row["outcome"] == "win"
        own["hit_rate"] = own["wins"] / own["resolved"]
    wins = sum(own["wins"] for own in per.values())
    resolved = sum(own["resolved"] for own in per.values())
    return {
        "window": window,
        "resolved": resolved,
        "wins": wins,
        "losses": resolved - wins,
        "hit_rate": wins / resolved if resolved else None,
        "per_symbol": per,
    }


def get_signal_record(interval: str = "1m") -> dict:
    """The model's ALL-TIME record of resolved calls, for the public title
    (`stream.broadcast.metadata`). Not windowed: the on-air pages show the last 100,
    this is every call ever scored. `since` is the first resolved call's date;
    `horizon_bars` is the latest call's horizon."""
    with get_pool().connection() as conn:
        wins, losses, since = conn.execute(
            "SELECT count(*) FILTER (WHERE outcome = 'win'),"
            " count(*) FILTER (WHERE outcome = 'loss'), min(signal_timestamp)"
            " FROM signals WHERE interval = %s AND resolved_at IS NOT NULL",
            (interval,),
        ).fetchone()
        row = conn.execute(
            "SELECT horizon_bars FROM signals WHERE interval = %s"
            " ORDER BY signal_timestamp DESC LIMIT 1",
            (interval,),
        ).fetchone()
    return {
        "wins": wins,
        "losses": losses,
        "since": since.date() if since else None,
        "horizon_bars": row[0] if row else None,
    }


def get_unresolved_signals(limit: int = 500) -> list[dict]:
    """Pending signals, oldest first — the resolver's work queue."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT symbol, interval, signal_timestamp, model_version,"
            " horizon_bars, direction, probability FROM signals"
            " WHERE resolved_at IS NULL ORDER BY signal_timestamp LIMIT %s",
            (limit,),
        ).fetchall()
    return [
        {
            "symbol": symbol,
            "interval": interval,
            "signal_timestamp": ts,
            "model_version": version,
            "horizon_bars": horizon,
            "direction": direction,
            "probability": probability,
        }
        for symbol, interval, ts, version, horizon, direction, probability in rows
    ]


def get_open_calls(symbols: list[str]) -> list[dict]:
    """The newest still-unresolved signal for each of `symbols`, for the room's
    "the robot's open call" screens. One read, served by the partial index
    `idx_signals_unresolved (symbol, signal_timestamp) WHERE resolved_at IS NULL`;
    it never writes."""
    wanted = [symbol.upper() for symbol in symbols]
    if not wanted:
        return []
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (symbol) symbol, interval, signal_timestamp,"
            " horizon_bars, direction, probability FROM signals"
            " WHERE resolved_at IS NULL AND symbol = ANY(%s)"
            " ORDER BY symbol, signal_timestamp DESC",
            (wanted,),
        ).fetchall()
    return [
        {
            "symbol": symbol,
            "interval": interval,
            "signal_timestamp": ts,
            "horizon_bars": horizon,
            "direction": direction,
            "probability": probability,
        }
        for symbol, interval, ts, horizon, direction, probability in rows
    ]


def get_judged_calls(
    symbols: list[str], limit: int = 100, interval: str = "1m"
) -> list[dict]:
    """The newest `limit` judged signals of all `symbols` together, newest first, for
    the grid on the 3D room's record screen (R2). One read that never writes."""
    wanted = [symbol.upper() for symbol in symbols]
    if not wanted:
        return []
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT symbol, interval, signal_timestamp, horizon_bars, direction,"
            " outcome FROM signals WHERE symbol = ANY(%s) AND interval = %s"
            " AND resolved_at IS NOT NULL ORDER BY signal_timestamp DESC, symbol"
            " LIMIT %s",
            (wanted, interval, limit),
        ).fetchall()
    keys = ("symbol", "interval", "signal_timestamp", "horizon_bars", "direction",
            "outcome")
    return [dict(zip(keys, row, strict=True)) for row in rows]


def resolve_signal(
    symbol: str,
    interval: str,
    signal_timestamp: datetime,
    model_version: str,
    outcome: str,
) -> int:
    """The single sanctioned signals UPDATE (docs/world-memory.md): fill
    resolved_at/outcome exactly once — the resolved_at guard makes re-runs
    no-ops, so restarts can't double-resolve."""
    with get_pool().connection() as conn:
        cursor = conn.execute(
            "UPDATE signals SET resolved_at = now(), outcome = %s"
            " WHERE symbol = %s AND interval = %s AND signal_timestamp = %s"
            " AND model_version = %s AND resolved_at IS NULL",
            (outcome, symbol.upper(), interval, signal_timestamp, model_version),
        )
        return cursor.rowcount


def write_signals(signals: list[dict]) -> None:
    _write("signals", lambda: upsert_signals(signals))
