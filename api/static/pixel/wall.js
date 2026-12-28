// The flat pages for the stream (/charts, /overlay/events) in the look of the 3D room: its
// colours, its letters, its size of pixel. Here is what the screens hang on, and the page.
import { Surface } from "../world3d/sheet.js";

export const SCALE = 3;                    // screen pixels a pixel of the picture takes, as in the room
export const CASE = { side: 6, top: 6, foot: 8 };   // what a frame takes of its box, round the glass

// An even spread of thresholds, so that one colour can fade into the next.
const DITHER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + .5) / 16);
const NAVY = ["k1", "k2", "k3", "k3", "k4"], TEAL = ["k1", "t2", "t3", "t4", "t4"], WARM = ["k1", "w2", "w3", "w3", "w4"];

/** The bare wall: plates, the screens' teal light from the left, the lamp's from the lower right. */
export function wall(s) {
  const { width: W, height: H } = s, near = (x, y, cx, cy, rx, ry) => Math.max(0, 1 - Math.hypot((x - cx) / rx, (y - cy) / ry));
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const d = DITHER[(y % 4) * 4 + x % 4], teal = near(x, y, W * .12, H * .47, W * .54, H * .53), warm = near(x, y, W, H * .94, W * .31, H * .47);
    const step = Math.min(4, Math.floor(1.3 + teal * 1.6 + warm * 2 + d * .9));
    s.fill(x, y, 1, 1, (warm > .25 + d * .3 ? WARM : teal > .2 + d * .35 ? TEAL : NAVY)[step]);
  }
  for (let x = 118; x < W; x += 139) { s.fill(x, 0, 1, H, "k0"); s.fill(x + 1, 0, 1, H, "k4"); }
  for (let y = 4; y < H; y += 154) { s.fill(0, y, W, 1, "k0"); s.fill(0, y + 1, W, 1, "k3"); }
}

/** A cord along a curve: [x0, y0, x1, y1, x2, y2, x3, y3]. */
export function cord(s, [x0, y0, x1, y1, x2, y2, x3, y3], ink, lit) {
  const spots = [], steps = Math.ceil(Math.hypot(x3 - x0, y3 - y0) * 3) + 60;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps, u = 1 - t, on = (a, b, c, d) => Math.round(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d);
    spots.push([on(x0, x1, x2, x3), on(y0, y1, y2, y3)]);
  }
  for (const [x, y] of spots) s.fill(x - 2, y - 2, 5, 5, "k0");
  for (const [x, y] of spots) s.fill(x - 1, y - 1, 3, 3, ink);
  for (const [x, y] of spots) s.fill(x, y - 1, 1, 1, lit);
}

/** The box the cords run into, 66 by 13. */
export function hub(s, x, y) {
  s.fill(x + 2, y + 3, 66, 13, "k0"); s.fill(x, y, 66, 13, "k0"); s.fill(x + 1, y + 1, 64, 11, "k3");
  s.fill(x + 1, y + 1, 64, 1, "k6"); s.fill(x + 1, y + 11, 64, 1, "k2");
  ["t7", "t6", "k6", "t7", "w7", "t6", "t7", "k6"].forEach((lamp, i) => {
    const X = x + 5 + i * 5;
    s.fill(X, y + 4, 4, 5, "k0"); s.fill(X + 1, y + 5, 2, 2, i % 3 === 1 ? "w5" : "k4"); s.fill(X + 1, y + 8, 1, 1, lamp);
  });
  for (const row of [4, 6, 8]) s.fill(x + 50, y + row, 10, 1, "k5");
}

/** A worn screen in the box [x, y, w, h]; `paint(panel)` draws on its glass. `warm`: the lamp's side. */
export function monitor(s, [x, y, w, h], paint, warm = false) {
  const gx = x + CASE.side, gy = y + CASE.top, gw = w - CASE.side * 2, gh = h - CASE.top - CASE.foot;
  s.fill(x + 3, y + 4, w, h, "k0"); s.fill(x, y, w, h, "k0");
  paint({ tl: [gx, gy], tr: [gx + gw, gy], bl: [gx, gy + gh], br: [gx + gw, gy + gh] });
  // The case goes on last: letters may run a little over the edge of a glass.
  s.fill(x, y, w, 3, "k0"); s.fill(x, gy + gh + 2, w, h - gh - CASE.top - 2, "k0");
  s.fill(x, y, 3, h, "k0"); s.fill(gx + gw + 2, y, 4, h, "k0");
  s.fill(gx - 3, gy - 3, gw + 6, 1, "k0"); s.fill(gx - 3, gy - 3, 1, gh + 6, "k0");
  s.fill(x + 1, y + 1, w - 2, 1, "k6"); s.fill(x + 1, y + 2, w - 2, 1, "k4"); s.fill(x + 1, y + 2, 2, h - 4, "k5");
  s.fill(x + w - 3, y + 2, 2, h - 4, warm ? "w3" : "k4");
  s.fill(x + 1, gy + gh + 3, w - 2, 3, "k4"); s.fill(x + 1, y + h - 2, w - 2, 1, "k2");
  // The rim where the glass lights it, brightest on the left and at the top.
  for (let i = 0; i < gw + 4; i++) {
    const d = DITHER[i % 4], along = i / gw;
    s.fill(gx - 2 + i, gy - 2, 1, 1, along < .8 + d * .2 ? "t6" : "t5");
    s.fill(gx - 2 + i, gy + gh + 1, 1, 1, along < .45 + d * .3 ? "t5" : warm && along > .8 ? "w5" : "t4");
  }
  s.fill(gx - 2, gy - 2, 1, gh + 4, "t6"); s.fill(gx + gw + 1, gy - 2, 1, gh + 4, "t5");
  if (warm) s.fill(gx + gw + 1, gy + (gh >> 1), 1, gh - (gh >> 1) + 2, "w6");
  for (const X of [x + 2, x + w - 4]) for (const Y of [y + 2, y + h - 4]) { s.fill(X, Y, 2, 2, "k2"); s.fill(X, Y, 1, 1, "k7"); }
  for (const [at, n] of [[.13, 5], [.8, 7]]) s.fill(x + Math.round(w * at), y + 1, n, 1, "k7");       // scratches
  s.fill(x + Math.round(w * .46), y + h - 4, 9, 1, "k6");
  ["t7", "w7", "k6"].forEach((lamp, i) => s.fill(x + w - 40 + i * 6, y + h - 5, 3, 2, lamp));
}

/**
 * The page: one canvas, as large as the window, drawn again when `draw()` is called. `behind(s)`
 * paints what never changes, once for each size of window; `paint(s)` the rest, on top of it.
 */
export function makePage(canvas, behind, paint) {
  let surface = null, still = null;
  return { draw() {
    const W = Math.ceil(window.innerWidth / SCALE), H = Math.ceil(window.innerHeight / SCALE);
    if (!(W > 0 && H > 0)) return;
    if (surface?.width !== W || surface?.height !== H) {
      surface = new Surface(W, H);
      behind(surface);
      still = surface.data.slice();
      Object.assign(canvas, { width: W, height: H });
      Object.assign(canvas.style, { width: W * SCALE + "px", height: H * SCALE + "px" });
    }
    surface.data.set(still);
    paint(surface);
    canvas.getContext("2d").putImageData(new ImageData(new Uint8ClampedArray(surface.data.buffer), W, H), 0, 0);
    window.__pixelDrawn = true;            // the page's own guard (pixel_page.html) stops waiting
  } };
}

/** Do `tick` now and every `ms`. A picture that cannot be drawn three times running is a broken page. */
export function run(tick, ms) {
  let failed = 0;
  const once = async () => {
    try { await tick(); failed = 0; } catch (e) {
      console.warn("pixel page:", e);
      if (++failed >= 3) window.__pixelFail?.("draw");
    }
    setTimeout(once, ms);
  };
  return once();
}
