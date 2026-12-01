"""`Buffer`: the rows waiting for Postgres, and the Kraken uid set (C1; restructure P6).

Split from the old `ingestion/liquidation_recorder.py` (design 4.8).
"""

from __future__ import annotations

import logging

from ingestion.liquidations.kraken import KrakenMinuteAgg
from ingestion.liquidations.records import Liquidation
from ingestion.liquidations.settings import KRAKEN_SEEN_UID_CAP, MAX_BUFFERED_ROWS

logger = logging.getLogger(__name__)


def _kraken_mark_seen(seen: dict[str, None], uids) -> None:
    """Record uids as folded into the minute aggregate; evict the oldest."""
    for u in uids:
        seen.pop(u, None)
        seen[u] = None
    overflow = len(seen) - KRAKEN_SEEN_UID_CAP
    if overflow > 0:
        for u in list(seen)[:overflow]:
            del seen[u]


class Buffer:
    """Rows waiting for Postgres, in receive order.

    Only the event loop touches the lists: `take()` hands a batch to the
    writer thread and empties the buffer, and a failed batch is `restore()`d
    in front of whatever arrived meanwhile. (Sharing the lists with the
    writer thread would delete rows that arrived mid-write, unwritten.)

    Overflow drops the oldest rows AND every pending coverage minute: a
    minute can't be claimed as covered once rows received in it may be gone.
    """

    def __init__(self, max_rows: int = MAX_BUFFERED_ROWS):
        self._max_rows = max_rows
        self.liquidations: list[Liquidation] = []
        self.coverage: list[tuple[str, int, int]] = []
        # Separate from `coverage`: per-symbol, gap-aware, and keyed on
        # exchange event time rather than this process's wall-clock liveness
        # proofs — doesn't fit CoverageTracker's per-venue grain, so it gets
        # its own table (storage/liquidation_store.py, liquidation_coverage_kraken).
        self.kraken_coverage: list[tuple[str, int, bool, int]] = []
        self.kraken_minutes: list[KrakenMinuteAgg] = []
        # symbol -> the uids already folded into `kraken_minutes` and into what
        # earlier batches wrote, as of the newest fold. It travels with the
        # aggregates it vouches for (take_kraken_seen / restore_kraken_seen)
        # and is stored in the same transaction, so a restarted process can
        # skip exactly the trades the database already holds.
        self.kraken_seen: dict[str, list[str]] = {}
        self.rows_written = 0
        self.rows_dropped = 0

    def add(self, rows: list[Liquidation]) -> None:
        self.liquidations.extend(rows)
        self._trim()

    def cover(self, venue: str, minutes: list[tuple[int, int]]) -> None:
        self.coverage.extend((venue, m, n) for m, n in minutes)

    def cover_kraken(self, symbol: str, minutes: list[tuple[int, bool, int]]) -> None:
        self.kraken_coverage.extend(
            (symbol, m, covered, n) for m, covered, n in minutes
        )

    def add_kraken_minutes(self, aggs: list[KrakenMinuteAgg]) -> None:
        self.kraken_minutes.extend(aggs)

    def take(
        self,
    ) -> tuple[
        list[Liquidation],
        list[tuple[str, int, int]],
        list[KrakenMinuteAgg],
        list[tuple[str, int, bool, int]],
    ]:
        batch = (
            self.liquidations,
            self.coverage,
            self.kraken_minutes,
            self.kraken_coverage,
        )
        self.liquidations, self.coverage, self.kraken_minutes, self.kraken_coverage = (
            [],
            [],
            [],
            [],
        )
        return batch

    def restore(
        self,
        liquidations: list[Liquidation],
        coverage: list,
        kraken_minutes: list | None = None,
        kraken_coverage: list | None = None,
    ) -> None:
        self.liquidations = liquidations + self.liquidations
        self.coverage = coverage + self.coverage
        self.kraken_minutes = (kraken_minutes or []) + self.kraken_minutes
        self.kraken_coverage = (kraken_coverage or []) + self.kraken_coverage
        self._trim()

    def set_kraken_seen(self, symbol: str, uids) -> None:
        self.kraken_seen[symbol] = list(uids)

    def take_kraken_seen(self) -> dict[str, list[str]]:
        """Call right after `take()`, with no await between: same instant."""
        taken, self.kraken_seen = self.kraken_seen, {}
        return taken

    def restore_kraken_seen(self, taken: dict[str, list[str]]) -> None:
        # A snapshot taken since is newer and a superset of the failed one.
        self.kraken_seen = {**taken, **self.kraken_seen}

    def _trim(self) -> None:
        overflow = len(self.liquidations) - self._max_rows
        if overflow > 0:
            del self.liquidations[:overflow]
            self.coverage.clear()
            self.kraken_coverage.clear()
            self.rows_dropped += overflow
            logger.error(
                "Liquidation buffer overflowed; "
                "oldest rows and pending coverage dropped",
                extra={"dropped": overflow},
            )
