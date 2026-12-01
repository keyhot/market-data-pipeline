# tests/unit/test_writes.py
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import DEFAULT, patch

import pandas as pd
import pytest

from core.db import guard
from core.db.guard import (
    POSTGRES_WRITE_ENABLED_ENV,
    postgres_status,
    postgres_write_enabled,
    write_metrics,
)
from core.errors import StorageWriteError
from ingestion.repo import write_events, write_news, write_price_bars


@contextmanager
def _store():
    """The three upserts the writers call, mocked where they are looked up:
    `write_*` live in `ingestion.repo` and call the upserts through that module's
    globals, so that is the module to patch (not `core.db.guard`, not the old shim)."""
    with patch.multiple(
        "ingestion.repo",
        upsert_price_bars=DEFAULT,
        upsert_events_snapshot=DEFAULT,
        upsert_news=DEFAULT,
    ) as mocks:
        yield SimpleNamespace(**mocks)


@pytest.fixture(autouse=True)
def reset_counts():
    with guard._counts_lock:
        saved = dict(guard._counts)
        guard._counts.update(
            {"price_bars": 0, "corporate_events": 0, "news_items": 0, "errors": 0}
        )
    yield
    with guard._counts_lock:
        guard._counts.update(saved)


def _bars():
    return pd.DataFrame(
        {"Open": [1.0], "Close": [2.0]},
        index=pd.to_datetime(["2026-01-05"], utc=True),
    )


def test_flag_defaults_on_when_unset(monkeypatch):
    monkeypatch.delenv(POSTGRES_WRITE_ENABLED_ENV, raising=False)
    assert postgres_write_enabled() is True


def test_flag_explicit_off(monkeypatch):
    for value in ("0", "false", "no"):
        monkeypatch.setenv(POSTGRES_WRITE_ENABLED_ENV, value)
        assert postgres_write_enabled() is False


def test_write_is_noop_when_flag_disabled(monkeypatch):
    monkeypatch.setenv(POSTGRES_WRITE_ENABLED_ENV, "0")

    with _store() as store:
        write_price_bars("AAPL", _bars())

    store.upsert_price_bars.assert_not_called()
    assert write_metrics()["price_bars"] == 0


def test_write_counts_rows_when_enabled(monkeypatch):
    monkeypatch.setenv(POSTGRES_WRITE_ENABLED_ENV, "true")

    with _store() as store:
        store.upsert_price_bars.return_value = 5
        store.upsert_events_snapshot.return_value = 2
        store.upsert_news.return_value = 3
        write_price_bars("AAPL", _bars())
        write_events("AAPL", "dividends", _bars())
        write_news("AAPL", _bars())

    counts = write_metrics()
    assert counts["price_bars"] == 5
    assert counts["corporate_events"] == 2
    assert counts["news_items"] == 3
    assert counts["errors"] == 0


def test_write_failure_raises_storage_write_error(monkeypatch):
    monkeypatch.setenv(POSTGRES_WRITE_ENABLED_ENV, "true")

    with _store() as store:
        store.upsert_price_bars.side_effect = RuntimeError("db down")
        with pytest.raises(StorageWriteError):
            write_price_bars("AAPL", _bars())

    counts = write_metrics()
    assert counts["errors"] == 1
    assert counts["price_bars"] == 0


@pytest.mark.parametrize("flag, called, status", [
    pytest.param("0", False, {"enabled": False, "connected": None},
                 id="postgres_status_disabled_skips_ping"),
    pytest.param("1", True, {"enabled": True, "connected": True},
                 id="postgres_status_enabled_reports_ping"),
])
def test_postgres_status(monkeypatch, flag, called, status):
    monkeypatch.setenv(POSTGRES_WRITE_ENABLED_ENV, flag)

    with patch("core.db.guard.ping", return_value=True) as ping:
        assert postgres_status() == status

    assert ping.called is called


@pytest.mark.parametrize("enabled, connected, urls, ping_says, expected, calls", [
    # Writes on, ping already ran and succeeded inside postgres_status() —
    # readable() must not probe again (a second bounded connect-acquire wait
    # on the same request would blow the /health latency budget, KI-024).
    pytest.param(True, True, (), True, True, 0,
                 id="postgres_readable_reuses_a_known_connected_result"),
    pytest.param(True, False, (), True, False, 0,
                 id="postgres_readable_reuses_a_known_down_result"),
    # This is MINOR-3: writes off means postgres_status() never pinged, so
    # `connected` is None — unprobed, not unreachable. A read-only deployment
    # (writes off, database perfectly readable) must still get an answer.
    # DATABASE_URL set: this is the "database configured, writes off"
    # scenario, not the "no database at all" one below.
    pytest.param(False, None, ("postgresql://u:p@db:5432/d",), True, True, 1,
                 id="postgres_readable_probes_when_writes_are_disabled"),
    # The regression this closes: gating on readability (MINOR-3) meant
    # `ping()` ran even for genuine offline development with no database at
    # all — this module's own docstring says POSTGRES_WRITE_ENABLED=0 is
    # "for offline development without a database" — costing ~2s per
    # /health call where there had been none (measured 0.004-0.016s before,
    # ~2s after). DATABASE_URL unset is the signal: every deployed config
    # sets it explicitly, so unset means there is nothing to probe.
    pytest.param(False, None, (), True, False, 0,
                 id="postgres_readable_skips_the_probe_when_no_database_is_configured"),
    # DATABASE_URL set, or this is the no-database test above in disguise: the
    # autouse fixture unsets it, postgres_readable() returns False before
    # ping() is reached, and the fake ping below is never consulted.
    pytest.param(False, None, ("postgresql://u:p@db:5432/d",), False, False, 1,
                 id="postgres_readable_reports_unreachable_when_disabled_and_down"),
])
def test_postgres_readable(
    monkeypatch, enabled, connected, urls, ping_says, expected, calls
):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for url in urls:
        monkeypatch.setenv("DATABASE_URL", url)
    with patch("core.db.guard.ping", return_value=ping_says) as ping:
        state = {"enabled": enabled, "connected": connected}
        assert guard.postgres_readable(state) is expected
    assert ping.call_count == calls
