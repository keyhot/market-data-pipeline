"""The liquidation record and the venue and side names (C1; restructure P6).

Split from the old `ingestion/liquidations.py`; the package docstring
(`ingestion/liquidations/__init__.py`) says why the feeds are shaped this way.
Pure: no network, no DB, no clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

BINANCE = "binance"
OKX = "okx"
BYBIT = "bybit"
KRAKEN = "kraken"

# The side of the POSITION that was liquidated. On Binance and OKX the frame
# carries the forced ORDER's side: a long is closed by a sell. Bybit's
# `allLiquidation` carries the POSITION's side instead ("When you receive a
# Buy update, this means that a long position has been liquidated" — Bybit v5
# docs), so the same word means the opposite there. See parse_bybit.
LONG = "long"
SHORT = "short"


@dataclass(frozen=True)
class Liquidation:
    venue: str
    symbol: str  # venue-native: BTCUSDT on Binance, BTC-USDT-SWAP on OKX
    event_ts: datetime
    side: str  # LONG | SHORT — the position that was closed out
    price: float
    size: float  # venue-native units (see size_unit)
    size_unit: str  # "base" | "contracts"
    qty_base: float | None  # base-asset quantity, when it can be derived
    notional: float | None  # quote-currency value, when it can be derived
    source: str  # "ws" | "rest"
    raw: dict = field(compare=False, hash=False)
    # Kraken's own trade uid (NULL for the other venues): the one field they
    # hand back that is actually stable across polls, unlike their `trade_id`
    # (see parse_kraken_history) — the idempotency key for storage.
    venue_trade_id: str | None = None


def _ms(value) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)


def _liquidated_side(order_side: str) -> str | None:
    side = order_side.strip().lower()
    if side == "sell":
        return LONG
    if side == "buy":
        return SHORT
    return None
