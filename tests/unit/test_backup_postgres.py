"""KI-049 — the nightly backup wrote a zero-byte dump under a reassuring name.

Two halves, tested at the level each one lives at:

* the **shell** owns the ordering bug — `> "$OUT"` truncates the destination
  before `pg_dump` has said a word, so any failure leaves an empty file with a
  correct name. Those tests run the real script against a fake `docker` and
  assert on what is left in the directory afterwards.
* the **retention rule** owns the amplification — pruning by mtime deletes good
  dumps while failing nights keep writing empty ones. That rule is pure Python
  and unit-tested here.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.backup_prune import dumps_to_prune, is_verified_dump, main

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "backup_postgres.sh"

# The first bytes pg_dump -Fc writes. A file that does not start with these is
# not a custom-format archive, whatever its name says.
PGDMP = b"PGDMP\x01\x0f\x00\x04\x08\x01\x01\x00\x01\x00\x00"


# --------------------------------------------------------------------------
# the shell: what is left in backups/ when the dump does not happen
# --------------------------------------------------------------------------


def _fake_docker(bin_dir: Path, *, dump_exit=0, dump_bytes=b"", restore_exit=0):
    """A `docker` that answers the two calls the script makes.

    `pg_dump` writes `dump_bytes` to stdout and exits `dump_exit`;
    `pg_restore` exits `restore_exit`. Anything else is a hard failure, so a
    script that starts calling something new cannot pass by accident.
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    payload = bin_dir / "payload.bin"
    payload.write_bytes(dump_bytes)
    fake = bin_dir / "docker"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in\n'
        "  *pg_dump*)\n"
        f'    cat "{payload}"\n'
        f"    exit {dump_exit} ;;\n"
        "  *pg_restore*)\n"
        "    cat > /dev/null\n"
        '    echo ";     1; 1259 16384 TABLE public price_bars market_data"\n'
        f"    exit {restore_exit} ;;\n"
        "esac\n"
        'echo "fake docker: unexpected call: $*" >&2\n'
        "exit 99\n"
    )
    fake.chmod(0o755)
    return fake


def _break_python(bin_dir: Path):
    """A `python3` that always fails.

    The status file is written by a heredoc. Cron runs this script via
    `sg docker -c '<abs path>'`, which does not source a profile — the same
    environment gap that produced KI-017 — so "python3 is not there" is a real
    state, and it must not take the failure REPORT down with it.
    """
    broken = bin_dir / "python3"
    broken.write_text("#!/usr/bin/env bash\necho 'no python here' >&2\nexit 127\n")
    broken.chmod(0o755)


def _run_backup(
    tmp_path: Path, *, from_elsewhere=False, python_broken=False, **fake
) -> subprocess.CompletedProcess:
    """Run the real script in a throwaway copy of the repo layout."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, repo / "scripts" / SCRIPT.name)
    shutil.copy(REPO / "scripts" / "backup_prune.py", repo / "scripts")
    (repo / "docker-compose.yml").write_text("services: {}\n")

    bin_dir = tmp_path / "bin"
    _fake_docker(bin_dir, **fake)

    if python_broken:
        _break_python(bin_dir)

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        ["bash", str(repo / "scripts" / SCRIPT.name)],
        capture_output=True,
        text=True,
        env=env,
        # Cron runs `cd <repo> && sg docker -c '<absolute path>'`; the script's
        # own `cd "$(dirname "$0")/.."` is what bridges any other cwd, and
        # nothing pinned that until this argument existed.
        cwd=tmp_path if from_elsewhere else repo,
        timeout=60,
    )


def _dumps(tmp_path: Path):
    return sorted((tmp_path / "repo" / "backups").glob("market_data_*"))


def test_a_dump_that_succeeds_lands_under_its_final_name(tmp_path):
    result = _run_backup(tmp_path, dump_bytes=PGDMP + b"\x00" * 4096)

    assert result.returncode == 0, result.stderr
    names = [p.name for p in _dumps(tmp_path)]
    assert len(names) == 1, names
    assert names[0].startswith("market_data_") and names[0].endswith(".dump")


def test_a_failed_pg_dump_leaves_no_file_at_all(tmp_path):
    """The KI itself: `service "postgres" is not running` produced a 0-byte
    dump with a correct name, four nights running."""
    result = _run_backup(tmp_path, dump_exit=1)

    assert result.returncode != 0
    assert _dumps(tmp_path) == []


def test_an_empty_dump_is_never_kept(tmp_path):
    """pg_dump can exit 0 and still have written nothing worth keeping."""
    result = _run_backup(tmp_path, dump_bytes=b"")

    assert result.returncode != 0
    assert _dumps(tmp_path) == []


def test_an_unreadable_archive_is_never_kept(tmp_path):
    """Non-zero size is not integrity — the archive has to parse."""
    result = _run_backup(tmp_path, dump_bytes=b"not an archive", restore_exit=1)

    assert result.returncode != 0
    assert _dumps(tmp_path) == []


def test_failure_is_recorded_where_something_can_read_it(tmp_path):
    """`set -e` aborted before the log line, so the only trace of four failed
    nights was an absence. Failure now writes a status file."""
    _run_backup(tmp_path, dump_exit=1)

    status_file = tmp_path / "repo" / "backups" / "last_status.json"
    status = json.loads(status_file.read_text())
    assert status["ok"] is False
    assert status["stamp"]
    assert status["error"]


def test_success_is_recorded_too(tmp_path):
    """A status file that is only written on failure cannot answer 'is the
    backup healthy right now', which is the question that went unasked for 12
    days."""
    _run_backup(tmp_path, dump_bytes=PGDMP + b"\x00" * 4096)

    status_file = tmp_path / "repo" / "backups" / "last_status.json"
    status = json.loads(status_file.read_text())
    assert status["ok"] is True
    assert status["bytes"] > 0
    assert status["path"].endswith(".dump")


def test_a_failed_run_leaves_the_previous_good_dump_alone(tmp_path):
    """The dangerous version of this bug: a failing night that also prunes."""
    _run_backup(tmp_path, dump_bytes=PGDMP + b"\x00" * 4096)
    good = _dumps(tmp_path)
    assert len(good) == 1

    _run_backup(tmp_path, dump_exit=1)

    assert [p.name for p in _dumps(tmp_path)] == [good[0].name]


# --------------------------------------------------------------------------
# the retention rule: keep the newest N *verified* dumps
# --------------------------------------------------------------------------


def _dump_file(directory: Path, name: str, body: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(body)
    return path


@pytest.mark.parametrize("tag,body,expected", [
    pytest.param("a", b"", False, id="a_zero_byte_file_is_not_a_verified_dump"),
    pytest.param("b", b"service \"postgres\" is not running\n" * 100, False,
                 id="a_file_without_the_archive_magic_is_not_a_verified_dump"),
    pytest.param("c", PGDMP + b"\x00" * 4096, True,
                 id="a_custom_format_archive_is_a_verified_dump"),
])
def test_is_verified_dump_checks(tmp_path, tag, body, expected):
    path = _dump_file(tmp_path, f"market_data_{tag}.dump", body)
    assert bool(is_verified_dump(path)) is expected


@pytest.mark.parametrize("files,keep,expected", [
    pytest.param(
        [
            (f"market_data_2026-08-{d:02d}.dump", None, 1_700_000_000 + i)
            for i, d in enumerate((10, 11, 12, 13))
        ],
        2, ["market_data_2026-08-10.dump", "market_data_2026-08-11.dump"],
        id="only_the_newest_verified_dumps_are_kept",
    ),
    # 15-failed-nights scenario: empty dumps must not push good ones out of
    # the keep window that protects them.
    pytest.param(
        [("market_data_old.dump", None, 1_700_000_000)]
        + [(f"market_data_empty_{d}.dump", b"", 1_700_001_000 + d) for d in range(3)],
        2, [f"market_data_empty_{d}.dump" for d in range(3)],
        id="an_unverified_dump_never_counts_toward_the_keep_quota",
    ),
    pytest.param(
        [(f"market_data_{d}.dump", None, None) for d in (10, 11)], 14, [],
        id="fewer_verified_dumps_than_the_quota_prunes_none_of_them",
    ),
    pytest.param(
        [("backup.log", b"[backup] ...\n", None), ("last_status.json", b"{}", None)],
        1, [], id="pruning_ignores_files_that_are_not_dumps",
    ),
    # Script writes to `.dump.part` and renames on success; a concurrent prune
    # must not delete the run in progress.
    pytest.param(
        [
            ("market_data_now.dump.part", b"", None),
            ("market_data_old.dump", None, None),
        ],
        1, [], id="a_partial_dump_in_flight_is_never_pruned",
    ),
])
def test_dumps_to_prune_retention(tmp_path, files, keep, expected):
    valid = PGDMP + b"\x00" * 99
    for name, body, mtime in files:
        path = _dump_file(tmp_path, name, valid if body is None else body)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
    assert sorted(p.name for p in dumps_to_prune(tmp_path, keep=keep)) == expected


@pytest.mark.parametrize("keep", [0, -1])
def test_a_nonsensical_keep_prunes_nothing(tmp_path, keep):
    """A misconfigured KEEP must fail safe: never 'keep zero backups'."""
    _dump_file(tmp_path, "market_data_a.dump", PGDMP + b"\x00" * 99)

    assert dumps_to_prune(tmp_path, keep=keep) == []


def test_the_script_finds_its_own_repo_from_any_directory(tmp_path):
    """Cron invokes it by absolute path, not from the repo root."""
    result = _run_backup(
        tmp_path, from_elsewhere=True, dump_bytes=PGDMP + b"\x00" * 4096
    )

    assert result.returncode == 0, result.stderr
    assert len(_dumps(tmp_path)) == 1
    assert list(tmp_path.glob("*.dump")) == [], "wrote into the caller's cwd"


def test_a_failure_is_still_announced_when_the_status_file_cannot_be_written(tmp_path):
    """The status file is a python heredoc, so it has a dependency the rest of
    the failure path does not. If writing it takes the report down with it, a
    failed night is once again traceable only by absence — KI-049 restored by
    its own fix."""
    result = _run_backup(tmp_path, dump_exit=1, python_broken=True)

    assert result.returncode != 0
    assert "[backup] FAILED" in result.stderr
    assert _dumps(tmp_path) == [], "and the half-written dump is still cleaned up"


def test_the_status_file_says_how_the_run_was_started(tmp_path):
    """A hand-run and the 03:10 cron leave the same file. Anything reading it
    for freshness — the `/health` field this KI defers — would otherwise treat
    a manual run as a successful nightly."""
    _run_backup(tmp_path, dump_bytes=PGDMP + b"\x00" * 4096)
    status_file = tmp_path / "repo" / "backups" / "last_status.json"

    assert json.loads(status_file.read_text())["trigger"] == "unknown"


@pytest.mark.parametrize("extra_args,doomed_survives", [
    # --dry-run is the gate used before pointing this at real backups.
    pytest.param(["--dry-run"], True, id="a_dry_run_deletes_nothing"),
    # The other half: the flag has to make a difference.
    pytest.param(
        [], False, id="without_dry_run_the_unverified_file_is_actually_deleted",
    ),
])
def test_main_dry_run_flag(tmp_path, extra_args, doomed_survives):
    keep_me = _dump_file(tmp_path, "market_data_a.dump", PGDMP + b"\x00" * 99)
    doomed = _dump_file(tmp_path, "market_data_b.dump", b"")
    main([str(tmp_path), "--keep", "1", *extra_args])
    assert keep_me.exists()
    assert doomed.exists() is doomed_survives
