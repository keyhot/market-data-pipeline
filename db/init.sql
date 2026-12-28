-- L2 storage schema — applied automatically on first container boot via
-- docker-entrypoint-initdb.d. Source of truth: docs/postgres-schema-spike.md.
-- Re-applying requires an empty data volume (docker compose down -v).

CREATE TABLE price_bars (
    symbol        TEXT        NOT NULL,
    bar_timestamp TIMESTAMPTZ NOT NULL,
    interval      TEXT        NOT NULL,          -- bar granularity: '1d', '1h', ...
    open          NUMERIC(18, 6),
    high          NUMERIC(18, 6),
    low           NUMERIC(18, 6),
    close         NUMERIC(18, 6),
    volume        NUMERIC(28, 8),                -- fractional for crypto base-asset volume

    fetched_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, bar_timestamp, interval)
);

-- Training reads: "all 1d bars for AAPL ordered by time" — covered by the PK.
-- Cross-symbol scans by date benefit from the reverse index:
CREATE INDEX idx_price_bars_time ON price_bars (interval, bar_timestamp);

CREATE TABLE corporate_events (
    symbol     TEXT        NOT NULL,
    event_date DATE        NOT NULL,
    event_type TEXT        NOT NULL,             -- 'dividends' | 'splits'
    value      NUMERIC(18, 6) NOT NULL,          -- dividend amount / split ratio
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, event_date, event_type)
);

CREATE TABLE news_items (
    id           TEXT        NOT NULL,           -- provider uuid
    symbol       TEXT        NOT NULL,           -- same story can tag many symbols
    title        TEXT        NOT NULL,
    publisher    TEXT,
    url          TEXT,
    published_at TIMESTAMPTZ,
    summary      TEXT,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id, symbol)
);

CREATE INDEX idx_news_symbol_time ON news_items (symbol, published_at DESC);

-- Scheduler observability outlives process restarts (replaced
-- data/scheduler_state.json in Sprint 7 — see
-- storage/postgres_store.latest_success_times()).
CREATE TABLE ingestion_runs (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id      TEXT        NOT NULL,            -- 'ticker:AAPL:1d'
    started_at  TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    status      TEXT        NOT NULL,            -- 'success' | 'error' | 'skipped'
    rows_written INTEGER,
    error       TEXT
);

-- Model plane (Sprint 9): one row per prediction. resolved_at/outcome are
-- filled by the Sprint 10 resolver; signals is the only model/world table
-- where UPDATE is permitted (resolution only).
CREATE TABLE signals (
    symbol           TEXT        NOT NULL,
    interval         TEXT        NOT NULL,        -- bar granularity the model ran on
    signal_timestamp TIMESTAMPTZ NOT NULL,        -- the bar the prediction is made AT
    model_version    TEXT        NOT NULL,        -- date + git sha, see model/train.py
    horizon_bars     INTEGER     NOT NULL,
    direction        TEXT        NOT NULL,        -- 'up' | 'down'
    probability      DOUBLE PRECISION NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at      TIMESTAMPTZ,
    outcome          TEXT,                        -- 'win' | 'loss' (NULL = pending)
    PRIMARY KEY (symbol, interval, signal_timestamp, model_version)
);

CREATE INDEX idx_signals_unresolved ON signals (symbol, signal_timestamp)
    WHERE resolved_at IS NULL;

-- storage.postgres_store.world_liveness_times() runs `max(signal_timestamp)`
-- with no symbol filter (it asks "is the world running at all", not "is one
-- symbol running") — the PK above and idx_signals_unresolved both lead with
-- symbol, so neither helps that query, and without this it is a sequential
-- scan on an endpoint (/health) the stream watchdog polls under a 5s budget
-- (KI-024). See db/migrations/migrate_016.sql for the note on existing volumes.
CREATE INDEX idx_signals_signal_timestamp ON signals (signal_timestamp DESC);

-- The Living World's memory (Sprint 9): append-only — application code has
-- no UPDATE or DELETE path, by design. History (including failures)
-- accumulates forever. See docs/world-memory.md.
CREATE TABLE world_events (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL,
    event_type  TEXT        NOT NULL,             -- 'volatility_spike' | 'gap_open' | ...
    symbol      TEXT,                             -- NULL for market-wide events
    severity    DOUBLE PRECISION NOT NULL,        -- salience score, higher = more notable
    payload     JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_world_events_time ON world_events (occurred_at DESC);
CREATE INDEX idx_world_events_type_time ON world_events (event_type, occurred_at DESC);

-- Natural key: the same rule firing for the same symbol at the same instant
-- IS the same event. Makes the Sprint 12 historical backfill re-runnable.
CREATE UNIQUE INDEX uq_world_events_natural
    ON world_events (event_type, occurred_at, symbol) NULLS NOT DISTINCT;

-- Which deployment this database is. Compared against the DEPLOY_ROLE of every
-- process that connects (storage/db.py); on a mismatch the pool opens
-- read-only, so a dev session that reaches production through an SSH tunnel
-- cannot write to the append-only world_events. Seeded 'dev' because the safe
-- default is the one that is not the world's memory — production is stamped
-- explicitly. Kept in sync with db/migrations/migrate_014.sql.
CREATE TABLE deployment_identity (
    singleton  BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    role       TEXT NOT NULL CHECK (role IN ('dev', 'prod')),
    stamped_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO deployment_identity (singleton, role) VALUES (TRUE, 'dev');

-- The music bed's current track (Sprint 11 close-out). One row, UPDATEd in
-- place: this is current state, not history. Deliberately NOT a world_event —
-- a track change every ~90s would flood the append-only log that salience,
-- mood and scene choice are computed from. Keep in sync with
-- db/migrations/migrate_015.sql.
CREATE TABLE IF NOT EXISTS music_now_playing (
    id                smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    track_file        text        NOT NULL,
    title             text        NOT NULL,
    artist            text        NOT NULL,
    source            text        NOT NULL,
    source_url        text        NOT NULL,
    license           text        NOT NULL,
    duration_seconds  numeric(8, 1),
    started_at        timestamptz NOT NULL,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

-- C1 · the liquidations recorder. Append-only by convention: no venue serves
-- free liquidation history, so a lost row is lost for good. Keep in sync with
-- db/migrations/migrate_017.sql and db/migrations/migrate_018.sql (which carry the full
-- commentary).
CREATE TABLE IF NOT EXISTS liquidations (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    venue          TEXT        NOT NULL,             -- 'binance' | 'okx' | 'bybit' | 'kraken'
    symbol         TEXT        NOT NULL,             -- venue-native (BTCUSDT, BTC-USDT-SWAP)
    event_ts       TIMESTAMPTZ NOT NULL,             -- exchange time of the fill
    side           TEXT        NOT NULL CHECK (side IN ('long', 'short')),  -- position liquidated
    price          NUMERIC     NOT NULL,
    size           NUMERIC     NOT NULL,             -- venue-native units, see size_unit
    size_unit      TEXT        NOT NULL,             -- 'base' | 'contracts'
    qty_base       NUMERIC,                          -- NULL when the contract value was unknown
    notional       NUMERIC,                          -- quote currency; NULL likewise
    source         TEXT        NOT NULL,             -- 'ws' | 'rest'
    raw            JSONB       NOT NULL,             -- the venue frame, to recompute anything
    received_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    venue_trade_id TEXT                               -- Kraken's `uid`; NULL elsewhere
);

-- Natural key: the WS push and the REST window describe the same OKX fill
-- with the same (instId, ts, side, bkPx, sz), so the second copy is dropped.
-- Restricted to NULL venue_trade_id (every venue but Kraken): a cascade can
-- produce several distinct real Kraken fills sharing this whole tuple, so
-- this key alone would silently drop them (see db/migrations/migrate_018.sql).
CREATE UNIQUE INDEX IF NOT EXISTS uq_liquidations_natural
    ON liquidations (venue, symbol, event_ts, side, price, size)
    WHERE venue_trade_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_liquidations_symbol_time
    ON liquidations (symbol, event_ts);
-- Kraken's own trade_id counts down within a 100-row window and isn't a
-- stable cross-poll key; uid is, so it gets its own idempotency key.
CREATE UNIQUE INDEX IF NOT EXISTS uq_liquidations_venue_trade_id
    ON liquidations (venue, venue_trade_id)
    WHERE venue_trade_id IS NOT NULL;

-- One row per venue per whole minute during which liveness proofs arrived at
-- most 30s apart (ingestion/liquidations.py CoverageTracker). An absent minute
-- was not recorded; a present one with rows_received = 0 was quiet. Analysis
-- uses covered minutes only, and the newest row's age is the liveness signal.
CREATE TABLE IF NOT EXISTS liquidation_coverage (
    venue         TEXT        NOT NULL,
    minute        TIMESTAMPTZ NOT NULL,
    rows_received INTEGER     NOT NULL,
    PRIMARY KEY (venue, minute)
);

-- K2 (db/migrations/migrate_018.sql): a compact per-minute aggregate of ALL
-- Kraken trade prints, so R3-b can check whether a 1m candle's wick was a
-- real tradeable print with real size, not just whether it was flagged a
-- liquidation.
CREATE TABLE IF NOT EXISTS kraken_trade_minutes (
    symbol        TEXT        NOT NULL,
    minute        TIMESTAMPTZ NOT NULL,
    min_price     NUMERIC     NOT NULL,
    max_price     NUMERIC     NOT NULL,
    trade_count   INTEGER     NOT NULL,
    total_size    NUMERIC     NOT NULL,
    size_near_min NUMERIC     NOT NULL,
    size_near_max NUMERIC     NOT NULL,
    liq_count     INTEGER     NOT NULL,
    liq_size      NUMERIC     NOT NULL,
    PRIMARY KEY (symbol, minute)
);

-- Kraken's own per-symbol, gap-aware coverage record (a different grain
-- than liquidation_coverage above, which is per-venue wall-clock liveness).
CREATE TABLE IF NOT EXISTS liquidation_coverage_kraken (
    symbol        TEXT        NOT NULL,
    minute        TIMESTAMPTZ NOT NULL,
    covered       BOOLEAN     NOT NULL,
    rows_received INTEGER     NOT NULL,
    PRIMARY KEY (symbol, minute)
);

-- F10 (db/migrations/migrate_019.sql): the Kraken recorder's folded-uid set, one row
-- per symbol, written in the same transaction as the kraken_trade_minutes
-- upsert it describes and loaded before the first poll after a restart, so the
-- additive upsert does not count the previous process's trades twice.
CREATE TABLE IF NOT EXISTS kraken_fold_state (
    symbol     TEXT        PRIMARY KEY,
    uids       JSONB       NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Sprint 25 T6 (db/migrations/migrate_020.sql): the hidden run of the "big or quiet"
-- rule. One row per coin and minute asked; written once, answered once. Kept apart
-- from `signals` so that nothing on air can read it.
CREATE TABLE IF NOT EXISTS size_guesses (
    symbol          TEXT             NOT NULL,
    guess_timestamp TIMESTAMPTZ      NOT NULL,   -- open time of the newest 1m bar
    rule_version    TEXT             NOT NULL,   -- model/move_size_rules.json
    horizon_minutes INTEGER          NOT NULL,
    chance_big      DOUBLE PRECISION NOT NULL CHECK (chance_big BETWEEN 0 AND 1),
    cutoff          DOUBLE PRECISION NOT NULL,   -- confident when |chance - 0.5| >= cutoff
    usual           DOUBLE PRECISION NOT NULL CHECK (usual > 0),  -- the threshold, a return
    close           DOUBLE PRECISION NOT NULL,   -- usual * close is the dollar line
    confident       BOOLEAN          NOT NULL,
    published       BOOLEAN          NOT NULL,   -- confident, and no earlier one still open
    created_at      TIMESTAMPTZ      NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    move            DOUBLE PRECISION,            -- the size of the move that came
    big             BOOLEAN,                     -- move > usual; a tie is quiet
    PRIMARY KEY (symbol, guess_timestamp, rule_version)
);

CREATE INDEX IF NOT EXISTS idx_size_guesses_unresolved
    ON size_guesses (guess_timestamp) WHERE resolved_at IS NULL;

-- KI-091: the migration ledger. Which db/migrations/migrate_NNN.sql a database has,
-- RECORDING ONLY: nothing applies a migration, and the app only reads this
-- (storage/migrations.py logs a warning at startup for any migrate_NNN.sql on
-- disk that is not recorded here, or when this table is absent). This file
-- carries the net effect of every migration below, so a fresh volume records
-- them all; a future migration appends its own
--   INSERT INTO schema_migrations (version) VALUES ('NNN') ON CONFLICT (version) DO NOTHING;
-- and adds its version to the list here (tests/unit/test_migration_ledger.py
-- fails until it does). 010 and 011 never existed.
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    TEXT        PRIMARY KEY,           -- migrate_NNN.sql -> 'NNN'
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO schema_migrations (version) VALUES
    ('009'), ('012'), ('013'), ('014'), ('015'), ('016'), ('017'), ('018'),
    ('019'), ('020')
ON CONFLICT (version) DO NOTHING;
