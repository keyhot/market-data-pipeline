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

Restructure P10: the four wrappers `scripts/{soak_report,stream_scene,measure_chair,
prepare_plate}.py` are retired (RETIRED below: the module that replaces each). The table
ENTRY_POINTS is final: every live entry point (the units, the cron line, the compose
commands and the Dockerfile CMD, the hand-run ops scripts) with the form the owner's
lines use after the merge sitting and the shim form used until P11, and how each form is
run to a stubbed main. Tests derive from it, and one test fails if a form has no probe.

Never `--help` the watchdog, director or broadcast service here: the watchdog has
no argparse, so any argv would start its real OBS loop. They get the import probe.
"""

import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parents[2]

class Form(NamedTuple):
    """One way to start an entry point, and how the tests run it to a stubbed main."""

    form: str  # a repo path ("ops/ops_alert.py"), "-m <module>" or "uvicorn <app>"
    probe: str  # script-main | module-main | disabled | help | shell | asgi
    module: str = ""  # script-main, module-main: the module whose main() is stubbed
    code: int = 0  # script-main, module-main: the exit status the stub must give
    flag: str = ""  # disabled: the env flag that switches the service off


# name -> (who runs it, the form after the owner's edit or merge, the shim form used
# until P11 or None). Probes: script-main runs the file as `__main__` with the module's
# main() stubbed; module-main does the same for `python -m`; disabled runs the real
# main with its enable flag off (it logs and returns 0 before any I/O); help is an
# argparse `--help` (parsed before any I/O); shell runs the script against a fake
# docker; asgi imports the app the way uvicorn does, without starting it. The
# script-main, module-main, disabled and asgi probes refuse sockets, DNS and Popen
# (script-main, module-main and disabled also exec; asgi also every psycopg connect, see
# _BLOCK_IO); a help probe only runs argparse, which exits before any I/O.
ENTRY_POINTS = {
    "ops-alert.service": (
        "fired by ops-alert.timer every 5 min",
        Form("ops/ops_alert.py", "help"),
        Form("scripts/ops_alert.py", "script-main", "ops.ops_alert", 3),
    ),
    "stream-director.service": (
        "Restart=always, started on 11-30 per the runbook",
        Form("-m stream.director", "module-main", "stream.director.service", 3),
        Form("director/service.py", "script-main", "stream.director.service", 3),
    ),
    "stream-broadcast.service": (
        "disabled",
        Form("-m stream.broadcast", "module-main", "stream.broadcast.service", 3),
        Form("broadcast/service.py", "script-main", "stream.broadcast.service", 3),
    ),
    "stream-music.service": (
        "disabled",
        Form("-m stream.music", "module-main", "stream.music.bed", 0),
        Form("scripts/music_bed.py", "script-main", "stream.music.bed", 0),
    ),
    "stream-watchdog.service": (
        "disabled; the main is reached through the package __getattr__ until P11",
        Form("-m stream.watchdog", "module-main", "stream.watchdog.__main__", 0),
        Form("scripts/stream_watchdog.py", "script-main", "stream.watchdog", 0),
    ),
    "cron 03:10 backup": (
        "host cron, BACKUP_TRIGGER=cron",
        Form("ops/backup_postgres.sh", "shell"),
        Form("scripts/backup_postgres.sh", "shell"),
    ),
    "compose liquidations": (
        "profile recorder; the new command only after the owner's rebuild",
        Form(
            "-m ingestion.liquidations", "disabled", flag="LIQUIDATION_RECORDER_ENABLED"
        ),
        Form(
            "scripts/liquidation_recorder.py",
            "script-main",
            "ingestion.liquidations.__main__",
            3,
        ),
    ),
    "compose director": (
        "profile director; the command is already `python -m stream.director`",
        Form("-m stream.director", "disabled", flag="DIRECTOR_ENABLED"),
        None,
    ),
    "compose broadcast": (
        "profile broadcast; the command is already `python -m stream.broadcast`",
        Form("-m stream.broadcast", "disabled", flag="BROADCAST_ENABLED"),
        None,
    ),
    "api and scheduler containers": (
        "Dockerfile CMD, unchanged by the restructure",
        Form("uvicorn api.main:app", "asgi"),
        None,
    ),
    "hand-run stream_ctl": (
        "documented in CLAUDE.md and the streaming-ops skill",
        Form("-m stream.obs.control", "help"),
        Form("scripts/stream_ctl.py", "script-main", "stream.obs.control", 3),
    ),
    "hand-run soak report": (
        "documented in the streaming runbook; no shim (P10 retired the wrapper)",
        Form("-m stream.soak_report", "help"),
        None,
    ),
}
# P10: the retired scripts/ wrappers and the module that replaces each
# (`python -m <module>`).
RETIRED = {
    "scripts/soak_report.py": "stream.soak_report",
    "scripts/stream_scene.py": "stream.obs.scene",
    "scripts/measure_chair.py": "tools.measure_chair",
    "scripts/prepare_plate.py": "tools.prepare_plate",
}


def _forms(probe=None):
    out = {}
    for _runner, new, shim in ENTRY_POINTS.values():
        for f in (new, shim):
            if f is not None and (probe is None or f.probe == probe):
                out.setdefault(f.form, f)
    return out


_SCRIPT_FORMS = [f for f in _forms() if f.endswith(".py")]
_SHELL_FORMS = [f for f in _forms("shell")]
# Old live paths that became one-file shims (P3, P5, P6; removed in P11, after the
# owner edits the units, the crontab and the compose command): old path -> its module.
SHIMS = {
    shim.form: shim.module
    for _r, _n, shim in ENTRY_POINTS.values()
    if shim is not None and shim.form.endswith(".py")
}
SHELL_SHIMS = {
    shim.form: new.form
    for _r, new, shim in ENTRY_POINTS.values()
    if shim is not None and shim.probe == "shell"
}
# the stream units and the compose recorder after the edit: `python -m <package>`
MODULE_ENTRYPOINTS = sorted(
    f[3:]
    for f, v in _forms().items()
    if f.startswith("-m ") and v.probe in ("module-main", "disabled")
)
SCRIPT_MAIN_ROWS = [(v.form, v.module, v.code) for v in _forms("script-main").values()]
MODULE_MAIN_ROWS = [
    (v.form[3:], v.module, v.code) for v in _forms("module-main").values()
]
DISABLED_ROWS = [(v.form[3:], v.flag) for v in _forms("disabled").values()]
HELP_SAFE = (
    "scripts/ops_alert.py",
    "ops/ops_alert.py",
    "scripts/music_bed.py",
    "scripts/stream_ctl.py",
)
MODULE_HELP_ROWS = [
    ("stream.music", "--poll-seconds"),
    ("stream.obs.control", "--help"),
    ("stream.soak_report", "--hours"),
]
# scripts/ files that stay thin wrappers over stream/ (the shims) and their module
WRAPPERS = dict(SHIMS)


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


@pytest.mark.parametrize("script", _SCRIPT_FORMS)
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


@pytest.mark.parametrize("script", _SHELL_FORMS)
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
        [sys.executable, "-m", "stream.soak_report", "--help"],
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
        for match in re.finditer(
            r"^ExecStart=\S*python\S*\s+(-m\s+\S+|\S+\.py)", text, re.M
        ):
            seen.add(" ".join(match.group(1).split()))
    missing = seen - set(_forms())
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


# The shims (P3, P5, P6): the watchdog and the music bed call main() bare (exit 0, as
# before the split); the others `sys.exit(main())`, so the unit sees the real exit code
# (the director and the broadcast manager exit 2 to make systemd restart them).
@pytest.mark.parametrize("script, module, exit_code", SCRIPT_MAIN_ROWS)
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


# `sys.exit(main())` for the director and the broadcast manager (2 = restart me); the
# music bed's main() returns None and raises SystemExit itself. The watchdog tail is a
# bare `_package.main()` (exit 0, as before the split), and `main` is reached through
# the package `__getattr__` (kept until P11, review finding 2): the stub sits on
# `stream.watchdog.__main__`, so the stream.watchdog row goes red if that lazy
# attribute is removed (the shim `scripts/stream_watchdog.py` needs it too).
@pytest.mark.parametrize("package, module, exit_code", MODULE_MAIN_ROWS)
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


@pytest.mark.parametrize("module, option", MODULE_HELP_ROWS)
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


# the real main() runs end to end: the service is off by its flag and says so
@pytest.mark.parametrize("package, flag", DISABLED_ROWS)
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


@pytest.mark.parametrize("entry", _SHELL_FORMS)
def test_the_cron_path_runs_the_backup_from_any_cwd(entry, tmp_path):
    import json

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


# --- the table is final and complete (P10) ------------------------------------------

_BLOCK_IO = """
import socket, subprocess

def _blocked(*args, **kwargs):
    raise AssertionError("a real side effect while probing an entry point")

socket.socket.connect = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
subprocess.Popen = _blocked
import psycopg, psycopg_pool

psycopg.connect = _blocked
psycopg.Connection.connect = classmethod(lambda cls, *a, **k: _blocked())
psycopg_pool.ConnectionPool.__init__ = _blocked
"""

_ASGI_PROBE = _BLOCK_IO + """
import uvicorn.importer

app = uvicorn.importer.import_from_string({target!r})
assert callable(app) and hasattr(app, "router"), "not an ASGI app"
"""

_ASGI_FORMS = list(_forms("asgi"))


@pytest.mark.parametrize("form", _ASGI_FORMS)
def test_the_api_container_cmd_imports_its_app_without_io(form):
    """The Dockerfile CMD (`uvicorn api.main:app`, the api and scheduler containers):
    the app imports the way uvicorn does it, with sockets, Popen and every psycopg
    connect refused and the database URL on a closed port. The server never starts."""
    env = {**_neutral_env(), "DATABASE_URL": "postgresql://nobody:x@127.0.0.1:1/none"}
    env.pop("MDP_TEST_DATABASE_URL", None)
    result = subprocess.run(
        [sys.executable, "-c", _ASGI_PROBE.format(target=form.split()[1])],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


_PROBED = {
    "script-main": {row[0] for row in SCRIPT_MAIN_ROWS},
    "module-main": {f"-m {row[0]}" for row in MODULE_MAIN_ROWS},
    "disabled": {f"-m {row[0]}" for row in DISABLED_ROWS},
    "help": {*HELP_SAFE, *(f"-m {module}" for module, _ in MODULE_HELP_ROWS)},
    "shell": set(_SHELL_FORMS),
    "asgi": set(_ASGI_FORMS),
}


@pytest.mark.parametrize("name", sorted(ENTRY_POINTS))
def test_every_form_of_a_table_row_has_its_probe(name):
    _runner, new, shim = ENTRY_POINTS[name]
    for form in (new, shim):
        if form is None:
            continue
        assert form.probe in _PROBED, f"{name}: unknown probe {form.probe!r}"
        assert form.form in _PROBED[form.probe], (
            f"{name}: {form.form} has no {form.probe} probe in this file"
        )
        if form.probe in ("script-main", "module-main"):
            assert form.module, f"{name}: say which module's main() the probe stubs"
        if form.probe == "disabled":
            assert form.flag, f"{name}: say which env flag switches the service off"
    if shim is not None:
        assert new.form != shim.form, f"{name}: the shim path is the old path"


def _command_form(words):
    """`python -m x` -> `-m x`, `python a/b.py` -> `a/b.py`, `uvicorn m:app ...`."""
    if words[:2] == ["python", "-m"]:
        return f"-m {words[2]}"
    if words[0] == "python":
        return words[1]
    return f"{words[0]} {words[1]}"


def test_the_table_covers_every_compose_command_and_the_dockerfile_cmd():
    import yaml

    forms = set(_forms())
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text())
    dockerfile = (REPO / "Dockerfile").read_text()
    cmd = json.loads(re.search(r"^CMD (\[.*\])$", dockerfile, re.M).group(1))
    assert _command_form(cmd) in forms, f"Dockerfile CMD {cmd} is not in the table"
    built = 0
    for name, service in compose["services"].items():
        if "build" not in service:  # an upstream image (postgres, freqtrade)
            continue
        built += 1
        command = service.get("command")
        words = shlex.split(command) if isinstance(command, str) else command
        form = _command_form(words) if words else _command_form(cmd)
        assert form in forms, f"compose service {name} runs {form!r}: not in the table"
    assert built >= 5, "the compose file lost services built from this repo"


@pytest.mark.skipif(shutil.which("crontab") is None, reason="no crontab binary")
def test_every_script_the_host_crontab_runs_is_in_the_table():
    result = subprocess.run(
        ["crontab", "-l"], capture_output=True, text=True, timeout=10
    )
    if result.returncode != 0:
        pytest.skip("no crontab for this user")
    active = "\n".join(
        line for line in result.stdout.splitlines() if not line.lstrip().startswith("#")
    )
    seen = set(
        re.findall(r"market-data-pipeline/((?:scripts|ops)/[\w./-]+\.sh)", active)
    )
    missing = seen - set(_forms())
    assert not missing, f"the crontab runs {sorted(missing)}: add it to the table"


@pytest.mark.parametrize("script, module", sorted(RETIRED.items()))
def test_a_retired_script_is_gone_and_its_module_replaces_it(script, module):
    import importlib.util

    assert not (REPO / script).exists(), f"{script} was retired in P10"
    assert importlib.util.find_spec(module) is not None, f"{module} must exist"
    imported = importlib.import_module(module)  # a leaf that cannot import fails here
    if module != "stream.obs.scene":  # the scene spec never had a CLI
        assert callable(imported.main), f"{module}: no main() behind `python -m`"


def test_the_watchdog_package_exports_only_the_lazy_main_until_p11():
    """P10 removed the P4 re-exports; `main` stays, resolved through `__getattr__`,
    because `__main__.py`'s tail and `scripts/stream_watchdog.py` call it (P11)."""
    tree = ast.parse((REPO / "stream/watchdog/__init__.py").read_text())
    module_level = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert module_level == [], "the package re-exports again: import from the submodule"
    exported = next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign) and n.targets[0].id == "__all__"
    )
    assert exported == ["main"]
    assert any(
        isinstance(n, ast.FunctionDef) and n.name == "__getattr__" for n in tree.body
    )
    # in a fresh interpreter (no test has imported a submodule yet) the package has no
    # attribute at all: every removed name fails, and `main` only appears on lookup
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import stream.watchdog as m; "
            "print([n for n in dir(m) if not n.startswith('__')])",
        ],
        cwd=REPO,
        env=_neutral_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]", result.stdout
