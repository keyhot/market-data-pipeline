"""Restructure P0: the import-boundary guard (stdlib ast + pathlib, no new dependency).

Design: vault `Market Data Pipeline/Drafts/Restructure - design (2026-11-29).md`,
section 5 ("Boundaries") and the owner decision 7 (stdlib AST test, not import-linter).

What it does:
  1. `git ls-files '*.py'`, `ast.parse` each file, collect every Import/ImportFrom at
     any depth (module level, function level, TYPE_CHECKING), resolving relative
     imports and the bare sibling imports that scripts/ uses through sys.path.
  2. Map each file to a group by path (GROUP_BY_PREFIX; the P0 layout still has the
     old directories, which map to the group they join: config/ + schemas/ -> core;
     after P3 director/ and broadcast/ hold only the one-file shim of the live unit
     path and still count as stream). A file with no group fails.
  3. Rule A: core imports nothing internal.
     Rule B: a cross-group import must go in an allowed direction (ALLOWED_DIRECTIONS)
     and must target `<group>.public` (or any `core.*`).
     Rule D: only scripts imports scripts.*, only tools imports tools.*, nothing but
     tests imports tests.*.
     Rule E: a domain never imports its own `public.py`.
     (Rule C, no group-level cycle: ALLOWED_DIRECTIONS must be a DAG, so a clean tree
     cannot cycle; a test pins it.  Rule F, the liquidations `__init__` re-export
     limit, is pinned from P6 on by `rule_f_offenders`: `ingestion/liquidations/
     __init__.py` imports only `records`, `parse` and `kraken`.)
  4. ALLOWLIST holds today's violations, one row per (importer file, imported module).
     The check is exact: a violation that is not a row fails, and a row that no longer
     occurs fails, so every phase must delete the rows it fixes.  `phase` is the phase
     of the design (section 8) that removes the row; "permanent" rows are the frozen
     research files (the per-file-ignores paths of pyproject.toml, byte-frozen) and the
     narrow `storage` shim of variant A, which the design keeps for good.

Not seen by an AST check: file-path dependencies (V23 `world/plate.py` reading
`api/static/...`, and V24, `storage/migrations.py` scanning `scripts/`, fixed in P5:
it scans `db/migrations/`), dynamic imports.
V15 (`stream.soak_report` -> `broadcast.events`) is inside the stream group by the
grouping above, so it has no row.
"""

from __future__ import annotations

import ast
import subprocess
import tomllib
from collections import defaultdict
from pathlib import Path, PurePosixPath

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# --- groups -----------------------------------------------------------------

# First match wins; the last block is the P0 layout and shrinks as phases move files.
GROUP_BY_PREFIX = [
    ("core/", "core"),
    ("ingestion/", "ingestion"),
    ("world/", "world"),
    ("model/", "model"),
    ("stream/", "stream"),
    ("ops/", "ops"),
    ("scheduler/", "scheduler"),
    ("api/", "api"),
    ("storage/", "storage"),
    ("scripts/", "scripts"),
    ("tools/", "tools"),
    ("tests/", "tests"),
    # P3: director/ and broadcast/ keep only `service.py`, the shim of the live unit
    # path (the code is stream/director/ and stream/broadcast/); removed in P11.
    # music/ is gone: its package moved to stream/music/ (no shim, no unit ran it).
    ("director/", "stream"),
    ("broadcast/", "stream"),
    # P0 layout: old directories that join a group (the code moves in P7).
    # alerts/ left this list in P5: the package is ops/alerts/ now.
    ("config/", "core"),
    ("schemas/", "core"),
]
# Exact files that sit in the directory of another group (checked before prefixes).
GROUP_BY_FILE = {
    "schemas/responses.py": "api",  # api/responses.py in P7; only api uses it
    "storage/db.py": "core",  # core/db/pool.py in P7
    "storage/migrations.py": "core",  # core/db/migrations.py in P7
}
DOMAINS = {"ingestion", "world", "model", "stream", "ops"}

# importer group -> groups it may import (a non-core target must be `<group>.public`).
ALLOWED_DIRECTIONS = {
    "core": set(),
    "storage": {"core"},
    "ingestion": {"core"},
    "world": {"core", "ingestion"},  # ingestion: backfill_world_events only (ONLY_FROM)
    "model": {"core"},
    "stream": {"core", "world"},
    "ops": {"core", "ingestion"},  # ingestion: check_parity only (ONLY_FROM)
    "scheduler": {"core", "ingestion", "world", "model"},
    "api": {"core", "ingestion", "world", "scheduler"},  # scheduler: scheduler.public
    "scripts": {
        "core",
        "model",
    },  # model.*: any module (frozen research code imports 22)
    "tools": {
        "core",
        "ingestion",
        "world",
        "model",
        "stream",
        "ops",
        "scheduler",
        "api",
        "storage",
    },
}
ONLY_FROM = {
    ("world", "ingestion"): {"world/backfill_world_events.py"},
    ("ops", "ingestion"): {"ops/check_parity.py"},
}
# Directories whose files run as scripts, so `import sibling` finds the file next to
# them through sys.path (the design counts 86 such imports). Anywhere else a bare name
# is absolute (`import logging` in config/ is the stdlib).
BARE_SIBLING_DIRS = {"scripts"}
# Rule D: group of the target -> the one group that may import it.
PRIVATE_TO = {"scripts": "scripts", "tools": "tools", "tests": "tests"}


def group_of(path: str) -> str:
    if path in GROUP_BY_FILE:
        return GROUP_BY_FILE[path]
    for prefix, group in GROUP_BY_PREFIX:
        if path.startswith(prefix):
            return group
    raise KeyError(f"{path}: no group; add its directory to GROUP_BY_PREFIX")


# --- reading the imports ----------------------------------------------------


def tracked_py_files(root: Path = REPO_ROOT) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "*.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(name for name in out.split("\0") if name)


def read_sources(root: Path = REPO_ROOT) -> dict[str, str]:
    return {p: (root / p).read_text(encoding="utf-8") for p in tracked_py_files(root)}


def module_name(path: str) -> str:
    parts = path[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve(
    dotted: str, modules: dict[str, str], files: set[str], here: str
) -> str | None:
    """The tracked module that `dotted` names (longest prefix), else a bare sibling."""
    bits = dotted.split(".")
    for i in range(len(bits), 0, -1):
        if ".".join(bits[:i]) in modules:
            return ".".join(bits[:i])
    if here not in BARE_SIBLING_DIRS:
        return None
    sibling = f"{here}/{bits[0]}.py"
    return module_name(sibling) if sibling in files else None


def imports_of(
    path: str, text: str, modules: dict[str, str], files: set[str]
) -> list[tuple[str, int]]:
    """(imported tracked module, line) for every internal import statement in a file."""
    module = module_name(path)
    package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
    parent = str(PurePosixPath(path).parent)
    here = "" if parent == "." else parent
    found: list[tuple[str, int]] = []
    for node in ast.walk(ast.parse(text, filename=path)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                up = package.split(".") if package else []
                up = up[: len(up) - (node.level - 1)]
                base = ".".join(up + ([node.module] if node.module else []))
            names = [
                ".".join(filter(None, [base, a.name if a.name != "*" else ""]))
                for a in node.names
            ]
        else:
            continue
        for dotted in names:
            target = _resolve(dotted, modules, files, here)
            if target is not None:
                found.append((target, node.lineno))
    return found


# --- the rules --------------------------------------------------------------


def broken_rule(importer: str, imported: str, modules: dict[str, str]) -> str | None:
    """The rule an internal import breaks ("A", "B", "D", "E"), None when legal."""
    g, tg = group_of(importer), group_of(modules[imported])
    if g == tg:
        return "E" if g in DOMAINS and imported == f"{g}.public" else None
    if g == "tests":
        return None
    if g == "core":
        return "A"
    if tg in PRIVATE_TO and PRIVATE_TO[tg] != g:
        return "D"
    if g == "tools" or tg == "core":
        return None
    if tg not in ALLOWED_DIRECTIONS[g]:
        return "B"
    if importer_only := ONLY_FROM.get((g, tg)):
        if importer not in importer_only:
            return "B"
    if g == "scripts" and tg == "model":
        return None
    if imported != f"{tg}.public" and not imported.startswith(f"{tg}.public."):
        return "B"
    return None


def violations(sources: dict[str, str]) -> dict[tuple[str, str], set[str]]:
    """{(importer file, imported module): rules broken} over every non-test file."""
    files = set(sources)
    modules = {module_name(p): p for p in sources}
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path in sorted(sources):
        if group_of(path) == "tests":
            continue
        for imported, _line in imports_of(path, sources[path], modules, files):
            rule = broken_rule(path, imported, modules)
            if rule:
                found[(path, imported)].add(rule)
    return dict(found)


def find_cycle(edges: dict[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in sorted(edges.get(node, ())):
            if state.get(nxt) == 1:
                return stack[stack.index(nxt) :] + [nxt]
            if nxt not in state and (cycle := visit(nxt)):
                return cycle
        stack.pop()
        state[node] = 2
        return None

    for start in sorted(edges):
        if start not in state and (cycle := visit(start)):
            return cycle
    return None


def frozen_paths(root: Path = REPO_ROOT) -> set[str]:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return set(data["tool"]["ruff"]["lint"]["per-file-ignores"])


# --- the allowlist ----------------------------------------------------------

PHASES = {f"P{n}" for n in range(3, 12)} | {"permanent"}
# (importer file, imported module, V-id of the design table, phase that removes it, why)
# why: "" for debt; "frozen" = importer is a pyproject per-file-ignores path
# (byte-frozen); "shim" = the narrow `storage` shim that variant A keeps for model/
# and the research scripts. V26 = not in the design's V1-V25 table (found by this
# guard in P0; see the vault note).
ALLOWLIST: list[tuple[str, str, str, str, str]] = [
    # V1: api.shared builds SchedulerService at import
    ("api/shared.py", "scheduler.service", "V1", "P9", ""),
    # V2: api.main -> scheduler.service.scheduler_enabled
    ("api/main.py", "scheduler.service", "V2", "P9", ""),
    # V3: api.main starts the WS ingester
    ("api/main.py", "ingestion.binance_ws", "V3", "P9", ""),
    # V4: scheduler.watchlist -> core.watchlist
    ("api/main.py", "scheduler.watchlist", "V4", "P7", ""),
    ("api/routers/charts.py", "scheduler.watchlist", "V4", "P7", ""),
    ("api/routers/world.py", "scheduler.watchlist", "V4", "P7", ""),
    ("scripts/backfill_world_events.py", "scheduler.watchlist", "V4", "P7", ""),
    # V5: api market routes fetch through ingestion modules
    ("api/routers/market.py", "ingestion.event_fetcher", "V5", "P9", ""),
    ("api/routers/market.py", "ingestion.factory", "V5", "P9", ""),
    ("api/routers/market.py", "ingestion.fetcher", "V5", "P9", ""),
    ("api/routers/market.py", "ingestion.news_fetcher", "V5", "P9", ""),
    # V6: api -> storage.postgres_store
    ("api/routers/charts.py", "storage.postgres_store", "V6", "P8", ""),
    ("api/routers/ops.py", "storage.postgres_store", "V6", "P8", ""),
    ("api/routers/sse.py", "storage.postgres_store", "V6", "P8", ""),
    ("api/routers/stored.py", "storage.postgres_store", "V6", "P8", ""),
    ("api/routers/world.py", "storage.postgres_store", "V6", "P8", ""),
    # V7: api -> storage.writes
    ("api/routers/market.py", "storage.writes", "V7", "P8", ""),
    ("api/routers/ops.py", "storage.writes", "V7", "P8", ""),
    # V8: api market -> storage csv helpers (fix lands with ingestion.public)
    ("api/routers/market.py", "storage.filesystem", "V8", "P9", ""),
    ("api/routers/market.py", "storage.naming", "V8", "P9", ""),
    ("api/routers/market.py", "storage.news_store", "V8", "P9", ""),
    # V9: api -> 10 world modules
    ("api/routers/ops.py", "world.liveness", "V9", "P9", ""),
    ("api/routers/ops.py", "world.renderer_health", "V9", "P9", ""),
    ("api/routers/world.py", "world.light", "V9", "P9", ""),
    ("api/routers/world.py", "world.monitors", "V9", "P9", ""),
    ("api/routers/world.py", "world.plate", "V9", "P9", ""),
    ("api/routers/world.py", "world.reactions", "V9", "P9", ""),
    ("api/routers/world.py", "world.salience", "V9", "P9", ""),
    ("api/routers/world.py", "world.state", "V9", "P9", ""),
    ("api/routers/world.py", "world.text_layout", "V9", "P9", ""),
    ("api/routers/world.py", "world.visuals", "V9", "P9", ""),
    ("api/templating.py", "world.state", "V9", "P9", ""),
    ("api/templating.py", "world.visuals", "V9", "P9", ""),
    # V11: broadcast/director events -> storage.postgres_store
    ("stream/broadcast/events.py", "storage.postgres_store", "V11", "P8", ""),
    ("stream/director/events.py", "storage.postgres_store", "V11", "P8", ""),
    # V12: broadcast.service -> storage.postgres_store
    ("stream/broadcast/service.py", "storage.postgres_store", "V12", "P8", ""),
    # V14: ops.alerts.rules -> broadcast.service constant
    ("ops/alerts/rules.py", "stream.broadcast.service", "V14", "P9", ""),
    # V16: stream.soak_report -> storage.postgres_store
    ("stream/soak_report.py", "storage.postgres_store", "V16", "P8", ""),
    # V17: stream.soak_report -> world.state
    ("stream/soak_report.py", "world.state", "V17", "P9", ""),
    # V18: ingestion.binance_ws -> storage
    ("ingestion/binance_ws.py", "storage.postgres_store", "V18", "P8", ""),
    ("ingestion/binance_ws.py", "storage.writes", "V18", "P8", ""),
    # V20: world -> storage.postgres_store (stream/obs/events.py: ex world)
    ("stream/obs/events.py", "storage.postgres_store", "V20", "P8", ""),
    ("world/events.py", "storage.postgres_store", "V20", "P8", ""),
    ("world/resolver.py", "storage.postgres_store", "V20", "P8", ""),
    ("world/trader_events.py", "storage.postgres_store", "V20", "P8", ""),
    # V21: scheduler -> storage / ingestion / world / model.predict
    ("scheduler/jobs.py", "ingestion.event_fetcher", "V21", "P9", ""),
    ("scheduler/jobs.py", "ingestion.factory", "V21", "P9", ""),
    ("scheduler/jobs.py", "ingestion.fetcher", "V21", "P9", ""),
    ("scheduler/jobs.py", "model.predict", "V21", "P9", ""),
    ("scheduler/jobs.py", "storage.filesystem", "V21", "P8", ""),
    ("scheduler/jobs.py", "storage.naming", "V21", "P8", ""),
    ("scheduler/jobs.py", "storage.postgres_store", "V21", "P8", ""),
    ("scheduler/jobs.py", "storage.writes", "V21", "P8", ""),
    ("scheduler/jobs.py", "world.events", "V21", "P9", ""),
    ("scheduler/jobs.py", "world.resolver", "V21", "P9", ""),
    ("scheduler/jobs.py", "world.trader_events", "V21", "P9", ""),
    ("scheduler/service.py", "storage.postgres_store", "V21", "P8", ""),
    ("scheduler/service.py", "storage.writes", "V21", "P8", ""),
    ("scheduler/service.py", "world.salience", "V21", "P9", ""),
    ("scheduler/service.py", "world.trader_events", "V21", "P9", ""),
    # V22: model + research scripts -> narrow storage shim (variant A, permanent)
    ("model/backtest.py", "storage.postgres_store", "V22", "permanent", "shim"),
    ("model/predict.py", "storage.postgres_store", "V22", "permanent", "shim"),
    ("model/predict.py", "storage.writes", "V22", "permanent", "shim"),
    ("model/train.py", "storage.postgres_store", "V22", "permanent", "shim"),
    (
        "scripts/chronos_collect.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    (
        "scripts/confidence_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    (
        "scripts/cost_horizon_sizing.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    (
        "scripts/cost_label_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    (
        "scripts/cross_asset_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "frozen",
    ),
    ("scripts/horizon_sizing.py", "storage.postgres_store", "V22", "permanent", "shim"),
    (
        "scripts/live_gate_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    (
        "scripts/pnl_15m_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "frozen",
    ),
    (
        "scripts/range_forecast_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "frozen",
    ),
    (
        "scripts/vol_gate_report.py",
        "storage.postgres_store",
        "V22",
        "permanent",
        "shim",
    ),
    # V26: not in the design table: wrappers and scripts that move, and the two
    # frozen ingestion paths (design item 7)
    ("ops/check_parity.py", "scripts.backfill_postgres", "V26", "P8", ""),
    ("ops/check_parity.py", "storage.postgres_store", "V26", "P8", ""),
    ("scripts/backfill_history.py", "ingestion.binance_provider", "V26", "P9", ""),
    ("scripts/backfill_history.py", "storage.writes", "V26", "P8", ""),
    ("scripts/backfill_postgres.py", "storage.postgres_store", "V26", "P8", ""),
    ("scripts/backfill_world_events.py", "ingestion.binance_provider", "V26", "P9", ""),
    ("scripts/backfill_world_events.py", "storage.postgres_store", "V26", "P8", ""),
    ("scripts/backfill_world_events.py", "world.salience", "V26", "P9", ""),
    (
        "scripts/e17_a0_report.py",
        "ingestion.deribit_dvol",
        "V26",
        "permanent",
        "frozen",
    ),
    (
        "scripts/liquidation_recorder.py",
        "ingestion.liquidations.__main__",
        "V26",
        "P11",
        "",
    ),
    ("scripts/measure_chair.py", "tools.measure_chair", "V26", "P10", ""),
    ("scripts/music_bed.py", "stream.music.bed", "V26", "P11", ""),
    ("scripts/ops_alert.py", "ops.ops_alert", "V26", "P11", ""),
    (
        "scripts/order_flow_report.py",
        "ingestion.binance_provider",
        "V26",
        "permanent",
        "frozen",
    ),
    ("scripts/prepare_plate.py", "tools.prepare_plate", "V26", "P10", ""),
    ("scripts/soak_report.py", "stream.soak_report", "V26", "P10", ""),
    ("scripts/stream_ctl.py", "stream.obs.control", "V26", "P11", ""),
    ("scripts/stream_scene.py", "stream.obs.scene", "V26", "P10", ""),
    ("scripts/stream_watchdog.py", "stream.watchdog", "V26", "P11", ""),
    ("stream/music/bed.py", "storage.postgres_store", "V26", "P8", ""),
]


# --- tests on the real tree -------------------------------------------------


@pytest.fixture(scope="module")
def real_violations():
    return violations(read_sources())


def test_every_tracked_py_file_has_a_group():
    missing = []
    for path in tracked_py_files():
        try:
            group_of(path)
        except KeyError:
            missing.append(path)
    assert not missing, (
        f"files with no group (add the directory to GROUP_BY_PREFIX): {missing}"
    )


def test_no_import_breaks_the_boundaries_outside_the_allowlist(real_violations):
    allowed = {(importer, imported) for importer, imported, *_ in ALLOWLIST}
    new = {k: sorted(v) for k, v in sorted(real_violations.items()) if k not in allowed}
    assert not new, (
        "imports that break the boundaries of the restructure design (section 5) "
        "and are not in ALLOWLIST; fix the import (go through <group>.public) "
        "instead of adding a row: "
        + "; ".join(
            f"{imp} -> {mod} (rule {','.join(r)})" for (imp, mod), r in new.items()
        )
    )


def test_allowlist_has_no_stale_row(real_violations):
    stale = [row[:2] for row in ALLOWLIST if (row[0], row[1]) not in real_violations]
    assert not stale, (
        "ALLOWLIST rows whose import no longer occurs; delete them (the allowlist only "
        f"shrinks): {stale}"
    )


def test_allowlist_rows_are_well_formed():
    keys = [(row[0], row[1]) for row in ALLOWLIST]
    assert len(keys) == len(set(keys)), "duplicate ALLOWLIST rows"
    order = [(int(row[2][1:]), row[0], row[1]) for row in ALLOWLIST]
    assert order == sorted(order), "ALLOWLIST is sorted by (V-id, importer, imported)"
    frozen = frozen_paths()
    tracked = set(tracked_py_files())
    for importer, imported, vid, phase, why in ALLOWLIST:
        row = (importer, imported)
        assert importer in tracked, f"{row}: importer is not a tracked .py file"
        assert vid.startswith("V") and vid[1:].isdigit() and 1 <= int(vid[1:]) <= 26, (
            row
        )
        assert phase in PHASES, f"{row}: unknown phase {phase!r}"
        assert why in {"", "frozen", "shim"}, row
        assert (why == "frozen") == (importer in frozen), (
            f"{row}: rows of frozen files (pyproject per-file-ignores) are marked "
            "'frozen', "
            "and only those"
        )
        assert (phase == "permanent") == (why != ""), (
            f"{row}: a frozen or shim row is permanent, and a permanent row says why"
        )
        if why == "shim":
            assert imported.startswith("storage."), row


def test_allowed_directions_form_a_dag():
    assert find_cycle({g: set(t) for g, t in ALLOWED_DIRECTIONS.items()}) is None


# --- the checker catches what it is for (synthetic trees, no file touched) ---

_BASE = {
    "core/__init__.py": "",
    "core/errors.py": "",
    "ingestion/__init__.py": "",
    "ingestion/public.py": "",
    "ingestion/fetcher.py": "",
    "ingestion/sub/__init__.py": "",
    "ingestion/sub/q.py": "",
    "world/__init__.py": "",
    "world/public.py": "",
    "world/state.py": "",
    "model/__init__.py": "",
    "model/trend.py": "",
    "scheduler/__init__.py": "",
    "scheduler/public.py": "",
    "scheduler/jobs.py": "",
    "api/__init__.py": "",
    "api/main.py": "",
    "scripts/report.py": "",
    "scripts/stream_ctl.py": "",
    "tools/shoot.py": "",
    "tests/unit/test_x.py": "",
}


def _violations(**changes: str):
    return violations({**_BASE, **changes})


def test_guard_passes_every_legal_edge():
    legal = {
        "api/main.py": "from core.errors import X\nfrom ingestion.public import y\n"
        "from world.public import z\nfrom scheduler.public import w\n",
        "scheduler/jobs.py": (
            "import ingestion.public\nimport world.public\nfrom model import trend\n"
        ),
        "scripts/report.py": "from model.trend import t\nfrom core import errors\n",
        "tools/shoot.py": (
            "import api.main\nimport world.state\nimport scheduler.jobs\n"
        ),
        "tests/unit/test_x.py": "import scheduler.jobs\nimport scripts.report\n",
    }
    assert _violations(**legal) == {("scheduler/jobs.py", "model.trend"): {"B"}}, (
        "only the non-public model import is wrong here"
    )
    legal["scheduler/jobs.py"] = "import ingestion.public\nimport world.public\n"
    assert _violations(**legal) == {}


def test_guard_flags_a_new_violation():
    mutants = [
        ("api/main.py", "ingestion.fetcher", "from ingestion import fetcher\n", "B"),
        ("world/state.py", "scheduler.jobs", "import scheduler.jobs\n", "B"),
        ("core/errors.py", "world.state", "from world.state import s\n", "A"),
        ("api/main.py", "scripts.report", "import scripts.report\n", "D"),
        ("tools/shoot.py", "scripts.report", "import scripts.report\n", "D"),
        ("ingestion/public.py", "ingestion.public", "import ingestion.public\n", "E"),
        (
            "scripts/report.py",
            "ingestion.fetcher",
            "from ingestion.fetcher import f\n",
            "B",
        ),
        ("stream/x.py", "ingestion.public", "import ingestion.public\n", "B"),
    ]
    for importer, imported, text, rule in mutants:
        extra = {"stream/__init__.py": ""} if importer.startswith("stream/") else {}
        assert _violations(**{importer: text, **extra}) == {
            (importer, imported): {rule}
        }, importer


def test_guard_resolves_relative_and_bare_sibling_imports():
    modules = {module_name(p): p for p in _BASE}
    files = set(_BASE)
    relative = "from ..fetcher import f\nfrom . import q\nfrom .. import fetcher\n"
    assert imports_of("ingestion/sub/mod.py", relative, modules, files) == [
        ("ingestion.fetcher", 1),
        ("ingestion.sub.q", 2),
        ("ingestion.fetcher", 3),
    ]
    assert imports_of(
        "scripts/other.py", "import stream_ctl\nimport yaml\n", modules, files
    ) == [("scripts.stream_ctl", 1)]
    nested = "def f():\n    import world.state\n"
    assert imports_of("api/main.py", nested, modules, files) == [("world.state", 2)]


def test_guard_allowlist_check_flags_a_stale_row():
    sources = {**_BASE, "api/main.py": "from ingestion import fetcher\n"}
    allowlist = {
        ("api/main.py", "ingestion.fetcher"),
        ("api/main.py", "ingestion.public"),
    }
    found = violations(sources)
    assert {k for k in found if k not in allowlist} == set(), (
        "the violation is allowlisted"
    )
    assert [row for row in allowlist if row not in found] == [
        ("api/main.py", "ingestion.public")
    ]
    fixed = violations({**sources, "api/main.py": "from ingestion import public\n"})
    assert fixed == {}
    assert sorted(row for row in allowlist if row not in fixed) == sorted(allowlist), (
        "all stale"
    )


def test_find_cycle_reports_a_group_cycle():
    assert find_cycle({"a": {"b"}, "b": {"c"}, "c": {"a"}}) == ["a", "b", "c", "a"]
    assert find_cycle({"a": {"b"}, "b": {"c"}, "c": set()}) is None


# --- rule F: the liquidations package re-exports records, parse, kraken only ----------

RULE_F_PACKAGE = "ingestion/liquidations/__init__.py"
RULE_F_SUBMODULES = {"records", "parse", "kraken"}


def rule_f_offenders(text: str) -> list[str]:
    """Submodules of ingestion.liquidations that its `__init__` imports besides
    records, parse and kraken (`store`, `recorder`, `buffer`, `settings`, `__main__`).
    Static, not `dir()`: importing a submodule makes it an attribute of the package."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            targets = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:  # `from . import store`, `from .store import x`
                base = ".".join(filter(None, ["ingestion.liquidations", base]))
            targets = [base] + [f"{base}.{a.name}" for a in node.names]
        else:
            continue
        for target in targets:
            if target.startswith("ingestion.liquidations."):
                sub = target.split(".")[2]
                if sub not in RULE_F_SUBMODULES:
                    found.add(sub)
    return sorted(found)


def test_the_liquidations_init_reexports_only_records_parse_and_kraken():
    text = (REPO_ROOT / RULE_F_PACKAGE).read_text(encoding="utf-8")
    assert rule_f_offenders(text) == [], (
        "rule F: ingestion/liquidations/__init__.py may import only records, parse "
        "and kraken (store and recorder import records through the package, so a "
        "re-export of them would close a cycle)"
    )
    assert "from ingestion.liquidations.kraken import" in text, "the check saw the file"


def test_rule_f_flags_a_reexport_of_the_runner_side():
    legal = "from ingestion.liquidations.kraken import K\nfrom .parse import f\n"
    assert rule_f_offenders(legal) == []
    mutants = {
        "from ingestion.liquidations.store import write_liquidation_batch\n": ["store"],
        "from ingestion.liquidations.recorder import R\n": ["recorder"],
        "from .buffer import Buffer\n": ["buffer"],
        "from . import settings\n": ["settings"],
        "from ingestion.liquidations import store\n": ["store"],
        "import ingestion.liquidations.__main__\n": ["__main__"],
        legal
        + "from .recorder import R\nfrom .store import w\n": ["recorder", "store"],
    }
    for text, expected in mutants.items():
        assert rule_f_offenders(text) == expected, text
