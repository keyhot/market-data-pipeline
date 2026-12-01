"""Restructure P9: the process start order and the /health payload do not change.

`api.main`'s lifespan starts the scheduler (SCHEDULER_ENABLED) and the Binance WS
ingester (WS_INGEST_ENABLED) and stops them in the reverse order; the api container
runs it with both flags off, the scheduler container with both on (compose, lines
80-81). P9 moves that code behind `scheduler.public.start_worker / stop_worker /
worker_status` and builds the SchedulerService lazily, so these tests pin what must
not move:

  * the order of the start and stop calls for each of the 4 flag combinations;
  * the key and value-type shape of `/health` data.scheduler, .postgres, .renderer,
    .world, .world_unavailable_reason and of `/metrics` data.scheduler, which the
    watchdog, ops alerting and the rebuild runbook read.

`snapshots/process_start_order.json` was recorded at 29a23a2 (before P9, the eager
`api.shared.scheduler_service`) with the same code that is here, and is not
regenerated: the tests are layout-neutral. They patch what both layouts share (the
`SchedulerService` and `BinanceKlineIngester` CLASS attributes,
`api.main._run_ledger_check`,
`scheduler.service.BackgroundScheduler`, the env flags), never a name that P9 moves.
Each case runs in a fresh interpreter (the singleton and the module state are per
process), with DATABASE_URL on a closed port, MDP_TEST_DATABASE_URL unset and every
socket and psycopg connect refused and recorded.

`python tests/api/test_process_start_order.py` prints the current recording.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).parent / "snapshots" / "process_start_order.json"
DEAD_DATABASE_URL = "postgresql://nobody:x@127.0.0.1:1/none"

CHILD = r"""
import asyncio, gc, json, socket, sys, threading
from unittest.mock import patch

root, mode, scheduler_flag, ws_flag = sys.argv[1:5]
sys.path.insert(0, root)
import os
os.environ["SCHEDULER_ENABLED"] = scheduler_flag
os.environ["WS_INGEST_ENABLED"] = ws_flag
os.environ["POSTGRES_WRITE_ENABLED"] = "0"  # as tests/conftest.py: no database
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

import api.main as m
import scheduler.service as ss
import ingestion.binance_ws as bw

out = {"mode": mode}
if mode == "imports":
    instances = [o for o in gc.get_objects() if isinstance(o, ss.SchedulerService)]
    out["scheduler_instances_after_import"] = len(instances)
    out["modules"] = {
        n: n in sys.modules
        for n in ("scheduler.service", "scheduler.worker", "scheduler.public",
                  "ingestion.binance_ws", "ingestion.public")
    }
elif mode == "order":
    events, ledger = [], []
    ss.SchedulerService.start = lambda self: events.append("scheduler.start")
    ss.SchedulerService.shutdown = lambda self: events.append("scheduler.shutdown")
    bw.BinanceKlineIngester.__init__ = (
        lambda self, symbols, *a, **k: events.append(["ingester.init", list(symbols)])
    )

    async def fake_run(self):
        events.append("ingester.run")
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("ingester.cancelled")
            raise

    bw.BinanceKlineIngester.run = fake_run
    ready = threading.Event()
    m._run_ledger_check = lambda: (ledger.append(1), ready.set())

    async def drive():
        async with m.lifespan(m.app):
            await asyncio.sleep(0.05)
            events.append("serving")

    asyncio.run(drive())
    out["events"] = events
    out["ledger_checks"] = len(ledger) if ready.wait(5) else 0
elif mode == "shape":
    from fastapi.testclient import TestClient
    from datetime import datetime, timedelta, timezone

    class FakeBackgroundScheduler:
        running = False
        def add_executor(self, *a, **k): pass
        def add_job(self, *a, **k): pass
        def start(self): self.running = True
        def shutdown(self, wait=True): self.running = False

    def shape(value):
        if isinstance(value, dict):
            return {k: shape(v) for k, v in sorted(value.items())}
        if isinstance(value, list):
            kinds = {json.dumps(shape(v), sort_keys=True) for v in value}
            return ["list", sorted(kinds)]
        return type(value).__name__

    keys = ("scheduler", "postgres", "renderer", "world", "world_unavailable_reason")
    m._run_ledger_check = lambda: None
    now = datetime.now(timezone.utc)
    ops = "api.routers.ops."
    UP = {"enabled": True, "connected": True}
    DOWN = {"enabled": True, "connected": False}
    ages = (now - timedelta(minutes=3), now - timedelta(minutes=1))
    with patch.object(ss, "BackgroundScheduler", FakeBackgroundScheduler):
        with TestClient(m.app) as client:
            with patch(ops + "postgres_readable", return_value=False):
                idle = client.get("/health").json()["data"]
                metrics = client.get("/metrics").json()["data"]
            with patch(ops + "postgres_status", return_value=UP), \
                 patch(ops + "postgres_readable", return_value=True), \
                 patch(ops + "world_liveness_times",
                       return_value=ages):
                live = client.get("/health").json()["data"]
            with patch(ops + "postgres_status", return_value=DOWN), \
                 patch(ops + "postgres_readable", return_value=False):
                down = client.get("/health").json()["data"]
    out["health_keys"] = sorted(idle)
    out["health_postgres_off"] = {k: shape(idle[k]) for k in keys}
    out["health_postgres_up"] = {k: shape(live[k]) for k in keys}
    out["health_postgres_down"] = {k: shape(down[k]) for k in keys}
    out["scheduler_values_idle"] = {
        k: (v if k != "jobs" else sorted(v)) for k, v in idle["scheduler"].items()
    }
    out["metrics_scheduler"] = shape(metrics["scheduler"])
    out["metrics_keys"] = sorted(metrics)
out["attempts"] = attempts
print("RESULT " + json.dumps(out, sort_keys=True))
"""


def run_child(mode: str, scheduler: bool, ws: bool) -> dict:
    env = dict(os.environ)
    env.pop("MDP_TEST_DATABASE_URL", None)
    env["DATABASE_URL"] = DEAD_DATABASE_URL
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(REPO_ROOT),
            mode,
            "true" if scheduler else "false",
            "true" if ws else "false",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, f"the child died (rc {done.returncode}): {done.stderr[-3000:]}"
    result = json.loads(line[len("RESULT ") :])
    assert result["attempts"] == [], f"the child reached out: {result['attempts']}"
    return result


def record() -> dict:
    order = {
        f"scheduler={s} ws={w}": run_child("order", s, w)
        for s in (False, True)
        for w in (False, True)
    }
    shapes = {f"scheduler={s}": run_child("shape", s, False) for s in (False, True)}
    return {
        "order": {
            k: {"events": v["events"], "ledger_checks": v["ledger_checks"]}
            for k, v in order.items()
        },
        "shape": {
            k: {kk: vv for kk, vv in v.items() if kk not in ("mode", "attempts")}
            for k, v in shapes.items()
        },
    }


def _snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("scheduler", [False, True])
@pytest.mark.parametrize("ws", [False, True])
def test_lifespan_starts_and_stops_in_the_recorded_order(scheduler, ws):
    key = f"scheduler={scheduler} ws={ws}"
    got = run_child("order", scheduler, ws)
    want = _snapshot()["order"][key]
    assert got["events"] == want["events"]
    assert got["ledger_checks"] == want["ledger_checks"] == 1


@pytest.mark.parametrize("scheduler", [False, True])
def test_health_and_metrics_keep_their_key_and_type_shape(scheduler):
    got = run_child("shape", scheduler, False)
    want = _snapshot()["shape"][f"scheduler={scheduler}"]
    for key, value in want.items():
        assert got[key] == value, key


def test_the_api_container_builds_no_scheduler_service_at_startup():
    """P9 (V1): `api.shared` built a SchedulerService at import in every process
    (at 29a23a2: 1 instance after `import api.main`). Now it is built on first use:
    none after import. `ingestion.binance_ws` still loads, as before (the market
    router imports ingestion.public, and the worker imports it)."""
    got = run_child("imports", False, False)
    assert got["scheduler_instances_after_import"] == 0
    assert got["modules"]["scheduler.service"] is True
    assert got["modules"]["ingestion.binance_ws"] is True
    assert got["modules"]["scheduler.worker"] is True


def test_the_recorded_order_has_the_expected_content():
    """A guard on the snapshot itself: it must say what the design says."""
    order = _snapshot()["order"]
    assert order["scheduler=False ws=False"]["events"][0] == "serving"
    both = order["scheduler=True ws=True"]["events"]
    assert both[0] == "scheduler.start"
    assert both[1][0] == "ingester.init" and both[1][1], "the crypto symbols"
    assert both[2:] == [
        "ingester.run",
        "serving",
        "ingester.cancelled",
        "scheduler.shutdown",
    ]


if __name__ == "__main__":
    print(json.dumps(record(), indent=2, sort_keys=True))
