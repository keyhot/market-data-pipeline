"""Forced-liquidation feeds, parsed (C1 · the liquidations recorder).

No venue serves free liquidation *history*
(vault `Spikes/forward-data-collector-spike.md`,
`Spikes/literature-for-open-experiments.md`), so the only way to test
"cascade → reversal" is to record the live feeds forward. A gap in the record
is permanent, and that shapes both halves of this module:

- the parsers turn venue frames into one `Liquidation` shape, keeping the raw
  frame so any derived column can be recomputed later;
- `CoverageTracker` decides which minutes were *provably* recorded. A minute
  counts only when liveness proofs (any frame, including our own ping's pong)
  arrived no more than `max_silence_s` apart from before it started until
  after it ended. A suspend, an OOM kill or a `kill -9` therefore leaves no
  coverage row, rather than a gap row that only a surviving process could
  write — absence is the evidence. It also lets the analysis tell "no
  liquidations" (a covered minute with zero events) from "not recording".

Binance `!forceOrder@arr` is **sampled**: at most one liquidation per symbol
per second (documented), so its counts are a lower bound. Bybit's
`allLiquidation` (since 2025-02) claims every liquidation, pushed every
500ms; OKX's completeness is unverified. The pre-registration
(vault `Docs/liquidation-cascade-experiment.md`)
says how each venue may be used.

**Kraken Futures** has no public liquidation push feed; instead its public
`GET /derivatives/api/v3/history` trade-history endpoint tags ordinary fills
with a `type` that is `liquidation`/`partial liquidation` among regular
`fill`s (vault `Docs/dataset-scouting-2026-10-05.md`). It is capped at the
most recent 100 trades per request with no forward-paging parameter, so the
recorder must poll it repeatedly and notice when more than 100 trades landed
between polls (`kraken_gap`). A real recorded response
(`tests/fixtures/liquidations/kraken_trade_history_pf_xbtusd.json`) pinned two
surprises the docs page gets wrong: the array comes back ascending by time
(oldest first), not descending, and `trade_id` counts down within the
request window rather than being a stable id — Kraken's `uid` is the only
field safe to dedupe on, so it rides along as `Liquidation.venue_trade_id`.
Only the `liquidation`/`partial liquidation` rows are kept: storing every
fill on a busy perpetual would be orders of magnitude more volume than this
project's other three venues combined for data this project's experiments
don't use (plain fills, no cascade signal) — the flag is the only part of
the feed anyone has a pre-registered use for.

Pure: no network, no DB, no clock. The runner supplies all three.

Restructure P6 turned the one module into a package. `records.py` is the shape
(`Liquidation`) and the venue and side names, `parse.py` the Binance, OKX and Bybit
frame parsers, `kraken.py` the Kraken polled history, its minute aggregates and
`CoverageTracker`; `settings.py`, `buffer.py`, `recorder.py` and `store.py` are the
runner's side (clock, sockets, Postgres) and `__main__.py` is the entry point
(`python -m ingestion.liquidations`).

Restructure P10 removed the P6 re-exports: this `__init__` imports and exports nothing.
Import a name from the module that defines it (`ingestion.liquidations.records`,
`.parse`, `.kraken`, ...); a pin in tests/guards/test_import_boundaries.py keeps it so.
"""
