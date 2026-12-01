"""Shim: the liquidations recorder moved to ingestion/liquidations/ (restructure P6).

Shim until the owner edits the compose `liquidations` command (to
`python -m ingestion.liquidations`) and rebuilds the container: shim until the owner
rebuilds liquidations with the new compose command; removed in P11. This file only keeps
`python scripts/liquidation_recorder.py` (its argv and exit status) and
`import scripts.liquidation_recorder` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ingestion.liquidations.__main__ as _impl  # noqa: E402

if __name__ == "__main__":
    sys.exit(_impl.main())
else:  # `import scripts.liquidation_recorder` keeps resolving to the real module
    sys.modules[__name__] = _impl
