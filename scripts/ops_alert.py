"""Shim: the ops alerter moved to ops/ops_alert.py (restructure P5).

Shim until the owner edits ops-alert.service; removed in P11. The new entry is
`python ops/ops_alert.py` (by path, from the repo root, as before).
This file only keeps `python scripts/ops_alert.py` (its argv and exit status)
and `import scripts.ops_alert` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ops.ops_alert as _impl  # noqa: E402

if __name__ == "__main__":
    sys.exit(_impl.main())
else:  # `import scripts.ops_alert` keeps resolving to the real module
    sys.modules[__name__] = _impl
