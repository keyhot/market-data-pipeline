"""Shim: the director runner moved to stream/director/service.py
(restructure P3).

Shim until the owner edits stream-director.service; removed in P11. The new
entry is `python -m stream.director`.
This file only keeps `python director/service.py` (its argv and exit status)
and `import director.service` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream.director.service as _impl  # noqa: E402

if __name__ == "__main__":
    sys.exit(_impl.main())
else:  # `import director.service` keeps resolving to the real module
    sys.modules[__name__] = _impl
