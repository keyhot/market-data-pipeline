"""The hidden run against a real Postgres (Sprint 25 T6): the store keeps the first
row, the judge answers what can be answered, and nothing on air can see any of it.

Writes to a throwaway database only (tests/integration/conftest.py)."""

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from core.contracts import health, signals
from core.db.pool import get_pool
from model import move_size as ms
from model import repo, size_shadow
from world.resolver import resolve_pending

ROOT = Path(__file__).resolve().parents[2]
SYMBOL = "BTCUSDT"  # a coin with a rule; the database is a throwaway one
T0 = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def empty_tables(monkeypatch):
    monkeypatch.setenv("POSTGRES_WRITE_ENABLED", "1")
    wipe()
    yield
    wipe()


def wipe():
    with get_pool().connection() as conn:
        for name in ("size_guesses", "price_bars", "signals", "world_events"):
            conn.execute(f"DELETE FROM {name} WHERE symbol = %s", (SYMBOL,))


def rows(query, *params):
    with get_pool().connection() as conn:
        return conn.execute(query, params).fetchall()


def put_bar(stamp, close, volume=1.0):
    with get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO price_bars (symbol, bar_timestamp, interval, close, volume)"
            " VALUES (%s, %s, '1m', %s, %s)", (SYMBOL, stamp, close, volume))


def put_week(seed=0):
    """A week of 1m bars; returns the moment five seconds after the last closed."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(0, 4e-4, ms.HISTORY_BARS)
    close = np.round(50_000 * np.exp(np.cumsum(steps)), 2)
    stamps = [T0 + timedelta(minutes=i) for i in range(len(close))]
    with get_pool().connection() as conn, conn.cursor() as cur:
        with cur.copy("COPY price_bars (symbol, bar_timestamp, interval, close, volume)"
                      " FROM STDIN") as copy:
            for stamp, price in zip(stamps, close, strict=True):
                copy.write_row((SYMBOL, stamp, "1m", float(price), 1.0))
    return stamps[-1] + timedelta(seconds=65)


def a_guess(minute=0, **changes):
    return {"symbol": SYMBOL, "guess_timestamp": T0 + timedelta(minutes=minute),
            "rule_version": "v", "horizon_minutes": 15, "chance_big": 0.8,
            "cutoff": 0.2, "usual": 0.001, "close": 100.0, "confident": True,
            "published": True, **changes}


def test_the_first_row_for_a_minute_stands():
    repo.write_size_guess(a_guess(chance_big=0.8))
    repo.write_size_guess(a_guess(chance_big=0.1, published=False))
    assert rows("SELECT chance_big, published, resolved_at, big FROM size_guesses") == [
        (0.8, True, None, None)]


def test_a_number_comes_back_as_it_was_written():
    usual, chance = 0.0012345678901234567, 0.7123456789012345
    repo.write_size_guess(a_guess(usual=usual, chance_big=chance))
    assert rows("SELECT usual, chance_big FROM size_guesses") == [(usual, chance)]


def test_the_last_published_guess_is_per_coin_and_skips_held_ones():
    repo.write_size_guess(a_guess(0))
    repo.write_size_guess(a_guess(3, published=False))
    repo.write_size_guess(a_guess(5, symbol="ETHUSDT"))
    try:
        assert repo.last_published(SYMBOL) == T0
        assert repo.last_published("NOSUCH") is None
    finally:
        with get_pool().connection() as conn:
            conn.execute("DELETE FROM size_guesses WHERE symbol = 'ETHUSDT'")


def test_only_a_traded_bar_at_the_horizon_answers_a_guess():
    for minute in (0, 1, 2):
        repo.write_size_guess(a_guess(minute))
    put_bar(T0 + timedelta(minutes=14), 105.0)            # not the horizon of any
    put_bar(T0 + timedelta(minutes=15), 100.05)           # quiet for minute 0
    put_bar(T0 + timedelta(minutes=16), 101.0, volume=0)  # nobody traded: minute 1
    assert size_shadow.judge_sizes() == {"rows": 1}       # minute 2: no bar
    answered = rows("SELECT guess_timestamp, big, move, resolved_at IS NOT NULL"
                    " FROM size_guesses WHERE resolved_at IS NOT NULL")
    assert answered == [(T0, False, pytest.approx(0.0005), True)]


def test_an_answer_is_given_once():
    repo.write_size_guess(a_guess())
    put_bar(T0 + timedelta(minutes=15), 101.0)
    assert size_shadow.judge_sizes() == {"rows": 1}
    before = rows("SELECT * FROM size_guesses")
    assert size_shadow.judge_sizes() == {"rows": 0}
    repo.write_size_answers([{**a_guess(), "move": 0.0, "big": False}])
    assert rows("SELECT * FROM size_guesses") == before


def test_guesses_that_can_never_be_answered_do_not_block_the_others():
    # 1,200 guesses whose bar never came, then one that has it.
    with get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO size_guesses (symbol, guess_timestamp, rule_version,"
            " horizon_minutes, chance_big, cutoff, usual, close, confident, published)"
            " SELECT %s, %s::timestamptz + n * interval '1 minute', 'v', 15, 0.8, 0.2,"
            " 0.001, 100, true, false FROM generate_series(0, 1199) n", (SYMBOL, T0))
    repo.write_size_guess(a_guess(5000))
    put_bar(T0 + timedelta(minutes=5015), 101.0)
    assert size_shadow.judge_sizes() == {"rows": 1}


# --- hidden -----------------------------------------------------------------------

def on_air():
    """Everything the pages, the record, the title, the resolver, the salience rules
    and the liveness check can learn from the database about the robot."""
    coins = [SYMBOL, "ETHUSDT"]
    return {
        "signals": signals.get_signals(SYMBOL, "1m"),
        "accuracy": signals.get_all_signal_accuracy(coins),
        "record": signals.get_model_accuracy(coins),
        "title": signals.get_signal_record(),
        "queue": signals.get_unresolved_signals(),
        "open": signals.get_open_calls(coins),
        "judged": signals.get_judged_calls(coins),
        "liveness": health.world_liveness_times(5.0),
        "signal_rows": rows("SELECT count(*) FROM signals"),
        "events": rows("SELECT count(*) FROM world_events"),
    }


def test_nothing_on_air_can_see_the_hidden_run(monkeypatch):
    version, rules = size_shadow.load_rules()
    always = {s: {**r, "cutoff": 0.0} for s, r in rules.items()}
    monkeypatch.setattr(size_shadow, "load_rules", lambda: (version, always))
    now = put_week()
    before = on_air()
    assert size_shadow.guess_size(SYMBOL, now=now)["rows"] == 1
    assert rows("SELECT published FROM size_guesses") == [(True,)]
    assert on_air() == before
    newest = now - timedelta(seconds=65)
    put_bar(newest + timedelta(minutes=15), 50_000.0)
    assert size_shadow.judge_sizes() == {"rows": 1}
    assert resolve_pending(now=now + timedelta(hours=1)) == []
    assert on_air() == before


def test_the_view_above_does_notice_a_real_signal():
    before = on_air()
    signals.upsert_signals([{
        "symbol": SYMBOL, "interval": "1m", "signal_timestamp": T0,
        "model_version": "v", "horizon_bars": 15, "direction": "up",
        "probability": 0.6}])
    after = on_air()
    assert {k for k in before if before[k] != after[k]} >= {
        "signals", "title", "queue", "open", "liveness", "signal_rows"}


# --- the migration ------------------------------------------------------------------

def shape(conn):
    return {
        "columns": conn.execute(
            "SELECT column_name, data_type, is_nullable, column_default"
            " FROM information_schema.columns WHERE table_name = 'size_guesses'"
            " ORDER BY ordinal_position").fetchall(),
        "indexes": conn.execute(
            "SELECT indexname, indexdef FROM pg_indexes"
            " WHERE tablename = 'size_guesses' ORDER BY 1").fetchall(),
        "checks": conn.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE conrelid = 'size_guesses'::regclass ORDER BY 1").fetchall(),
    }


def test_the_migration_gives_an_old_database_the_table_of_a_new_one():
    migrate_an_old_database(ledger=True)


def test_the_migration_works_without_the_ledger_table():
    migrate_an_old_database(ledger=False)


def migrate_an_old_database(ledger):
    name = f"mdp_test_size_{uuid.uuid4().hex[:10]}"
    server = os.environ["MDP_TEST_DATABASE_URL"]
    migration = (ROOT / "db/migrations/migrate_020.sql").read_text()
    with get_pool().connection() as conn:
        fresh = shape(conn)
    assert fresh["columns"]
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(make_conninfo(server, dbname=name),
                                 autocommit=True) as old:
                old.execute((ROOT / "db/init.sql").read_text())
                old.execute("DROP TABLE size_guesses")
                old.execute("DELETE FROM schema_migrations WHERE version = '020'")
                if not ledger:
                    old.execute("DROP TABLE schema_migrations")
                old.execute(migration)
                old.execute(migration)  # safe to run twice
                assert shape(old) == fresh
                if ledger:
                    assert old.execute("SELECT count(*) FROM schema_migrations"
                                       " WHERE version = '020'").fetchone() == (1,)
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(name)))


def test_a_guess_from_the_store_equals_one_from_the_frame():
    now = put_week(seed=2)
    size_shadow.guess_size(SYMBOL, now=now)
    stored = rows("SELECT bar_timestamp, close, volume FROM price_bars"
                  " WHERE symbol = %s ORDER BY 1", SYMBOL)
    frame = pd.DataFrame(stored, columns=["timestamp", "close", "volume"])
    want = ms.guess(frame, size_shadow.load_rules()[1][SYMBOL])
    ((chance, usual),) = rows("SELECT chance_big, usual FROM size_guesses")
    assert chance == pytest.approx(want["chance_big"], abs=1e-12)
    assert usual == pytest.approx(want["usual"], abs=1e-12)


def test_the_replay_check_reads_what_the_run_wrote():
    from scripts import size_shadow_check as check

    now = put_week(seed=3)
    size_shadow.guess_size(SYMBOL, now=now)
    newest = now - timedelta(seconds=65)
    put_bar(newest + timedelta(minutes=15), 50_000.0)
    version, rules = size_shadow.load_rules()
    stored = check.load_rows(SYMBOL, version)
    bars = check.load_bars(SYMBOL, stored.index[0] - timedelta(days=7))
    assert len(bars) == ms.HISTORY_BARS + 1
    size_shadow.judge_sizes()
    stored = check.load_rows(SYMBOL, version)
    result = check.parity(stored, bars, rules[SYMBOL])
    assert result["same"] and result["rows"] == 1
