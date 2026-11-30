"""Every env var, URL and timing the liquidations recorder reads (C1; restructure P6).

Split from the old `ingestion/liquidation_recorder.py` (design 4.8): the first domain
`settings.py` ("own config per service"). Values are unchanged; `recorder_enabled` reads
the one flag that gates the whole service.
"""

from __future__ import annotations

import json
import os

LIQUIDATION_RECORDER_ENABLED_ENV = "LIQUIDATION_RECORDER_ENABLED"
BINANCE_URL_ENV = "LIQ_BINANCE_WS_URL"
BINANCE_WS_URL = "wss://fstream.binance.com/market/ws/!forceOrder@arr"
OKX_WS_URL = "wss://ws.okx.com:8443/ws/v5/public"
OKX_REST_BASE = "https://www.okx.com"
OKX_SUBSCRIBE = json.dumps(
    {"op": "subscribe", "args": [{"channel": "liquidation-orders", "instType": "SWAP"}]}
)
OKX_REST_UNDERLYINGS = ("BTC-USDT", "ETH-USDT")
BYBIT_WS_URL = "wss://stream.bybit.com/v5/public/linear"
BYBIT_SYMBOLS = ("BTCUSDT", "ETHUSDT")
BYBIT_SUBSCRIBE = json.dumps(
    {"op": "subscribe", "args": [f"allLiquidation.{s}" for s in BYBIT_SYMBOLS]}
)
BYBIT_PING = json.dumps({"op": "ping"})
KRAKEN_REST_BASE = "https://futures.kraken.com"
KRAKEN_HISTORY_PATH = "/derivatives/api/v3/history"
KRAKEN_INSTRUMENTS_PATH = "/derivatives/api/v3/instruments"
# A uid seen this many polls ago can never recur: the history endpoint caps
# at 100 rows, so keeping a few windows' worth of uids is plenty to dedupe
# the all-trade minute aggregate across polls without growing unbounded.
KRAKEN_SEEN_UID_CAP = 400
KRAKEN_SYMBOLS_ENV = "LIQ_KRAKEN_SYMBOLS"
KRAKEN_SYMBOLS_DEFAULT = ("PF_XBTUSD", "PF_ETHUSD")
KRAKEN_POLL_SECONDS_ENV = "LIQ_KRAKEN_POLL_SECONDS"
# A real recorded window (tests/fixtures/liquidations/kraken_trade_history_
# pf_xbtusd.json) filled its 100-trade cap in ~6s on an UNEXCEPTIONAL BTC
# perp moment — a cascade, the only window that actually matters here, is
# busier than that, not calmer. 5s is a guess, not a measured margin:
# kraken_gap() exists because this interval will sometimes lose the race,
# and it counts that rather than hiding it.
KRAKEN_POLL_SECONDS_DEFAULT = 5.0

PING_EVERY_S = 10.0
PONG_TIMEOUT_S = 10.0
# Two missed pings is a dead socket: reconnect rather than sit on it.
STALE_AFTER_S = 3 * PING_EVERY_S
FLUSH_EVERY_S = 5.0
REST_POLL_EVERY_S = 300.0
CONTRACTS_REFRESH_S = 6 * 3600.0
# ~2 days of the whole-market Binance feed; beyond that, drop and say so.
MAX_BUFFERED_ROWS = 200_000
_BACKOFF_INITIAL_S = 1.0
_BACKOFF_MAX_S = 60.0


def recorder_enabled() -> bool:
    raw = os.environ.get(LIQUIDATION_RECORDER_ENABLED_ENV, "")
    return raw.strip().lower() in {"1", "true", "yes"}
