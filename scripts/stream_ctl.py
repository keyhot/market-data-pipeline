"""Shim: the OBS stream control CLI moved to stream/obs/control.py
(restructure P3).

Shim until the owner edits the hand-run docs and runbooks; removed in P11. The
new entry is `python -m stream.obs.control`.
This file only keeps `python scripts/stream_ctl.py` (its argv and exit status)
and `import scripts.stream_ctl` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream.obs.control as _impl  # noqa: E402

if __name__ == "__main__":
    sys.exit(_impl.main())
else:  # `import scripts.stream_ctl` keeps resolving to the real module
    sys.modules[__name__] = _impl
