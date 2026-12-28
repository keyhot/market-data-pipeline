"""Restructure P9: the <group>.public modules re-export, and only re-export.

Each name must be the very object its defining module holds (a wrapper would change
what a patch on the defining module reaches), and a public module may hold nothing
but imports, a docstring and `__all__` (the design: "no logic")."""

import ast
import importlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PUBLIC = ["ingestion", "world", "model", "stream", "scheduler"]

DEFINING = {
    "ingestion": {
        "BinanceKlineIngester": "ingestion.binance_ws",
        "crypto_watchlist_symbols": "ingestion.binance_ws",
        "ws_ingest_enabled": "ingestion.binance_ws",
        "get_fear_greed": "ingestion.fear_greed",
        "fetch_events": "ingestion.event_fetcher",
        "get_crypto_provider": "ingestion.factory",
        "get_default_provider": "ingestion.factory",
        "fetch_ticker": "ingestion.fetcher",
        "fetch_ticker_async": "ingestion.fetcher",
        "fetch_news": "ingestion.news_fetcher",
        "CsvNewsStore": "ingestion.news_store",
        "csv_write_enabled": "ingestion.raw_files",
        "raw_data_path": "ingestion.raw_files",
        "raw_event_path": "ingestion.raw_files",
        "save_csv": "ingestion.raw_files",
        "write_events": "ingestion.repo",
        "write_news": "ingestion.repo",
        "write_price_bars": "ingestion.repo",
    },
    "world": {
        "record_model_events": "world.events",
        "record_salient_events": "world.events",
        "world_liveness": "world.liveness",
        "glow_chart_overlaps": "world.plate",
        "load_manifest": "world.plate",
        "watchlist_disagreements": "world.plate",
        "waiting_facts": "world.captions",
        "daylight_for": "world.daylight",
        "attach_reactions": "world.reactions",
        "record_beat": "world.renderer_health",
        "renderer_status": "world.renderer_health",
        "resolve_pending": "world.resolver",
        "build_room_block": "world.room",
        "stage_event": "world.room",
        "KNOWN_EVENT_TYPES": "world.salience",
        "salience_enabled": "world.salience",
        "LOG_EVENTS": "world.screens",
        "LOG_TITLE": "world.screens",
        "log_column": "world.screens",
        "GENERIC_TIER_CUTS": "world.state",
        "is_degraded_stream_event": "world.state",
        "project_state": "world.state",
        "tier_cuts": "world.state",
        "tier_of_js": "world.state",
        "record_trader_events": "world.trader_events",
        "trader_book": "world.trader_events",
        "trader_mirror_enabled": "world.trader_events",
    },
    "model": {
        "NoModelArtifact": "model.predict",
        "predict": "model.predict",
        "guess_size": "model.size_shadow",
        "judge_sizes": "model.size_shadow",
    },
    "scheduler": {
        "scheduler_enabled": "scheduler.service",
        "start_worker": "scheduler.worker",
        "stop_worker": "scheduler.worker",
        "worker_status": "scheduler.worker",
    },
    "stream": {},
}
MODULES = ["light", "monitors", "reactions", "text_layout", "visuals"]


@pytest.mark.parametrize("group", PUBLIC)
def test_every_public_name_is_the_defining_modules_own_object(group):
    public = importlib.import_module(f"{group}.public")
    want = DEFINING[group]
    extra = set() if group != "world" else set(MODULES)
    assert set(public.__all__) == set(want) | extra, "__all__ drifted from the table"
    for name, module in want.items():
        assert getattr(public, name) is getattr(importlib.import_module(module), name)
    for name in extra:
        assert getattr(public, name) is importlib.import_module(f"world.{name}")


@pytest.mark.parametrize("group", PUBLIC)
def test_a_public_module_holds_only_imports_a_docstring_and_all(group):
    tree = ast.parse((REPO / group / "public.py").read_text(encoding="utf-8"))
    for node in tree.body:
        is_doc = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        is_all = isinstance(
            node, (ast.Assign, ast.AnnAssign)
        ) and "__all__" in ast.unparse(node)
        assert isinstance(node, (ast.Import, ast.ImportFrom)) or is_doc or is_all, (
            f"{group}/public.py line {node.lineno}: {type(node).__name__}"
        )


def test_the_broadcast_alert_constant_has_one_definition():
    from core.contracts import broadcast_status
    from stream.broadcast import service

    assert (
        service.REFUSED_TRANSITION_ALERT_AT
        is broadcast_status.REFUSED_TRANSITION_ALERT_AT
    )
    assert broadcast_status.REFUSED_TRANSITION_ALERT_AT == 60
    text = (REPO / "ops" / "alerts" / "rules.py").read_text(encoding="utf-8")
    assert "from stream" not in text
