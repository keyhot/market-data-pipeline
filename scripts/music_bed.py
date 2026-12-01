"""Shim: the music bed runner moved to stream/music/bed.py
(restructure P3).

Shim until the owner edits stream-music.service; removed in P11. The new entry
is `python -m stream.music`.
This file only keeps `python scripts/music_bed.py` (its argv and exit status)
and `import scripts.music_bed` working.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream.music.bed as _impl  # noqa: E402

if __name__ == "__main__":
    _impl.main()
else:  # `import scripts.music_bed` keeps resolving to the real module
    sys.modules[__name__] = _impl
