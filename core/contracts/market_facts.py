"""Read-only lookups behind the room's market facts (Sprint 24 T35).

Two reads, no writes, both served by existing primary keys (measured on the
local Postgres, 2026-12-25: bars about 8 ms, wipe-outs about 5 ms):

* ``get_day_stats``: per coin, the last 24 hours of 1m bars folded to
  high/low/first open/last close/count, plus the daily range of the last 31
  COMPLETED days (the partial current day is left out).
* ``get_hour_wipeout``: forced-liquidation value and coverage for the 60
  completed minutes ending two minutes ago, per exchange.

They return raw numbers. Deciding what is trustworthy and how to word it is
`world/market_facts.py`, which needs no database.
"""

from datetime import datetime, timedelta

from core.db.pool import get_pool

DAILY_DAYS = 31
WIPEOUT_MINUTES = 60
WIPEOUT_STEP = 5                      # minutes of one bar of the hour's shape
WIPEOUT_LAG = timedelta(minutes=2)    # the newest minutes are not recorded yet

# The BTC and ETH contract of each exchange the recorder listens to, by that
# exchange's own symbol. Only these are summed: the Binance feed is the whole
# market and the others are not, so a fixed scope keeps exchanges comparable.
LIQ_SYMBOLS = {
    "binance": ("BTCUSDT", "ETHUSDT"),
    "okx": ("BTC-USDT-SWAP", "ETH-USDT-SWAP"),
    "bybit": ("BTCUSDT", "ETHUSDT"),
    "kraken": ("PF_XBTUSD", "PF_ETHUSD"),
}
_COVERAGE_VENUES = ("binance", "okx", "bybit")   # per-venue table; Kraken has its own


def _f(value) -> float | None:
    return None if value is None else float(value)


def get_day_stats(symbols: list[str], now: datetime) -> dict:
    wanted = [s.upper() for s in symbols]
    if not wanted:
        return {"bars": {}, "daily": {}}
    since = now - timedelta(hours=24)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    bars: dict = {}
    with get_pool().connection() as conn:
        agg = conn.execute(
            "SELECT symbol, max(high), min(low), count(*), min(bar_timestamp),"
            " max(bar_timestamp) FROM price_bars WHERE symbol = ANY(%s)"
            " AND interval = '1m' AND bar_timestamp >= %s GROUP BY symbol",
            (wanted, since)).fetchall()
        for symbol, high, low, count, first_ts, last_ts in agg:
            edge = conn.execute(
                "(SELECT open FROM price_bars WHERE symbol = %s AND interval = '1m'"
                " AND bar_timestamp >= %s ORDER BY bar_timestamp LIMIT 1)"
                " UNION ALL (SELECT close FROM price_bars WHERE symbol = %s"
                " AND interval = '1m' ORDER BY bar_timestamp DESC LIMIT 1)",
                (symbol, since, symbol, )).fetchall()
            if len(edge) != 2:
                continue
            bars[symbol] = {"high": _f(high), "low": _f(low), "count": count,
                            "first_ts": first_ts, "last_ts": last_ts,
                            "first_open": _f(edge[0][0]), "last_close": _f(edge[1][0])}
        days = conn.execute(
            "SELECT symbol, open, high, low FROM price_bars WHERE symbol = ANY(%s)"
            " AND interval = '1d' AND bar_timestamp >= %s AND bar_timestamp < %s",
            (wanted, midnight - timedelta(days=DAILY_DAYS), midnight)).fetchall()
    daily: dict = {}
    for symbol, open_, high, low in days:
        daily.setdefault(symbol, []).append(
            {"open": _f(open_), "high": _f(high), "low": _f(low)})
    return {"bars": bars, "daily": daily}


def get_hour_wipeout(now: datetime) -> dict:
    """``{"minutes", "venues": {venue: {covered, up_lost, down_lost, missing,
    steps}}}``.

    `covered` is how many of the window's minutes the recorder vouches for (for
    Kraken the lowest of its symbols). `up_lost` is the value of liquidated longs
    (bets on up), `down_lost` of liquidated shorts. `missing` counts rows with no
    value, which would make a sum an undercount. `steps` is both sides together in
    five-minute steps, oldest first."""
    end = now.replace(second=0, microsecond=0) - WIPEOUT_LAG
    start = end - timedelta(minutes=WIPEOUT_MINUTES)
    symbols = sorted({s for pair in LIQ_SYMBOLS.values() for s in pair})
    venues: dict = {}
    with get_pool().connection() as conn:
        for venue, covered in conn.execute(
                "SELECT venue, count(*) FROM liquidation_coverage"
                " WHERE venue = ANY(%s) AND minute >= %s AND minute < %s"
                " GROUP BY venue", (list(_COVERAGE_VENUES), start, end)):
            venues[venue] = {"covered": covered, "up_lost": 0.0, "down_lost": 0.0,
                             "missing": 0}
        per_symbol = dict(conn.execute(
            "SELECT symbol, count(*) FILTER (WHERE covered)"
            " FROM liquidation_coverage_kraken WHERE symbol = ANY(%s)"
            " AND minute >= %s AND minute < %s GROUP BY symbol",
            (list(LIQ_SYMBOLS["kraken"]), start, end)).fetchall())
        if all(s in per_symbol for s in LIQ_SYMBOLS["kraken"]):
            venues["kraken"] = {
                "covered": min(per_symbol[s] for s in LIQ_SYMBOLS["kraken"]),
                "up_lost": 0.0, "down_lost": 0.0, "missing": 0}
        rows = conn.execute(
            "SELECT venue, symbol, side,"
            " floor(extract(epoch FROM event_ts - %s) / %s)::int AS step,"
            " sum(notional),"
            " count(*) FILTER (WHERE notional IS NULL) FROM liquidations"
            " WHERE symbol = ANY(%s) AND event_ts >= %s AND event_ts < %s"
            " GROUP BY venue, symbol, side, step",
            (start, 60 * WIPEOUT_STEP, symbols, start, end)).fetchall()
    for venue in venues.values():
        venue["steps"] = [0.0] * (WIPEOUT_MINUTES // WIPEOUT_STEP)
    for venue, symbol, side, step, total, missing in rows:
        if venue in venues and symbol in LIQ_SYMBOLS.get(venue, ()):
            key = "up_lost" if side == "long" else "down_lost"
            venues[venue][key] += float(total or 0)
            venues[venue]["steps"][step] += float(total or 0)
            venues[venue]["missing"] += missing
    return {"minutes": WIPEOUT_MINUTES, "venues": venues}
