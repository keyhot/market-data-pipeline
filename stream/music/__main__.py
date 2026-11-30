"""`python -m stream.music`: run the music bed (restructure P3).

The one entry module of this process; the logic is in stream/music/bed.py. The
systemd unit stream-music.service runs `python -m stream.music` from the repo
root once the owner has edited it; until then the shim at `scripts/music_bed.py`
calls the same `main()`.
"""

from stream.music.bed import main

if __name__ == "__main__":
    main()
