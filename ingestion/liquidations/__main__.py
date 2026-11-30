"""Liquidations recorder entry point (C1). Opt-in compose profile `recorder`:

    docker compose --profile recorder up -d liquidations

Records Binance, OKX, Bybit and Kraken Futures forced liquidations into
Postgres, with the minutes it can prove it was listening (Binance/OKX/Bybit)
or the gaps it detected (Kraken's polled trade-history endpoint has no
liveness concept of its own — see ingestion/liquidations/recorder.py). Gaps
are permanent — no venue serves free liquidation history — so this is worth
running continuously, and its value is elapsed time.

Restructure P6: this is the body of the old `scripts/liquidation_recorder.py`. Run it
as `python -m ingestion.liquidations`; the old path is a shim until the compose
command changes.
"""

import asyncio
import logging
import sys

from config.logging import init_logging
from ingestion.liquidations.recorder import LiquidationRecorder
from ingestion.liquidations.settings import recorder_enabled
from ingestion.liquidations.store import load_kraken_seen_uids, write_liquidation_batch

logger = logging.getLogger(__name__)


def main() -> int:
    init_logging("INFO")
    if not recorder_enabled():
        logger.info(
            "Liquidation recorder disabled (LIQUIDATION_RECORDER_ENABLED); exiting"
        )
        return 0
    recorder = LiquidationRecorder(
        write_liquidation_batch, load_kraken_seen=load_kraken_seen_uids
    )
    try:
        asyncio.run(recorder.run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
