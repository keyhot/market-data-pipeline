"""Shim: the broadcast manager runner moved to stream/broadcast/service.py
(restructure P3).

Shim until the owner edits stream-broadcast.service; removed in P11. The new
entry is `python -m stream.broadcast`.
This file only keeps `python broadcast/service.py` (its argv and exit status)
and `import broadcast.service` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream.broadcast.service as _impl  # noqa: E402

if __name__ == "__main__":
    sys.exit(_impl.main())
else:  # `import broadcast.service` keeps resolving to the real module
    sys.modules[__name__] = _impl
