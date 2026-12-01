"""Restructure P9: scheduler/worker.py, the lazy singleton behind scheduler.public.

The start/stop order of the whole app lifespan is pinned in
tests/api/test_process_start_order.py (recorded before P9); these are the unit
facts: lazy construction, the same env checks, idempotent stop, and the status dict."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scheduler import public, worker
from scheduler.service import SchedulerService

REPO_ROOT = Path(__file__).resolve().parents[2]
DEAD_DATABASE_URL = "postgresql://nobody:x@127.0.0.1:1/none"

# A fresh interpreter, as tests/api/test_process_start_order.py runs its cases:
# every socket and psycopg connect is refused and recorded before the import.
LAZY_CHILD = r"""
import json, socket, sys

sys.path.insert(0, sys.argv[1])
attempts = []


def refuse(what):
    def refused(*args, **kwargs):
        attempts.append(what)
        raise RuntimeError("touched the network or the database: " + what)
    return refused


for attr in ("connect", "connect_ex", "sendto"):
    setattr(socket.socket, attr, refuse("socket." + attr))
for attr in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex"):
    setattr(socket, attr, refuse("socket." + attr))
import psycopg
for cls in (psycopg.Connection, psycopg.AsyncConnection):
    setattr(cls, "connect", classmethod(refuse(cls.__name__ + ".connect")))
psycopg.connect = refuse("psycopg.connect")
import psycopg_pool
for cls in (psycopg_pool.ConnectionPool, psycopg_pool.AsyncConnectionPool):
    cls.open = refuse(cls.__name__ + ".open")
    original_init = cls.__init__

    def guarded(self, *a, _orig=original_init, _name=cls.__name__, **k):
        if k.get("open", True):
            refuse(_name + "(open=True)")()
        _orig(self, *a, **k)

    cls.__init__ = guarded

import scheduler.worker as w

print("RESULT " + json.dumps({
    "service_is_none": w._service is None,
    "file": w.__file__,
    "attempts": attempts,
}))
"""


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
    # The autouse fixture resets worker._service, so the state of this process
    # says nothing about import time: look in a fresh interpreter.
    env = dict(os.environ)
    env.pop("MDP_TEST_DATABASE_URL", None)
    env["DATABASE_URL"] = DEAD_DATABASE_URL
    env["POSTGRES_WRITE_ENABLED"] = "0"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    done = subprocess.run(
        [sys.executable, "-c", LAZY_CHILD, str(REPO_ROOT)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    died = f"the child died (rc {done.returncode}): {done.stderr[-3000:]}"
    assert done.returncode == 0, died
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, f"the child printed no result: {done.stderr[-3000:]}"
    result = json.loads(line[len("RESULT ") :])
    assert result["attempts"] == [], f"the child reached out: {result['attempts']}"
    assert Path(result["file"]).resolve() == REPO_ROOT / "scheduler" / "worker.py"
    assert result["service_is_none"] is True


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
