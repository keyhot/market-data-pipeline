"""Restructure P0: every production module imports, and importing touches nothing.

Design section 5 ("The boundary check", item 8): a second test imports every module
with `importlib.import_module`. Every phase of the restructure moves files, so this is
the check that no import path was broken, including the thin shims at the old script
paths. "Production" here is every tracked .py outside tests/: the domains and apps,
`model/`, `tools/` and `scripts/` (the shims live there).

It runs in a fresh interpreter, not in the pytest process: first imports there would
change module state the rest of the suite relies on (patched names, env read at
import), and the child can carry its own offline guard. The child:
  * runs with DATABASE_URL pointing at a closed port and MDP_TEST_DATABASE_URL unset
    (KI-106: an unset DATABASE_URL falls back to the live Postgres on localhost:5432);
  * refuses any socket connect or DNS lookup, and any psycopg / psycopg_pool connect
    (libpq connects in C, below Python's socket module, so it is patched where Python
    calls it), recording each refusal even when the importing module swallows it;
  * reports, per module, the exception its import raised.
The test fails on a module that does not import and on any refused attempt.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

from test_import_boundaries import REPO_ROOT, module_name, tracked_py_files

DEAD_DATABASE_URL = "postgresql://nobody:x@127.0.0.1:1/none"

CHILD = r"""
import importlib, json, socket, sys

root, names = sys.argv[1], json.loads(sys.argv[2])
sys.path.insert(0, root)
attempts = []


def refuse(what, original=None):
    def refused(*args, **kwargs):
        attempts.append(what)
        raise RuntimeError("import touched the network or the database: " + what)
    return refused


for attr in ("connect", "connect_ex", "sendto"):
    setattr(socket.socket, attr, refuse("socket." + attr))
for attr in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex"):
    setattr(socket, attr, refuse("socket." + attr))
try:
    import psycopg
    for cls in (psycopg.Connection, psycopg.AsyncConnection):
        setattr(cls, "connect", classmethod(refuse(cls.__name__ + ".connect")))
    psycopg.connect = refuse("psycopg.connect")
except ImportError:
    pass
try:
    import psycopg_pool
    for cls in (psycopg_pool.ConnectionPool, psycopg_pool.AsyncConnectionPool):
        cls.open = refuse(cls.__name__ + ".open")
        original_init = cls.__init__
        def guarded(self, *a, _orig=original_init, _name=cls.__name__, **k):
            if k.get("open", True):
                refuse(_name + "(open=True)")()
            _orig(self, *a, **k)
        cls.__init__ = guarded
except ImportError:
    pass

failures = {}
for name in names:
    try:
        importlib.import_module(name)
    except BaseException as exc:  # SystemExit from a script counts too
        failures[name] = f"{type(exc).__name__}: {exc}"[:300]
print("RESULT " + json.dumps({"failures": failures, "attempts": attempts}))
"""


# Scripts that do work at import time and so cannot be imported on a clean checkout.
NOT_IMPORTABLE = {
    "scripts.funding_plumbing": "reads untracked model/artifacts/funding_*.csv",
}


def production_modules() -> list[str]:
    names = [
        module_name(path)
        for path in tracked_py_files()
        if not path.startswith("tests/") and not path.endswith("/__main__.py")
    ]
    assert set(NOT_IMPORTABLE) <= set(names), "NOT_IMPORTABLE names a module that moved"
    return [name for name in names if name not in NOT_IMPORTABLE]


def test_every_production_module_imports_without_touching_network_or_database():
    env = dict(os.environ)
    env.pop("MDP_TEST_DATABASE_URL", None)
    env["DATABASE_URL"] = DEAD_DATABASE_URL
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    names = production_modules()
    assert len(names) > 150, f"module list looks wrong ({len(names)})"
    done = subprocess.run(
        [sys.executable, "-c", CHILD, str(REPO_ROOT), json.dumps(names)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, f"the import child died (rc {done.returncode}): {done.stderr[-2000:]}"
    result = json.loads(line[len("RESULT ") :])
    assert not result["failures"], f"modules that do not import: {result['failures']}"
    assert not result["attempts"], f"imports that reached out: {result['attempts']}"
