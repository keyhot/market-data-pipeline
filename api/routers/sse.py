"""Server-Sent Events: new bars and new world events, by polling Postgres
(#44, moved from `api/main.py`)."""

import asyncio
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from api.shared import _validated_symbol
from core.contracts.market import BAR_INTERVAL, get_price_bars
from core.contracts.world_events import get_world_events
from world.public import stage_event

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/stream/bars/{ticker_symbol}")
async def stream_bars(
    ticker_symbol: str,
    interval: str = BAR_INTERVAL,
    poll_seconds: float = Query(3.0, ge=0.5, le=60.0),
):
    """Server-Sent Events: emits each bar stored after the client connected.
    Polls Postgres — works across containers, and EventSource auto-reconnects."""
    symbol = _validated_symbol(ticker_symbol)
    return StreamingResponse(
        _bar_event_stream(symbol, interval, poll_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def _bar_event_stream(symbol: str, interval: str, poll_seconds: float):
    last_ts: str | None = None
    while True:
        try:
            stored = await asyncio.to_thread(get_price_bars, symbol, interval, 10)
        except Exception:
            stored = []  # transient DB failure: keep the stream alive
        if stored:
            if last_ts is None:
                # Bars from before the connect; the page fetched those via /bars.
                last_ts = stored[-1]["timestamp"]
            else:
                for bar in stored:
                    if bar["timestamp"] > last_ts:
                        last_ts = bar["timestamp"]
                        yield f"data: {json.dumps(bar)}\n\n"
        yield ": keepalive\n\n"
        await asyncio.sleep(poll_seconds)


@router.get("/stream/world/events")
async def stream_world_events(
    poll_seconds: float = Query(3.0, ge=0.5, le=60.0),
    room: bool = False,
):
    """SSE: emits world events stored after the client connected. `?room=1` puts the
    3D room's words on them; everybody else gets them as they were stored."""
    return StreamingResponse(
        _world_event_stream(poll_seconds, room),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def _world_event_stream(poll_seconds: float, room: bool = False):
    last_id: int | None = None
    while True:
        try:
            stored = await asyncio.to_thread(get_world_events, 20)
        except Exception:
            stored = []  # transient DB failure: keep the stream alive
        if stored:
            newest_first = stored  # reader returns newest first
            if last_id is None:
                # Events from before the connect; the page fetched those
                # via /world/events. The window is newest by occurred_at, not
                # by id (back-dated rows get a higher id but sort lower), so
                # the watermark is the highest id in it, not row 0's.
                last_id = max(e["id"] for e in newest_first)
            else:
                fresh = [e for e in newest_first if e["id"] > last_id]
                for event in reversed(fresh):  # emit oldest first
                    last_id = max(last_id, event["id"])
                    told = _staged(event) if room else event
                    yield f"data: {json.dumps(told, default=str)}\n\n"
        yield ": keepalive\n\n"
        await asyncio.sleep(poll_seconds)


def _staged(event: dict) -> dict:
    """The event with the 3D room's words on it (S24 T33). Enrichment: a failure
    costs those words, never the event."""
    try:
        return stage_event(event, now=datetime.now(timezone.utc))
    except Exception:
        logger.warning("Could not word an event for the room", exc_info=True)
        return event
