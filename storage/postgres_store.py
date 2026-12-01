# storage/postgres_store.py
"""Permanent narrow shim (design 4.5): the two reads that `model/{backtest,predict,
train}` and the 10 research scripts that stay in `scripts/` still import from here.

The names are the union of everything those files import. The same function objects
are re-exported, never copies. A patch on something these functions look up inside
`core.contracts.*` (for example `get_pool`) bites through here; a patch of the name
`get_price_bars` itself must target the module that looks it up (this one, for the
research scripts). It imports only `core`. Every other importer was retargeted in P8.
"""

from core.contracts.market import get_price_bars
from core.contracts.signals import get_signals

__all__ = ["get_price_bars", "get_signals"]
