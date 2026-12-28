-- Sprint 25 T6 · the hidden run of the "big or quiet" rule (E19).
-- Idempotent: safe to re-run. Fresh volumes get this from db/init.sql; keep both
-- in sync. Apply:
--   docker compose exec -T postgres psql -U market_data -d market_data < db/migrations/migrate_020.sql
--
-- NOT APPLIED to any database by the change that added this file. Applying it to
-- the live database is the owner's decision.
--
-- WHY a table of its own: every page, the public record, the title and the salience
-- rules read `signals`. A row in here can reach none of them.
--
-- WHAT. One row per coin and minute the rule was asked, published or not, so a
-- missing row means "not asked". Rows are written once; only the answer
-- (resolved_at, move, big) is filled in later, once.
--
-- DEPLOY ORDER: this first, then the scheduler. The other way round the hidden jobs
-- fail and log an error every minute; nothing else is touched.
BEGIN;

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

-- KI-091 ledger, guarded as in migrate_019.sql.
DO $$
BEGIN
    IF to_regclass('schema_migrations') IS NOT NULL THEN
        INSERT INTO schema_migrations (version) VALUES ('020')
        ON CONFLICT (version) DO NOTHING;
    END IF;
END $$;

COMMIT;
