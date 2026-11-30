"""Binance, OKX and Bybit frames parsed into `Liquidation` (C1; restructure P6).

Split from the old `ingestion/liquidations.py`. Pure: no network, no DB, no clock.
Kraken has no push feed; its polled history is in `kraken.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ingestion.liquidations.records import (
    BINANCE,
    BYBIT,
    LONG,
    OKX,
    SHORT,
    Liquidation,
    _liquidated_side,
    _ms,
)


def parse_binance(message: str | bytes) -> list[Liquidation]:
    """A `forceOrder` frame → at most one liquidation.

    Uses the *filled* quantity (`z`) at the *average* fill price (`ap`): the
    order price `p` is the bankruptcy-side limit, not where it traded. A frame
    that isn't a force order (or is malformed) yields nothing.
    """
    try:
        payload = json.loads(message)
    except (ValueError, TypeError):
        return []
    if not isinstance(payload, dict):
        return []
    # Combined-stream frames wrap the event in {"stream":..., "data":...}.
    event = payload.get("data", payload)
    if not isinstance(event, dict) or event.get("e") != "forceOrder":
        return []
    order = event.get("o") or {}
    try:
        side = _liquidated_side(str(order["S"]))
        size = float(order["z"])
        price = float(order["ap"])
        ts = _ms(order["T"])
        symbol = str(order["s"]).upper()
    except (KeyError, TypeError, ValueError):
        return []
    if side is None or size <= 0 or price <= 0:
        return []
    return [
        Liquidation(
            venue=BINANCE,
            symbol=symbol,
            event_ts=ts,
            side=side,
            price=price,
            size=size,
            size_unit="base",
            qty_base=size,
            notional=size * price,
            source="ws",
            raw=event,
        )
    ]


@dataclass(frozen=True)
class OkxContract:
    """What turns an OKX contract count into a quantity (public/instruments)."""

    ct_val: float
    ct_mult: float
    ct_type: str  # "linear" (ctVal in base) | "inverse" (ctVal in quote)


def okx_contracts(instruments_payload: dict) -> dict[str, OkxContract]:
    """`GET /api/v5/public/instruments?instType=SWAP` → instId → contract."""
    out: dict[str, OkxContract] = {}
    for row in instruments_payload.get("data") or []:
        try:
            out[str(row["instId"])] = OkxContract(
                ct_val=float(row["ctVal"]),
                ct_mult=float(row.get("ctMult") or 1),
                ct_type=str(row.get("ctType") or ""),
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _okx_quantities(
    contract: OkxContract | None, size: float, price: float
) -> tuple[float | None, float | None]:
    if contract is None:
        return None, None
    units = size * contract.ct_val * contract.ct_mult
    if contract.ct_type == "linear":
        return units, units * price
    if contract.ct_type == "inverse":
        return units / price, units
    return None, None


def parse_okx_data(
    data: list, contracts: dict[str, OkxContract], source: str
) -> list[Liquidation]:
    """The `data` array shared by the WS push and the REST response."""
    out: list[Liquidation] = []
    for group in data or []:
        if not isinstance(group, dict) or group.get("instType") != "SWAP":
            continue
        inst_id = str(group.get("instId") or "")
        if not inst_id:
            continue
        for detail in group.get("details") or []:
            try:
                side = _liquidated_side(str(detail["side"]))
                size = float(detail["sz"])
                price = float(detail["bkPx"])
                ts = _ms(detail["ts"])
            except (KeyError, TypeError, ValueError):
                continue
            if side is None or size <= 0 or price <= 0:
                continue
            qty_base, notional = _okx_quantities(contracts.get(inst_id), size, price)
            raw = {k: v for k, v in group.items() if k != "details"}
            raw["detail"] = detail
            out.append(
                Liquidation(
                    venue=OKX,
                    symbol=inst_id,
                    event_ts=ts,
                    side=side,
                    price=price,
                    size=size,
                    size_unit="contracts",
                    qty_base=qty_base,
                    notional=notional,
                    source=source,
                    raw=raw,
                )
            )
    return out


def parse_okx(
    message: str | bytes, contracts: dict[str, OkxContract]
) -> tuple[str, list[Liquidation]]:
    """An OKX public-WS frame → (kind, liquidations).

    kind is "pong" (the reply to our text `ping`), "subscribed" (the server
    accepted the subscription), "event" (other acks), "error" (a refused
    request), "data" (a liquidation push) or "other".
    Every kind but "error" is a liveness proof; only "data" carries rows.
    "pong" is not JSON, so it must be matched before parsing — treating it as
    a parse failure would log noise every 10s.
    """
    text = message.decode() if isinstance(message, bytes) else message
    if text == "pong":
        return "pong", []
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        return "other", []
    if not isinstance(payload, dict):
        return "other", []
    if "event" in payload:
        # A refused subscription is a live socket carrying nothing: the runner
        # must reconnect, not count the minutes it spends there as covered.
        if payload["event"] == "error":
            return "error", []
        return ("subscribed" if payload["event"] == "subscribe" else "event"), []
    if (payload.get("arg") or {}).get("channel") != "liquidation-orders":
        return "other", []
    return "data", parse_okx_data(payload.get("data") or [], contracts, "ws")


def parse_bybit(message: str | bytes) -> tuple[str, list[Liquidation]]:
    """A Bybit v5 public-linear frame → (kind, liquidations).

    kind: "pong", "subscribed", "error" (a refused op), "data" or "other".
    `S` is the POSITION side (Buy = a long was liquidated), the reverse of
    the order-side convention the other venues use. `p` is the bankruptcy
    price, not a fill price, so `notional` here is size × bankruptcy price.
    """
    try:
        payload = json.loads(message)
    except (ValueError, TypeError):
        return "other", []
    if not isinstance(payload, dict):
        return "other", []
    if "op" in payload:
        if not payload.get("success", False):
            return "error", []
        if payload["op"] == "subscribe":
            return "subscribed", []
        if payload["op"] == "ping" or payload.get("ret_msg") == "pong":
            return "pong", []
        return "other", []
    if not str(payload.get("topic", "")).startswith("allLiquidation."):
        return "other", []
    out: list[Liquidation] = []
    for item in payload.get("data") or []:
        try:
            position = str(item["S"]).strip().lower()
            size = float(item["v"])
            price = float(item["p"])
            ts = _ms(item["T"])
            symbol = str(item["s"]).upper()
        except (KeyError, TypeError, ValueError):
            continue
        side = {"buy": LONG, "sell": SHORT}.get(position)
        if side is None or size <= 0 or price <= 0:
            continue
        out.append(
            Liquidation(
                venue=BYBIT,
                symbol=symbol,
                event_ts=ts,
                side=side,
                price=price,
                size=size,
                size_unit="base",
                qty_base=size,
                notional=size * price,
                source="ws",
                raw=item,
            )
        )
    return "data", out
