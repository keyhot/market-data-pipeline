"""#43: the paths the host actually executes must survive the move of the ops
logic out of scripts/.

systemd units, the cron line and compose run these files by path, from the repo
checkout, with the unit's interpreter. The logic now lives in stream/ and tools/;
what is pinned here is the *entry*: each path exists, runs its top level without
touching the network or starting its main loop, exposes a callable main(), and
keeps its CLI (`--help`, `-m`) and argparse prog name.

The units themselves live in ~/.config/systemd/user, not in the repo, so the
table below is the repo's record of what they run (verified 2026-10-22 against
`systemctl --user cat` / `crontab -l` / docker-compose.yml). A host-only test
cross-checks that table against the real unit files when they exist.

Restructure P3: the stream group lives under stream/ and the four stream units
will run `python -m stream.<x>` once the owner edits them. Until then the old
paths below are one-file shims (SHIMS), pinned here to run the same `main()`;
they go in P11. The new module forms are pinned too (MODULE_ENTRYPOINTS).

Restructure P5: the ops group lives under ops/. `ops-alert.service` will run
`python ops/ops_alert.py` and the 03:10 cron line `ops/backup_postgres.sh` once the
owner edits them; until then `scripts/ops_alert.py` (a Python shim, in SHIMS) and
`scripts/backup_postgres.sh` (a shell shim, in SHELL_SHIMS) run the same code. Both
go in P11.

Restructure P6: the liquidations recorder lives in ingestion/liquidations/. The compose
`liquidations` service will run `python -m ingestion.liquidations` once the owner
rebuilds the container and edits the command (MODULE_ENTRYPOINTS); until then
`scripts/liquidation_recorder.py` (a Python shim, in SHIMS) runs the same `main()`. It
goes in P11.

Never `--help` the watchdog, director or broadcast service here: the watchdog has
no argparse, so any argv would start its real OBS loop. They get the import probe.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

# script path (the units' WorkingDirectory is the repo root) -> who runs it
LIVE_PY_ENTRYPOINTS = {
    "scripts/ops_alert.py": "ops-alert.service, fired by ops-alert.timer every 5 min",
    "ops/ops_alert.py": "ops-alert.service after the owner's edit (P11)",
    "scripts/music_bed.py": "stream-music.service",
    "scripts/stream_watchdog.py": "stream-watchdog.service",
    "director/service.py": "stream-director.service",
    "broadcast/service.py": "stream-broadcast.service",
    "scripts/liquidation_recorder.py": "docker-compose.yml (recorder)",
}
LIVE_SHELL_ENTRYPOINTS = {
    "scripts/backup_postgres.sh": "host cron 03:10 (BACKUP_TRIGGER=cron)",
    "ops/backup_postgres.sh": "host cron 03:10 after the owner's edit (P11)",
}
# Documented in CLAUDE.md / the streaming-ops skill; run by hand, not by a unit.
HAND_RUN_PY_ENTRYPOINTS = (
    "scripts/stream_ctl.py",
    "scripts/soak_report.py",
    "scripts/measure_chair.py",
    "scripts/prepare_plate.py",
)
# Safe to run with --help: argparse is built and parsed before any I/O.
HELP_SAFE = (
    "scripts/ops_alert.py",
    "ops/ops_alert.py",
    "scripts/music_bed.py",
    "scripts/stream_ctl.py",
    "scripts/soak_report.py",
    "scripts/prepare_plate.py",
)
# Old live paths that became one-file shims over the stream group (P3; removed in
# P11, after the owner edits the units): old path -> the module that now holds it.
SHIMS = {
    "scripts/ops_alert.py": "ops.ops_alert",
    "scripts/stream_watchdog.py": "stream.watchdog",
    "scripts/liquidation_recorder.py": "ingestion.liquidations.__main__",
    "scripts/stream_ctl.py": "stream.obs.control",
    "scripts/music_bed.py": "stream.music.bed",
    "director/service.py": "stream.director.service",
    "broadcast/service.py": "stream.broadcast.service",
}
# The one shell shim (P5): old path -> the script it execs. Removed in P11, after the
# owner edits the crontab.
SHELL_SHIMS = {"scripts/backup_postgres.sh": "ops/backup_postgres.sh"}
# What the stream units run after the owner's edit (`python -m <package>`, run from
# the repo root, which is the units' WorkingDirectory).
MODULE_ENTRYPOINTS = {
    "stream.director": "stream-director.service",
    "stream.broadcast": "stream-broadcast.service",
    "stream.music": "stream-music.service",
    "stream.watchdog": "stream-watchdog.service",
    "ingestion.liquidations": "compose liquidations, after the owner's rebuild (P11)",
}
# scripts/ files that became thin wrappers over stream/ and tools/.
WRAPPERS = {
    "scripts/soak_report.py": "stream.soak_report",
    "scripts/measure_chair.py": "tools.measure_chair",
    "scripts/prepare_plate.py": "tools.prepare_plate",
    "scripts/stream_scene.py": "stream.obs.scene",
    **SHIMS,
}

_PROBE = """
import runpy, socket

def _no_network(*args, **kwargs):
    raise AssertionError("network access while importing an entry point")

socket.socket.connect = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network
namespace = runpy.run_path({script!r}, run_name="_probe")
impl = namespace.get("_impl")
main = namespace.get("main") or getattr(impl, "main", None)
assert callable(main), "no callable main() behind " + {script!r}
"""


def _neutral_env():
    # Empty PYTHONPATH and a cwd that is not the repo: only the entry point's own
    # sys.path insert can make the repo importable, exactly as under systemd.
    return {**os.environ, "PYTHONPATH": ""}


@pytest.mark.parametrize(
    "script",
    [*LIVE_PY_ENTRYPOINTS, *HAND_RUN_PY_ENTRYPOINTS],
)
def test_entrypoint_exists_and_imports_without_side_effects(script, tmp_path):
    path = REPO / script
    assert path.is_file(), f"{script} is run by the host and no longer exists"
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(script=str(path))],
        cwd=tmp_path,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "", "an entry point must print nothing on import"


@pytest.mark.parametrize("script", list(LIVE_SHELL_ENTRYPOINTS))
def test_shell_entrypoint_exists_and_is_executable(script):
    path = REPO / script
    assert path.is_file(), f"{script} is run by cron and no longer exists"
    assert os.access(path, os.X_OK), f"{script} is invoked directly and must be +x"


@pytest.mark.parametrize("script", HELP_SAFE)
def test_help_runs_from_any_cwd_with_the_script_name_as_prog(script, tmp_path):
    result = subprocess.run(
        [sys.executable, str(REPO / script), "--help"],
        cwd=tmp_path,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert f"usage: {Path(script).name}" in result.stdout


def test_module_form_still_works():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.soak_report", "--help"],
        cwd=REPO,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "--hours" in result.stdout


@pytest.mark.parametrize("script", list(WRAPPERS))
def test_scripts_wrapper_stays_thin(script):
    source = (REPO / script).read_text()
    assert len(source.splitlines()) <= 25, f"{script} is growing logic again"
    assert not re.search(r"^\s*(def|class) ", source, re.M), (
        f"{script} must stay an entry point; its logic lives in {WRAPPERS[script]}"
    )
    assert f"import {WRAPPERS[script]} as _impl" in source


@pytest.mark.parametrize("script, module", sorted(WRAPPERS.items()))
def test_importing_the_old_dotted_path_yields_the_real_module(script, module):
    import importlib

    old = importlib.import_module(script.removesuffix(".py").replace("/", "."))
    assert old is importlib.import_module(module)


_UNIT_DIR = Path.home() / ".config" / "systemd" / "user"


@pytest.mark.skipif(not _UNIT_DIR.is_dir(), reason="no user systemd units on this host")
def test_every_python_file_a_host_unit_runs_is_in_the_table():
    seen = set()
    for unit in _UNIT_DIR.glob("*.service"):
        text = unit.read_text()
        if "market-data-pipeline" not in text:
            continue
        for match in re.finditer(r"^ExecStart=\S*python\S*\s+(\S+\.py)", text, re.M):
            seen.add(match.group(1))
    missing = seen - set(LIVE_PY_ENTRYPOINTS)
    assert not missing, f"a host unit runs {sorted(missing)}: add it to the table"


# What a unit actually runs is each wrapper's `__main__` branch, which the import
# probe above (run_name="_probe") never reaches. If that branch stopped calling
# main(), stream-watchdog.service would exit 0 at once and Restart=always would
# relaunch it every 10s with no watchdog running, and nothing would say so. The
# real main() must never run here (it starts OBS), so the probe stubs it and
# fails closed on any network, Popen or exec.
_MAIN_PROBE = """
import os, runpy, socket, subprocess, sys
sys.path.insert(0, {repo!r})

def _blocked(*args, **kwargs):
    raise AssertionError("a real side effect while probing the __main__ branch")

socket.socket.connect = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
subprocess.Popen = _blocked
for _name in [n for n in dir(os) if n.startswith(("exec", "spawn", "posix_spawn"))]:
    setattr(os, _name, _blocked)

import {module} as impl

def _stub(*args, **kwargs):
    print("MAIN-CALLED")
    return 3

impl.main = _stub
sys.argv = [{script!r}]
runpy.run_path({script!r}, run_name="__main__")
"""


@pytest.mark.parametrize(
    "script, module, exit_code",
    [
        # main() returns None in these; the wrappers call it bare, as before.
        ("scripts/stream_watchdog.py", "stream.watchdog", 0),
        ("scripts/soak_report.py", "stream.soak_report", 0),
        ("scripts/music_bed.py", "stream.music.bed", 0),
        # `raise SystemExit(main())`: main's return value is the exit status.
        ("scripts/measure_chair.py", "tools.measure_chair", 3),
        # Shims (P3, P5): `sys.exit(main())`, so the unit sees the real exit code (the
        # director and the broadcast manager exit 2 to make systemd restart them).
        ("scripts/ops_alert.py", "ops.ops_alert", 3),
        ("scripts/liquidation_recorder.py", "ingestion.liquidations.__main__", 3),
        ("scripts/stream_ctl.py", "stream.obs.control", 3),
        ("director/service.py", "stream.director.service", 3),
        ("broadcast/service.py", "stream.broadcast.service", 3),
    ],
)
def test_running_the_wrapper_as_a_script_calls_main_with_its_exit_status(
    script, module, exit_code, tmp_path
):
    probe = _MAIN_PROBE.format(
        repo=str(REPO), module=module, script=str(REPO / script)
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "MAIN-CALLED" in result.stdout, result.stderr
    assert result.returncode == exit_code, result.stderr


@pytest.mark.parametrize("script", sorted({*SHIMS, *SHELL_SHIMS}))
def test_a_shim_says_who_it_waits_for_and_when_it_goes(script):
    source = (REPO / script).read_text()
    assert "removed in P11" in source, f"{script}: say when the shim goes"
    assert "Shim until the owner edits" in source, f"{script}: name the owner edit"


# The stream units' new command, `python -m <package>` from the repo root. Never run a
# real main() here: it would start OBS, the network or the database. The first probe
# only imports the entry module; the second stubs `main` on the module the package
# calls and runs the package as `__main__`, with the network, Popen and exec refused.
_MODULE_IMPORT_PROBE = """
import importlib, socket

def _no_network(*args, **kwargs):
    raise AssertionError("network access while importing an entry point")

socket.socket.connect = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network
entry = importlib.import_module({package!r} + ".__main__") if {has_main} else (
    importlib.import_module({package!r}))
assert callable(entry.main), "no callable main() behind " + {package!r}
"""

_MODULE_MAIN_PROBE = """
import importlib, os, runpy, socket, subprocess, sys

def _blocked(*args, **kwargs):
    raise AssertionError("a real side effect while probing python -m {package}")

socket.socket.connect = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
subprocess.Popen = _blocked
for _name in [n for n in dir(os) if n.startswith(("exec", "spawn", "posix_spawn"))]:
    setattr(os, _name, _blocked)

impl = importlib.import_module({module!r})

def _stub(*args, **kwargs):
    print("MAIN-CALLED")
    return 3

impl.main = _stub
runpy.run_module({package!r}, run_name="__main__", alter_sys=True)
"""


@pytest.mark.parametrize("package", sorted(MODULE_ENTRYPOINTS))
def test_module_entrypoint_imports_and_exposes_main_without_side_effects(package):
    has_main = (REPO / package.replace(".", "/") / "__main__.py").is_file()
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            _MODULE_IMPORT_PROBE.format(package=package, has_main=has_main),
        ],
        cwd=REPO,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "", "an entry point must print nothing on import"


@pytest.mark.parametrize(
    "package, module, exit_code",
    [
        # `sys.exit(main())`: main's return value is the exit status (2 = restart me)
        ("stream.director", "stream.director.service", 3),
        ("stream.broadcast", "stream.broadcast.service", 3),
        # the music bed's main() returns None and raises SystemExit itself
        ("stream.music", "stream.music.bed", 0),
        # the watchdog tail is a bare `_package.main()` (exit 0, as before the
        # split), and `main` is reached through the package `__getattr__`: the stub
        # sits on `stream.watchdog.__main__`, so this row goes red if that lazy
        # attribute is removed (the shim `scripts/stream_watchdog.py` needs it too)
        ("stream.watchdog", "stream.watchdog.__main__", 0),
    ],
)
def test_running_the_package_as_a_module_calls_main_with_its_exit_status(
    package, module, exit_code
):
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            _MODULE_MAIN_PROBE.format(package=package, module=module),
        ],
        cwd=REPO,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "MAIN-CALLED" in result.stdout, result.stderr
    assert result.returncode == exit_code, result.stderr


@pytest.mark.parametrize(
    "module, option",
    [("stream.music", "--poll-seconds"), ("stream.obs.control", "--help")],
)
def test_the_new_cli_entry_points_print_their_help_from_the_repo_root(module, option):
    result = subprocess.run(
        [sys.executable, "-m", module, "--help"],
        cwd=REPO,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert option in result.stdout


_DISABLED_PROBE = """
import os, runpy, socket, subprocess

def _blocked(*args, **kwargs):
    raise AssertionError("a real side effect while a disabled service starts")

socket.socket.connect = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
subprocess.Popen = _blocked
os.environ[{flag!r}] = "0"
runpy.run_module({package!r}, run_name="__main__", alter_sys=True)
"""


@pytest.mark.parametrize(
    "package, flag",
    [
        ("stream.director", "DIRECTOR_ENABLED"),
        ("stream.broadcast", "BROADCAST_ENABLED"),
        # the real main() runs end to end: the recorder is off by default and says so
        ("ingestion.liquidations", "LIQUIDATION_RECORDER_ENABLED"),
    ],
)
def test_a_disabled_service_started_through_its_package_exits_clean_without_io(
    package, flag
):
    """The real `main()` runs end to end: it logs that it is off and returns 0, before
    any OBS, YouTube, database or network call."""
    result = subprocess.run(
        [sys.executable, "-c", _DISABLED_PROBE.format(package=package, flag=flag)],
        cwd=REPO,
        env={**_neutral_env(), "DATABASE_URL": "postgresql://nobody:x@127.0.0.1:1/none"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "disabled" in result.stdout.lower(), result.stdout + result.stderr


# The cron path (P5). Cron runs `cd <repo> && sg docker -c 'BACKUP_TRIGGER=cron
# <repo>/scripts/backup_postgres.sh'`: the file itself (shebang, +x), with an absolute
# path. The shim must hand the real script a $0 whose `dirname/..` is the repo root,
# or its `cd` and the relative `backups/` and `ops/backup_prune.py` land elsewhere.
# SAFETY: a copy of the layout under tmp_path and a fake `docker` first on PATH (it
# records its argv and cwd and answers pg_dump / pg_restore); the real docker, Postgres
# and the repo's own backups/ are never reached.
_FAKE_DOCKER = """#!/usr/bin/env bash
echo "docker $* [cwd=$PWD]" >> "$FAKE_DOCKER_LOG"
case "$*" in
  *pg_dump*) printf 'PGDMP'; head -c 4096 /dev/zero; exit 0 ;;
  *pg_restore*) cat > /dev/null; echo "; 1; 1259 16384 TABLE public t"; exit 0 ;;
esac
echo "fake docker: unexpected call: $*" >&2
exit 99
"""


@pytest.mark.parametrize(
    "entry", ["scripts/backup_postgres.sh", "ops/backup_postgres.sh"]
)
def test_the_cron_path_runs_the_backup_from_any_cwd(entry, tmp_path):
    import json
    import shutil

    repo = tmp_path / "repo"
    layout = (
        "scripts/backup_postgres.sh",
        "ops/backup_postgres.sh",
        "ops/backup_prune.py",
    )
    for rel in layout:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, repo / rel)  # copy2 keeps the +x bit
    (repo / "docker-compose.yml").write_text("services: {}\n")
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    fake = fakebin / "docker"
    fake.write_text(_FAKE_DOCKER)
    fake.chmod(0o755)
    log = tmp_path / "docker.log"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    result = subprocess.run(
        [str(repo / entry)],  # the file itself, as cron runs it
        cwd=elsewhere,
        env={
            **os.environ,
            "PATH": f"{fakebin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_DOCKER_LOG": str(log),
            "BACKUP_TRIGGER": "cron",
            "DOCKER_HOST": "unix:///nonexistent",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    calls = log.read_text().splitlines()
    assert any("pg_dump" in c for c in calls) and any("pg_restore" in c for c in calls)
    # the fake ran, in the repo root, whichever cwd cron started in
    assert all(f"[cwd={repo.resolve()}]" in c for c in calls), calls
    status = json.loads((repo / "backups" / "last_status.json").read_text())
    assert status["ok"] is True and status["trigger"] == "cron", status
    assert len(list((repo / "backups").glob("market_data_*.dump"))) == 1
    assert not (elsewhere / "backups").exists()
