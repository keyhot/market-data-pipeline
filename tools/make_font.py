"""Turn X11 "misc-fixed" bitmap fonts into the 3D room's letters (world3d/font.js).

    poetry run python tools/make_font.py        needs Debian's package xfonts-base

Every file used says of itself "Public domain font.  Share and enjoy."; this refuses
any that does not. Source and licence: api/static/world3d/FONT-LICENSE.txt.

OWN replaces letters of the smallest font, which at 3 by 5 pixels drew a 9 like a 3, a 0
like an 8, and m and w like M and H (S24 R6, M3).
"""
import gzip
import io
import json
from pathlib import Path

from PIL import PcfFontFile

SRC = Path("/usr/share/fonts/X11/misc")
OUT = Path(__file__).resolve().parents[1] / "api" / "static" / "world3d" / "font.js"
FONTS = {"tiny": "4x6", "small": "5x8", "body": "6x13", "bold": "6x13B",
         "head": "7x13B", "big": "9x15B", "huge": "10x20"}
# Rows from the top of a capital down to the line the letters stand on. Any two digits
# differ by three pixels or more, and m, w, M, W and N are wider than the rest.
OWN = {"tiny": {
    "0": ".#. #.# #.# #.# .#.", "1": ".#. ##. .#. .#. ###", "2": "##. ..# .#. #.. ###",
    "3": "##. ..# .#. ..# ##.", "4": "#.# #.# ### ..# ..#", "5": "### #.. ##. ..# ##.",
    "6": ".## #.. ##. #.# .#.", "7": "### ..# ..# .#. .#.", "8": "### #.# ### #.# ###",
    "9": "### #.# ### ..# .#.",
    "m": "..... ####. #.#.# #.#.# #.#.#", "w": "..... #.#.# #.#.# #.#.# .#.#.",
    "M": "#...# ##.## #.#.# #...# #...#", "W": "#...# #...# #.#.# ##.## #...#",
    "N": "#..# ##.# #.## #..# #..#",
}}


def drawn(rows: str) -> list:
    """[advance, [[x, y]]] of a letter written as rows of # and dots."""
    lines = rows.split()
    return [len(lines[0]) + 1, [[x, y - len(lines)] for y, line in enumerate(lines)
                                for x, ink in enumerate(line) if ink == "#"]]


def main() -> None:
    out = {}
    for name, f in FONTS.items():
        raw = gzip.open(SRC / f"{f}-ISO8859-1.pcf.gz").read()
        if b"ublic domain" not in raw:
            raise SystemExit(f"{f}: not public domain")
        pcf = PcfFontFile.PcfFontFile(io.BytesIO(raw))
        glyphs = {}
        for c in range(32, 127):
            g = pcf.glyph[c]
            if not g:
                continue
            (adv, _), (left, top, _, _), _, im = g
            px = im.convert("L").load()
            glyphs[chr(c)] = [adv, [[left + x, top + y] for y in range(im.height)
                                    for x in range(im.width) if px[x, y]]]
        glyphs |= {c: drawn(rows) for c, rows in OWN.get(name, {}).items()}
        cap = min(y for x, y in glyphs["H"][1])
        out[name] = {"adv": glyphs["H"][0], "cap": -cap, "g": glyphs}
        print(name, f, "adv", glyphs["H"][0], "cap", -cap)
    OUT.write_text(
        "// /world in three.js: the letters, as lists of pixels. X11 misc-fixed, "
        "public domain\n"
        "// (FONT-LICENSE.txt); some letters of \"tiny\" are our own. Made by\n"
        "// tools/make_font.py; not to be edited by hand.\n"
        "export const FONTS = " + json.dumps(out, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
