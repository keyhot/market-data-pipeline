"""Shim: the stream watchdog entry point (stream-watchdog.service).

The logic lives in stream/watchdog.py. Shim until the owner edits
stream-watchdog.service (ExecStart -> `python -m stream.watchdog`);
removed in P11. It only keeps the `python scripts/stream_watchdog.py` path,
its argv and its exit status working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream.watchdog as _impl  # noqa: E402

if __name__ == "__main__":
    _impl.main()
else:  # `from scripts import stream_watchdog` keeps resolving to the real module
    sys.modules[__name__] = _impl
