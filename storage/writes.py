# storage/writes.py
"""Permanent narrow shim (design 4.6): `model/predict.py` still imports `write_signals`
from the old path.

The same function object as `core.contracts.signals.write_signals`, which goes through
the one shared write guard in `core.db.guard`. It imports only `core`. Every other
importer was retargeted in P8.
"""

from core.contracts.signals import write_signals

__all__ = ["write_signals"]
