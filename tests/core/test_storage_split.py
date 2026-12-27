"""P8: the split of storage.postgres_store / storage.writes (design 4.5, 4.6).

Pins what the split must keep: the two narrow shims re-export the same function
objects (never copies), no moved name lives in two modules, and the write guard keeps
ONE shared state: a counter bumped through one import path is seen through the other.
"""

import ast
import logging
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

import api.routers.ops as ops_router
import core.contracts.health as health
import core.contracts.market as market
import core.contracts.now_playing as now_playing
import core.contracts.signals as signals
import core.contracts.world_events as world_events
import core.db.guard as guard
import core.db.sql as sql
import ingestion.repo as ingestion_repo
import scheduler.repo as scheduler_repo
import storage.postgres_store as old_store
import storage.writes as old_writes
import world.repo as world_repo
from core.errors import StorageWriteError
from stream.music import repo as music_repo

REPO = Path(__file__).resolve().parents[2]
NEW_MODULES = [
    "core/db/sql.py",
    "core/db/guard.py",
    "core/contracts/market.py",
    "core/contracts/signals.py",
    "core/contracts/world_events.py",
    "core/contracts/health.py",
    "core/contracts/now_playing.py",
    "ingestion/repo.py",
    "scheduler/repo.py",
    "world/repo.py",
    "stream/music/repo.py",
]


def _top_level_names(path: str) -> list[str]:
    names = []
    for node in ast.parse((REPO / path).read_text()).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets)
        elif isinstance(node, ast.AnnAssign):
            names.append(node.target.id)
    return names


@pytest.fixture(autouse=True)
def reset_counts(monkeypatch):
    monkeypatch.setenv(guard.POSTGRES_WRITE_ENABLED_ENV, "true")
    with guard._counts_lock:
        saved = dict(guard._counts)
        guard._counts.update({key: 0 for key in guard._counts})
    yield
    with guard._counts_lock:
        guard._counts.update(saved)


def _bars():
    return pd.DataFrame(
        {"Open": [1.0], "Close": [2.0]},
        index=pd.to_datetime(["2026-01-05"], utc=True),
    )


# --- one home per name --------------------------------------------------------


def test_no_top_level_name_is_defined_in_two_new_modules():
    seen: dict[str, str] = {}
    for path in NEW_MODULES:
        for name in _top_level_names(path):
            assert name not in seen, f"{name} is in {seen[name]} and {path}"
            seen[name] = path
    # the 56 old top-level names of the two files, plus `get_open_calls`
    # (Sprint 24 T28: the room's open-call read, in the signals contract)
    # and `get_judged_calls` (R2: the grid on its record screen)
    assert len(seen) == 58


def test_one_writer_tables_keep_their_writes_in_their_repo():
    assert hasattr(ingestion_repo, "upsert_price_bars")
    assert hasattr(scheduler_repo, "record_ingestion_run")
    assert hasattr(world_repo, "append_world_events_backfill")
    assert hasattr(music_repo, "set_now_playing")
    # and not in the shared kernel
    for module in (market, signals, world_events, health, now_playing, sql, guard):
        for name in (
            "upsert_price_bars",
            "record_ingestion_run",
            "set_now_playing",
            "append_world_events_backfill",
        ):
            assert not hasattr(module, name)


# --- the narrow shims ---------------------------------------------------------


def test_the_shims_re_export_the_same_function_objects():
    assert old_store.get_price_bars is market.get_price_bars
    assert old_store.get_signals is signals.get_signals
    assert old_writes.write_signals is signals.write_signals


def test_the_shims_export_only_the_names_the_design_names():
    assert sorted(old_store.__all__) == ["get_price_bars", "get_signals"]
    assert old_writes.__all__ == ["write_signals"]
    public_store = {n for n in vars(old_store) if not n.startswith("_")}
    public_writes = {n for n in vars(old_writes) if not n.startswith("_")}
    assert public_store == {"get_price_bars", "get_signals"}
    assert public_writes == {"write_signals"}
    assert not hasattr(old_store, "upsert_price_bars")
    assert not hasattr(old_writes, "write_price_bars")


# --- the write guard keeps one shared state -----------------------------------


def test_every_writer_goes_through_the_one_guard_function():
    assert ingestion_repo._write is guard._write
    assert signals._write is guard._write
    assert ops_router.write_metrics is guard.write_metrics
    assert ops_router.postgres_status is guard.postgres_status


def test_a_counter_bumped_through_ingestion_repo_is_seen_through_the_guard():
    with patch.object(ingestion_repo, "upsert_price_bars", return_value=3):
        ingestion_repo.write_price_bars("AAPL", _bars())
    assert guard.write_metrics()["price_bars"] == 3
    assert ops_router.write_metrics()["price_bars"] == 3


def test_a_counter_bumped_through_the_shim_is_seen_through_the_guard():
    with patch.object(signals, "upsert_signals", return_value=2):
        old_writes.write_signals([{"symbol": "BTCUSDT"}])
    assert guard.write_metrics()["signals"] == 2
    assert guard._counts["signals"] == 2


def test_the_error_counter_is_shared_between_the_paths_and_the_log_is_the_guards():
    with patch.object(signals, "upsert_signals", side_effect=RuntimeError("down")):
        with pytest.raises(StorageWriteError):
            old_writes.write_signals([{"symbol": "BTCUSDT"}])
    with patch.object(ingestion_repo, "upsert_news", side_effect=RuntimeError("down")):
        with pytest.raises(StorageWriteError):
            ingestion_repo.write_news("AAPL", _bars())
    assert guard.write_metrics()["errors"] == 2


def test_the_write_failure_is_logged_on_the_guards_own_logger(caplog):
    assert guard.logger.name == "core.db.guard"
    with caplog.at_level(logging.ERROR, logger=guard.logger.name):
        with patch.object(ingestion_repo, "upsert_news", side_effect=RuntimeError("x")):
            with pytest.raises(StorageWriteError):
                ingestion_repo.write_news("AAPL", _bars())
    assert [r.name for r in caplog.records] == ["core.db.guard"]
    assert caplog.records[0].getMessage() == "Postgres write failed"


def test_the_flag_off_writes_nothing_and_counts_nothing(monkeypatch):
    monkeypatch.setenv(guard.POSTGRES_WRITE_ENABLED_ENV, "0")
    with patch.object(ingestion_repo, "upsert_price_bars") as upsert:
        ingestion_repo.write_price_bars("AAPL", _bars())
    upsert.assert_not_called()
    assert guard.write_metrics()["price_bars"] == 0
