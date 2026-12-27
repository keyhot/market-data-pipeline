"""Public interface of the ingestion group (restructure P9, design section 5).

Other groups import ingestion through this module only. It re-exports the names
they call today and holds no logic; a patch of one of these names bites in the
module that looks it up (the caller), not here.
"""

from ingestion.binance_ws import (
    BinanceKlineIngester,
    crypto_watchlist_symbols,
    ws_ingest_enabled,
)
from ingestion.event_fetcher import fetch_events
from ingestion.factory import get_crypto_provider, get_default_provider
from ingestion.fear_greed import get_fear_greed
from ingestion.fetcher import fetch_ticker, fetch_ticker_async
from ingestion.news_fetcher import fetch_news
from ingestion.news_store import CsvNewsStore
from ingestion.raw_files import (
    csv_write_enabled,
    raw_data_path,
    raw_event_path,
    save_csv,
)
from ingestion.repo import write_events, write_news, write_price_bars

__all__ = [
    "BinanceKlineIngester",
    "CsvNewsStore",
    "crypto_watchlist_symbols",
    "csv_write_enabled",
    "fetch_events",
    "fetch_news",
    "fetch_ticker",
    "fetch_ticker_async",
    "get_crypto_provider",
    "get_default_provider",
    "get_fear_greed",
    "raw_data_path",
    "raw_event_path",
    "save_csv",
    "write_events",
    "write_news",
    "write_price_bars",
    "ws_ingest_enabled",
]
