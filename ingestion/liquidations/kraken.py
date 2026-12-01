"""Kraken Futures: polled trade history, minute aggregates and the coverage rules
(C1; restructure P6).

Split from the old `ingestion/liquidations.py`. Pure: no network, no DB, no clock.
`CoverageTracker` sits here by design 4.7 although the Binance, OKX and Bybit sessions
use it too (it knows nothing about Kraken).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ingestion.liquidations.records import (
    KRAKEN,
    Liquidation,
    _liquidated_side,
)

KRAKEN_LIQUIDATION_TYPES = frozenset({"liquidation", "partial liquidation"})


@dataclass(frozen=True)
class KrakenTrade:
    """One row of Kraken's trade-history response, regardless of `type`.

    Kept separate from `Liquidation` because most rows are plain `fill`s we
    never store; this is only what `kraken_gap` needs to judge coverage.
    """

    symbol: str
    event_ts: datetime
    uid: str
    type: str
    side: str | None
    price: float
    size: float
    raw: dict = field(compare=False, hash=False)


def _kraken_ts(value: str) -> datetime:
    # "2026-10-05T15:48:56.419439Z" — fromisoformat wants "+00:00", not "Z".
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def parse_kraken_history(payload: dict, symbol: str) -> list[KrakenTrade]:
    """`GET /derivatives/api/v3/history` response → every row, parsed.

    A malformed row is dropped rather than failing the whole poll — one bad
    row must not blind the recorder to the 99 good ones next to it.
    """
    out: list[KrakenTrade] = []
    for row in payload.get("history") or []:
        try:
            out.append(
                KrakenTrade(
                    symbol=symbol,
                    event_ts=_kraken_ts(row["time"]),
                    uid=str(row["uid"]),
                    type=str(row.get("type") or ""),
                    side=(str(row["side"]) if row.get("side") else None),
                    price=float(row["price"]),
                    size=float(row["size"]),
                    raw=row,
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


@dataclass(frozen=True)
class KrakenContract:
    """What turns a Kraken size into a base-asset quantity (public/instruments).

    Kraken's "flexible_futures" product (PF_*) is linear and base-denominated:
    `contractSize` is in units of the underlying (1 for PF_XBTUSD/PF_ETHUSD —
    confirmed live 2026-10-05, `tests/fixtures/liquidations/kraken_instruments.json`),
    unlike the older PI_* inverse product where a contract is a fixed USD
    notional. The real trade-history fixture's sizes (0.0001-0.0011) are
    fractional BTC, consistent with base-denomination, not whole-USD contracts.
    """

    contract_size: float
    kind: str  # e.g. "flexible_futures"


def kraken_contracts(instruments_payload: dict) -> dict[str, KrakenContract]:
    """`GET /derivatives/api/v3/instruments` → symbol → contract."""
    out: dict[str, KrakenContract] = {}
    for row in instruments_payload.get("instruments") or []:
        try:
            out[str(row["symbol"])] = KrakenContract(
                contract_size=float(row["contractSize"]),
                kind=str(row.get("type") or ""),
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def kraken_liquidations(
    trades: list[KrakenTrade], contract: KrakenContract | None = None
) -> list[Liquidation]:
    """The subset worth storing: `type` is a (partial) liquidation.

    Side follows the same order-side convention as Binance/OKX (the forced
    order closing a long is a sell) since Kraken's docs don't say otherwise
    and the field is named identically; unverified against a real liquidated
    row, since none appeared in any sample pulled so far.

    `contract` resolves size units: PF_* contracts are base-denominated
    (see `KrakenContract`), so when it is known, `size_unit` is "base" and
    `qty_base`/`notional` are derived; unknown contract keeps the old,
    conservative "contracts"/None behaviour (same pattern as OKX's unknown
    contract case).
    """
    out: list[Liquidation] = []
    for t in trades:
        if t.type not in KRAKEN_LIQUIDATION_TYPES or t.side is None:
            continue
        side = _liquidated_side(t.side)
        if side is None or t.price <= 0 or t.size <= 0:
            continue
        if contract is not None:
            size_unit = "base"
            qty_base = t.size * contract.contract_size
            notional = qty_base * t.price
        else:
            size_unit = "contracts"
            qty_base = None
            notional = None
        out.append(
            Liquidation(
                venue=KRAKEN,
                symbol=t.symbol,
                event_ts=t.event_ts,
                side=side,
                price=t.price,
                size=t.size,
                size_unit=size_unit,
                qty_base=qty_base,
                notional=notional,
                source="rest",
                raw=t.raw,
                venue_trade_id=t.uid,
            )
        )
    return out


def kraken_new_trades(
    trades: list[KrakenTrade], last_ts: datetime | None
) -> list[KrakenTrade]:
    """Rows not yet forwarded: everything, the first poll; newer ones after."""
    if last_ts is None:
        return list(trades)
    return [t for t in trades if t.event_ts > last_ts]


def kraken_gap(trades: list[KrakenTrade], last_ts: datetime | None) -> bool:
    """True when this 100-row window can't reach back to the last poll.

    The response has no `since`/forward-paging parameter, so a busy market
    can push more than 100 trades between two polls; when that happens the
    oldest row this poll got back is already newer than the last trade the
    previous poll forwarded, and everything in between is permanently gone.
    """
    if not trades or last_ts is None:
        return False
    oldest = min(t.event_ts for t in trades)
    return oldest > last_ts


@dataclass(frozen=True)
class KrakenMinuteAgg:
    """One instrument-minute's worth of ALL trade prints, not just liquidations.

    Built so R3-b can later ask "was there real, tradeable size at the 1m
    candle's wick?" — a question the liquidation-flagged rows alone can't
    answer. `size_near_min`/`size_near_max` are the size of prints within
    `near_bps` of this aggregate's own min/max, which is exact for a minute
    whose trades all arrive in one poll and a conservative (never inflated)
    approximation when a busy minute's trades split across polls — see
    `aggregate_kraken_minutes`.
    """

    symbol: str
    minute: int  # epoch seconds, floor of the minute
    min_price: float
    max_price: float
    trade_count: int
    total_size: float
    size_near_min: float
    size_near_max: float
    liq_count: int
    liq_size: float


KRAKEN_WICK_NEAR_BPS = 2.0


def aggregate_kraken_minutes(
    trades: list[KrakenTrade], near_bps: float = KRAKEN_WICK_NEAR_BPS
) -> list[KrakenMinuteAgg]:
    """Group ALREADY-DEDUPED (by uid) trades into one row per (symbol, minute).

    Dedup is the caller's job (`ingestion/liquidation_recorder.py` tracks
    seen uids across polls) — this function is pure aggregation and would
    double-count a trade handed to it twice. `size_near_min`/`size_near_max`
    are computed against THIS CALL's own min/max: when a minute's trades
    split across two polls, a print near the eventual minute-low that isn't
    near *this poll's* low is undercounted here, and the Postgres upsert
    (storage/liquidation_store.py) sums the two calls' near-sizes rather than
    recomputing them against the merged min/max — a documented, conservative
    approximation, not an exact reconstruction.
    """
    groups: dict[tuple[str, int], list[KrakenTrade]] = {}
    for t in trades:
        key = (t.symbol, _floor_minute(t.event_ts.timestamp()))
        groups.setdefault(key, []).append(t)
    out: list[KrakenMinuteAgg] = []
    near_frac = near_bps / 10_000.0
    for (symbol, minute), rows in groups.items():
        lo = min(r.price for r in rows)
        hi = max(r.price for r in rows)
        total_size = sum(r.size for r in rows)
        near_min = sum(
            r.size for r in rows if lo > 0 and (r.price - lo) / lo <= near_frac
        )
        near_max = sum(
            r.size for r in rows if hi > 0 and (hi - r.price) / hi <= near_frac
        )
        liq_rows = [r for r in rows if r.type in KRAKEN_LIQUIDATION_TYPES]
        out.append(
            KrakenMinuteAgg(
                symbol=symbol,
                minute=minute,
                min_price=lo,
                max_price=hi,
                trade_count=len(rows),
                total_size=total_size,
                size_near_min=near_min,
                size_near_max=near_max,
                liq_count=len(liq_rows),
                liq_size=sum(r.size for r in liq_rows),
            )
        )
    return out


# A normal poll (every few seconds) never needs more than a couple of
# minutes' worth of coverage rows. This bounds the pathological case — a
# `last_ts` that is old for a reason other than a short-lived gap (a process
# that sat dead for days before restarting with stale state) — so one call
# can't emit an unbounded number of rows; the stretch older than the cap is
# left unclaimed (neither covered nor an explicit gap row), same as the
# "absence is the evidence" convention for the other venues.
KRAKEN_COVERAGE_MAX_MINUTES = 1440  # 1 day


def kraken_coverage_minutes(
    next_minute: int | None, trades: list[KrakenTrade], gap: bool
) -> tuple[list[tuple[int, bool, int]], int | None]:
    """Whole minutes this poll can vouch for, and the new claim cursor.

    `next_minute` is the symbol's first minute not yet claimed (epoch s,
    floored) — a cursor of its OWN, not derived from the last forwarded
    trade's timestamp. Deriving it as "the minute after `last_ts`" (KI-104)
    skipped the minute `last_ts` sat in: that minute was still open when the
    previous poll saw it, and the next poll started one minute later, so on
    a market that prints every minute NO minute was ever claimed — live, the
    only row in 2.5h was the one minute with zero trades.

    Returns `([(minute_epoch, covered, rows_received), ...], next_minute')`:
    one row per whole minute from `next_minute` up to (not including) the
    still-open minute holding this window's newest trade — it hasn't
    finished, matching `CoverageTracker`'s rule. `rows_received` counts the
    trades THIS poll's window holds in that minute (diagnostic only; it
    undercounts a minute whose start predates the window — earlier polls
    saw those trades).

    `covered` is False for the whole stretch when `kraken_gap` found one
    (conservative: the gap's exact extent is unknown). On a gap the lost
    trades lie between the previous `last_ts` and this window's oldest
    trade, which can fall INSIDE the still-open newest minute, so the false
    stretch runs through the oldest trade's minute and the cursor moves past
    it — that minute is written false now and never re-claimed as covered.

    The first poll for a symbol (`next_minute is None`) claims nothing: its
    window's newest minute may begin before the window does, so the cursor
    starts one minute after it.
    """
    if not trades:
        return [], next_minute
    newest_minute = _floor_minute(max(t.event_ts for t in trades).timestamp())
    if next_minute is None:
        return [], newest_minute + 60
    end_minute = newest_minute
    if gap:
        oldest_minute = _floor_minute(min(t.event_ts for t in trades).timestamp())
        end_minute = max(end_minute, oldest_minute + 60)
    start_minute = max(next_minute, end_minute - KRAKEN_COVERAGE_MAX_MINUTES * 60)
    if start_minute >= end_minute:
        return [], next_minute
    counts: dict[int, int] = {}
    for t in trades:
        m = _floor_minute(t.event_ts.timestamp())
        if start_minute <= m < end_minute:
            counts[m] = counts.get(m, 0) + 1
    covered = not gap
    out = []
    minute = start_minute
    while minute < end_minute:
        out.append((minute, covered, counts.get(minute, 0)))
        minute += 60
    return out, end_minute


def _floor_minute(t: float) -> int:
    return int(t // 60) * 60


class CoverageTracker:
    """Which whole minutes a connection was provably alive for.

    Feed it every liveness proof (`proof(t)`) and the receive time of every
    liquidation it delivered (`count(t)`); `confirmed()` hands back each newly
    proven minute exactly once as `(minute_start_epoch_s, rows_received)`.
    Counting by receive time, not exchange time, keeps the count a statement
    about this connection; the events table holds exchange time.

    A proof more than `max_silence_s` after the previous one breaks the chain:
    nothing between them is proven, so the unbroken stretch restarts at the
    new proof. `reset()` (a disconnect) does the same. Minutes are only ever
    confirmed whole — a stretch that begins at 12:00:07 proves 12:01 onward.
    """

    def __init__(self, max_silence_s: float = 30.0):
        self._max_silence = max_silence_s
        self._alive_since: float | None = None
        self._last_proof: float | None = None
        self._next_minute: int | None = None  # first minute not yet emitted
        self._counts: dict[int, int] = {}
        self._flowing = False

    def reset(self) -> None:
        self._flowing = False
        self._alive_since = None
        self._last_proof = None
        self._next_minute = None
        self._counts.clear()

    def proof(self, t: float) -> None:
        if self._last_proof is None or t - self._last_proof > self._max_silence:
            self._alive_since = t
            self._next_minute = _floor_minute(t) + 60 if t % 60 else int(t)
            self._counts.clear()
        self._last_proof = max(t, self._last_proof or t)

    @property
    def last_proof(self) -> float | None:
        return self._last_proof

    def data(self) -> None:
        """This connection's subscription has delivered a data frame."""
        self._flowing = True

    def count(self, t: float, n: int = 1) -> None:
        minute = _floor_minute(t)
        if self._next_minute is not None and minute >= self._next_minute:
            self._counts[minute] = self._counts.get(minute, 0) + n

    def confirmed(self) -> list[tuple[int, int]]:
        """Minutes that ended at or before the latest proof, oldest first."""
        if not self._flowing or self._next_minute is None or self._last_proof is None:
            return []
        out = []
        minute = self._next_minute
        while minute + 60 <= self._last_proof:
            out.append((minute, self._counts.pop(minute, 0)))
            minute += 60
        self._next_minute = minute
        return out
