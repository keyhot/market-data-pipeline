"""Restructure P9: scheduler/worker.py, the lazy singleton behind scheduler.public.

The start/stop order of the whole app lifespan is pinned in
tests/api/test_process_start_order.py (recorded before P9); these are the unit
facts: lazy construction, the same env checks, idempotent stop, and the status dict."""

import asyncio

import pytest

from scheduler import public, worker
from scheduler.service import SchedulerService


@pytest.fixture(autouse=True)
def fresh_worker(monkeypatch):
    monkeypatch.setattr(worker, "_service", None)
    monkeypatch.setattr(worker, "_ws_task", None)
    monkeypatch.delenv("SCHEDULER_ENABLED", raising=False)
    monkeypatch.delenv("WS_INGEST_ENABLED", raising=False)


def test_the_service_is_built_on_first_use_and_only_once():
    assert worker._service is None
    first = worker.get_service()
    assert isinstance(first, SchedulerService)
    assert worker.get_service() is first


def test_importing_the_worker_builds_no_service():
    assert worker._service is None


def test_status_of_a_worker_that_never_started_is_the_old_idle_dict(monkeypatch):
    assert worker.worker_status() == {
        "enabled": False,
        "running": False,
        "interval_seconds": None,
        "jobs": {},
    }
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    assert worker.worker_status()["enabled"] is True
    assert worker.worker_status() == SchedulerService().status()


def test_start_worker_with_both_flags_off_starts_nothing(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("must not start")

    monkeypatch.setattr(SchedulerService, "start", boom)
    monkeypatch.setattr(worker, "BinanceKlineIngester", boom)
    worker.start_worker()
    assert worker._service is None and worker._ws_task is None


def test_start_worker_starts_the_scheduler_then_the_ingester(monkeypatch):
    calls = []
    monkeypatch.setenv("SCHEDULER_ENABLED", "1")
    monkeypatch.setenv("WS_INGEST_ENABLED", "1")
    monkeypatch.setattr(SchedulerService, "start", lambda self: calls.append("start"))
    monkeypatch.setattr(
        SchedulerService, "shutdown", lambda self: calls.append("shutdown")
    )

    class Ingester:
        def __init__(self, symbols):
            calls.append(("init", list(symbols)))

        async def run(self):
            calls.append("run")
            await asyncio.Event().wait()

    monkeypatch.setattr(worker, "BinanceKlineIngester", Ingester)
    monkeypatch.setattr(worker, "crypto_watchlist_symbols", lambda wl: ["BTCUSDT"])

    async def drive():
        worker.start_worker()
        await asyncio.sleep(0)
        await worker.stop_worker()
        await worker.stop_worker()  # a second stop is a no-op for the ingester

    asyncio.run(drive())
    assert calls == ["start", ("init", ["BTCUSDT"]), "run", "shutdown", "shutdown"]
    assert worker._ws_task is None


def test_start_worker_skips_the_ingester_when_there_are_no_crypto_symbols(monkeypatch):
    monkeypatch.setenv("WS_INGEST_ENABLED", "1")
    monkeypatch.setattr(worker, "crypto_watchlist_symbols", lambda wl: [])
    worker.start_worker()
    assert worker._ws_task is None


def test_the_public_module_exports_the_worker_functions_themselves():
    assert public.start_worker is worker.start_worker
    assert public.stop_worker is worker.stop_worker
    assert public.worker_status is worker.worker_status
    from scheduler.service import scheduler_enabled

    assert public.scheduler_enabled is scheduler_enabled
