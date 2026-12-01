"""P7: `core.paths` is the one place that counts `__file__` parents.

The anchors moved from six modules into the kernel. What must not drift is the
file each one names, so each user is pinned to the kernel constant AND the
constant to the tracked layout, and the six users may not count parents again
(a second anchor is how a moved file silently reads another tree: design risk 2).
"""

import importlib.util
from pathlib import Path

import pytest

from core import paths
from core.db import migrations
from core.logging import LOGS_DIR as LOGGING_LOGS_DIR
from core.watchlist import DEFAULT_WATCHLIST_PATH
from stream.music import library
from world import plate

REPO = Path(__file__).resolve().parents[2]


def test_root_is_the_repository_root():
    assert paths.ROOT == REPO
    assert (paths.ROOT / "pyproject.toml").is_file()


@pytest.mark.parametrize(
    "anchor, relative",
    [
        ("DATA_DIR", "data"),
        ("LOGS_DIR", "logs"),
        ("CONFIG_DIR", "config"),
        ("STATIC_DIR", "api/static"),
        ("MIGRATIONS_DIR", "db/migrations"),
        ("ARTIFACTS_DIR", "model/artifacts"),
        ("BACKUPS_DIR", "backups"),
    ],
)
def test_each_anchor_is_its_directory_under_the_root(anchor, relative):
    assert getattr(paths, anchor) == REPO / relative


# ARTIFACTS_DIR is not here: `model/artifacts/` is gitignored runtime output, so
# a fresh checkout has no such directory. Its path is pinned by value in the
# test above (`test_each_anchor_is_its_directory_under_the_root`, the
# `ARTIFACTS_DIR-model/artifacts` case).
@pytest.mark.parametrize("anchor", ["CONFIG_DIR", "STATIC_DIR", "MIGRATIONS_DIR"])
def test_the_tracked_directories_exist(anchor):
    assert getattr(paths, anchor).is_dir()


def test_the_logs_dir_is_the_kernels():
    assert LOGGING_LOGS_DIR is paths.LOGS_DIR


def test_the_watchlist_default_is_the_shipped_file():
    assert DEFAULT_WATCHLIST_PATH == paths.CONFIG_DIR / "watchlist.yaml"
    assert DEFAULT_WATCHLIST_PATH.is_file()


def test_the_raw_data_root_is_the_data_dir():
    """Loaded fresh: the suite redirects `raw_files._DATA_ROOT` to a tmp dir."""
    spec = importlib.util.spec_from_file_location(
        "naming_unpatched", REPO / "ingestion" / "raw_files.py"
    )
    unpatched = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(unpatched)
    assert unpatched._DATA_ROOT == paths.DATA_DIR


def test_the_music_manifest_is_the_shipped_file():
    assert library.DEFAULT_MANIFEST == paths.CONFIG_DIR / "music_tracks.json"
    assert library.DEFAULT_MANIFEST.is_file()


def test_the_plate_manifest_is_read_through_the_kernel_V23():
    """V23: world/plate.py read api/static/ by counting its own `__file__` parents.
    It now names the same file through the kernel's STATIC_DIR."""
    assert plate.DEFAULT_MANIFEST_PATH == paths.STATIC_DIR / "world-plate-btc-eth.json"
    assert plate.DEFAULT_MANIFEST_PATH.is_file()


def test_the_migration_scan_dir_is_the_kernels_and_finds_the_ledger_versions():
    assert migrations.MIGRATIONS_DIR is paths.MIGRATIONS_DIR
    # the 9 rows of the live ledger (009, 012-019); later migrations only add
    versions = migrations.on_disk_versions()
    assert {"009", *(f"{n:03d}" for n in range(12, 20))} <= set(versions)
    assert versions == sorted(versions, key=int)


SWITCHED = [
    "core/logging.py",
    "core/watchlist.py",
    "core/db/migrations.py",
    "ingestion/raw_files.py",
    "stream/music/library.py",
    "world/plate.py",
]


@pytest.mark.parametrize("module", SWITCHED)
def test_a_switched_module_counts_no_parents_of_its_own(module):
    source = (REPO / module).read_text(encoding="utf-8")
    assert "__file__" not in source, module
    assert "core.paths" in source, module
