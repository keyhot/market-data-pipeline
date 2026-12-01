"""The in-process scheduler worker (restructure P9, V1 V2 V3).

What `api.shared` (the eager `SchedulerService()`) and `api.main`'s lifespan (the
two env checks, the WS ingester task) did, behind four functions. The same env
checks run in the same order: `start_worker` starts the scheduler under
SCHEDULER_ENABLED, then the Binance WS ingester under WS_INGEST_ENABLED;
`stop_worker` cancels and awaits the ingester, then shuts the scheduler down.
The api container runs both flags off and the scheduler container both on
(docker-compose.yml:80-81); both run `uvicorn api.main:app`.

The SchedulerService is built on first use instead of at import. Building it
starts nothing (no thread, no I/O), so `worker_status()` on a worker that never
started returns the same dict as before: enabled, running=False,
interval_seconds=None, jobs={}.
"""

import asyncio
import threading

from core.watchlist import load_watchlist
from ingestion.public import (
    BinanceKlineIngester,
    crypto_watchlist_symbols,
    ws_ingest_enabled,
)
from scheduler.service import SchedulerService, scheduler_enabled

_service: SchedulerService | None = None
_service_lock = threading.Lock()
_ws_task: asyncio.Task | None = None


def get_service() -> SchedulerService:
    """The process-wide SchedulerService, built on first use."""
    global _service
    with _service_lock:
        if _service is None:
            _service = SchedulerService()
        return _service


def start_worker() -> None:
    """Start the scheduler and the WS ingester under their env flags.

    Call it from the running event loop (the app lifespan): the ingester runs as
    a task on that loop.
    """
    global _ws_task
    if scheduler_enabled():
        get_service().start()
    if ws_ingest_enabled():
        symbols = crypto_watchlist_symbols(load_watchlist())
        if symbols:
            ingester = BinanceKlineIngester(symbols)
            _ws_task = asyncio.create_task(ingester.run())


async def stop_worker() -> None:
    """Cancel the ingester and wait for it, then shut the scheduler down."""
    global _ws_task
    task, _ws_task = _ws_task, None
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    get_service().shutdown()


def worker_status() -> dict:
    """What `/health` and `/metrics` report as `scheduler`."""
    return get_service().status()
