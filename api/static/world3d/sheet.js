// /world in three.js: writing on the room's screens. Every screen hangs at a slant, so it is
// a sheet whose columns slide down the slope. Letters are placed one by one on the
// picture's own pixels and never squeezed: none ever loses a pixel.
import { FONTS } from "./font.js";
import { PAL } from "./palette.js";

// "#rrggbb" as the four bytes of a pixel.
const bytes = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return (0xff000000 | (n & 255) << 16 | n & 0xff00 | n >> 16) >>> 0;
};

/** The pixels all screens are written on: plain memory, so one screen can be sent to the GPU alone. */
export class Surface {
  constructor(width, height) {
    Object.assign(this, { width, height, data: new Uint8Array(width * height * 4), inks: {} });
    this.pixels = new Uint32Array(this.data.buffer);
  }
  /** `ink` is a palette name; there is no other way to colour a pixel. */
  fill(x, y, w, h, ink) {
    const colour = this.inks[ink] ??= bytes(PAL[ink]);
    const left = Math.max(0, x), right = Math.min(this.width, x + w);
    if (right <= left) return;
    for (let row = Math.max(0, y); row < Math.min(this.height, y + h); row++) {
      this.pixels.fill(colour, row * this.width + left, row * this.width + right);
    }
  }
}

// In a close-up the next larger letters: a letter is never drawn at another size than its own.
const LARGER = { tiny: "small", small: "body", body: "head", bold: "big", head: "huge", big: "huge", huge: "huge" };

/**
 * One screen's glass. x and y count from its top left corner; `y` runs down the slope.
 * `panel.k`: how many pixels one step is, 1 in the whole view. In a close-up the same things
 * are at the same places, but lines stay a pixel thin and prices land on finer steps.
 */
export class Sheet {
  constructor(surface, panel) {
    const { tl, tr, bl, br, k = 1 } = panel;
    this.surface = surface;
    this.panel = panel;
    this.k = k;
    this.left = Math.ceil(tl[0]);
    this.wide = Math.floor(tr[0]) - this.left;
    this.high = Math.floor(Math.min(bl[1] - tl[1], br[1] - tr[1]));
    this.w = Math.floor(this.wide / k);
    this.h = Math.floor(this.high / k);
    this.font = (name) => FONTS[k > 1.3 ? LARGER[name] : name];
  }
  /** The picture's row of height `y` in the picture's column `X`. */
  row(X, y) {
    const { tl, tr, bl, br } = this.panel, u = (X - tl[0]) / (tr[0] - tl[0]);
    const top = tl[1] + (tr[1] - tl[1]) * u, foot = bl[1] + (br[1] - bl[1]) * u;
    return Math.round(top + (foot - top) * y * this.k / this.high);
  }
  /** Pixels in `n` steps, and the picture's column of `x`. */
  px(n) { return Math.max(1, Math.round(n * this.k)); }
  at(x) { return this.left + Math.round(x * this.k); }
  put(X, Y, w, h, ink) { this.surface.fill(X, Y, w, h, ink); }
  /** The whole glass, a little under its frame. */
  back(ink) { for (let X = this.left - this.px(2); X <= this.left + this.wide + this.px(2); X++) this.put(X, this.row(X, 0) - this.px(3), 1, this.high + this.px(9), ink); }
  /** A filled box that follows the slope. */
  rect(x, y, w, h, ink) {
    const X = this.at(x), high = this.px(h);
    for (let i = 0; i < Math.round(w * this.k); i++) this.put(X + i, this.row(X + i, y), 1, high, ink);
  }
  /** A small block that stays square. */
  block(x, y, w, h, ink) { const X = this.at(x), W = this.px(w); this.put(X, this.row(X + (W >> 1), y), W, this.px(h), ink); }
  /** The same, `y` down from the row that `x + mid` has at height `from`. */
  bar(x, y, w, h, ink, mid = 0, from = 0) { const X = this.at(x); this.put(X, this.row(this.at(x + mid), from) + Math.round(y * this.k), this.px(w), this.px(h), ink); }
  line(x, y, w, ink, dash = 0) {
    const X = this.at(x), d = this.px(dash);
    for (let i = 0; i < Math.round(w * this.k); i++) if (!dash || i % (d * 2) < d) this.put(X + i, this.row(X + i, y), 1, 1, ink);
  }
  upright(x, y, h, ink, dash = 0) {
    const X = this.at(x), Y = this.row(X, y), d = this.px(dash);
    for (let i = 0; i < Math.round(h * this.k); i++) if (!dash || i % (d * 2) < d) this.put(X, Y + i, 1, 1, ink);
  }
  dot(x, y, ink) { const X = this.left + Math.round(x * this.k), size = Math.ceil(this.k - .3); this.put(X, this.row(X, y), size, size, ink); }
  stroke(x0, y0, x1, y1, ink) {
    const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1);
    for (let i = 0; i <= n; i++) this.dot(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, ink);
  }
  width(text, font) {
    const { g } = this.font(font);
    return [...text].reduce((sum, c) => sum + (g[c] ?? g["?"])[0], 0) / this.k;
  }
  /** `y` is the line the letters stand on, `x` their left, right ("r") or middle ("c"). -> where they end */
  text(x, y, text, font, ink, align = "l") {
    const { g } = this.font(font), wide = Math.round(this.width(text, font) * this.k);
    let X = this.at(x) - (align === "r" ? wide : align === "c" ? wide >> 1 : 0);
    for (const c of text) {
      const [advance, bits] = g[c] ?? g["?"], Y = this.row(X + (advance >> 1), y);
      for (const [a, b] of bits) this.put(X + a, Y + b, 1, 1, ink);
      X += advance;
    }
    return (X - this.left) / this.k;
  }
  /** Whether `text` is no wider than `room`; the last letter's empty column does not count. */
  fits(text, font, room) { return this.width(text, font) - 1 <= room; }
  /**
   * Write the first of `tries` that fits, in the first of `fonts` one of them fits in. A text
   * that fits in no way is left out: a word cut in two says something else. -> where it ends
   */
  say(x, y, tries, fonts, ink, room, align) {
    for (const font of [fonts].flat()) for (const text of [tries].flat()) {
      if (text && this.fits(text, font, room)) return this.text(x, y, text, font, ink, align);
    }
    return x;
  }
}
