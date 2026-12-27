// /world in three.js: the tall buildings of the city, one function for each kind. Each takes
// the city, where it stands ({x, d, top, ...}: column of its front edge, distance, row of its
// roof) and its tones [left face, right face, roof].
import { Block, people } from "./city_kit.js";

const LOW = 300;                          // a row below everything: the foot of a building

// The street of light runs up the middle, so the faces that look at it are the lit ones:
// L for buildings to the right of it (left face lit), R for those to the left.
export const TONES = {
  mainL: ["b3", "k3", "a3"], mainR: ["k3", "b3", "a3"], midL: ["a2", "k4", "b3"], midR: ["k4", "a2", "b3"],
  nearL: ["k4", "k2", "k5"], nearR: ["k2", "k4", "k5"],
};
// Who lives there: tones of lit windows.
export const COLD = ["b6", "b6", "c1", "b5"], OFFICE = ["b6", "c1", "c2"], HOME = ["w7", "w6", "w6", "b6", "w5"], LATE = ["w6", "w7", "b6", "c1"];

/** Lights in upright rows between fins. */
function upright(c, tones, on, off) {
  let line = null;
  return (i, n) => {
    line ||= Array.from({ length: n }, () => (c.chance(on) ? c.pick(tones) : off));
    line = line.map((was) => (c.chance(.14) ? (c.chance(on) ? c.pick(tones) : off) : was));
    return i % 9 === 8 ? new Array(n).fill(null) : line;
  };
}

/** Fins with light running up between them, and a crown of masts. */
export function finned(c, { x, d, top, wl, wr, tones }) {
  const b = new Block(c, { x, d });
  b.box(0, wl, 0, wr, top, LOW, tones);
  b.box(3, wl - 4, 3, wr - 3, top - 7, top, tones);
  b.right(0, wr).windows({ top: top + 5, bottom: 260, gx: 3, gy: 2, margin: 0 }, upright(c, ["b6", "b6", "c1", "c2"], .36, "a3"));
  b.left(0, wl).windows({ top: top + 5, bottom: 260, gx: 3, gy: 2, margin: 0 }, upright(c, COLD, .22, "b2"));
  b.right(0, wr).rule(top + 1, "t5");
  b.left(0, wl).rule(top + 1, "t4");
  const [mx, my, md] = b.mast(5, 5, top - 7, 13, "b2");
  c.blink(mx, my, md, 5);
  b.mast(8, 5, top - 7, 8, "b2");
  b.mast(3, 7, top - 7, 5, "a2");
  return b;
}

/** Two slim towers whose roofs lean towards each other, and a bridge between them. */
export function twins(c, { x, d, top, tones }) {
  const a = new Block(c, { x, d, turn: .9 }), b = new Block(c, { x: x + 25, d: d + 1, turn: .9 });
  a.box(0, 9, 0, 8, [top + 9, top + 14, top, top + 5], LOW, tones);
  b.box(0, 8, 0, 9, [top - 3, top - 8, top + 6, top + 1], LOW, tones);
  for (const [t, wl, wr, from] of [[a, 9, 8, top + 17], [b, 8, 9, top + 10]]) {
    t.right(0, wr).windows({ top: from, bottom: 250, gx: 3, gy: 5, h: 2 }, people(c, { on: .5, run: 2, dark: .22, tones: OFFICE, off: "a3" }));
    t.left(0, wl).windows({ top: from + 1, bottom: 250, gx: 3, gy: 5, h: 2 }, people(c, { on: .36, run: 2, tones: COLD, off: "b2" }));
  }
  a.line([0, 0, top + 9], [0, 8, top], "t6"); a.line([0, 0, top + 9], [9, 0, top + 14], "t4");
  b.line([0, 0, top - 3], [8, 0, top - 8], "t5"); b.line([0, 0, top - 3], [0, 9, top + 6], "t6");
  const y = top + 40, far = d * .985;
  c.bar(x + 7, y, 11, 6, far, "b2");
  c.bar(x + 7, y, 11, 1, far, "a3");
  c.bar(x + 7, y + 2, 11, 2, far, "w5");
  for (const k of [8, 11, 12, 15]) c.bar(x + k, y + 2, 1, 2, far, "w7");
  const tip = b.seen(8, 0, top - 9);
  c.blink(...tip, 6);
  return { a, b };
}

/** The one to remember: a tuning fork of a tower that holds a ball of light in its prongs. */
export function fork(c, { x, d, top, tones }) {
  const b = new Block(c, { x, d, deep: 1.4 }), neck = top + 32, [l, r, t] = tones;
  b.box(0, 21, 0, 19, neck, LOW, tones);
  b.box(15, 21, 0, 5, [top + 5, top, top + 5, top], neck, tones);
  b.box(0, 5, 14, 19, [top + 5, top + 5, top, top], neck, tones);
  const left = b.left(0, 21), right = b.right(0, 19), office = { gx: 2, gy: 4, margin: 2 };
  left.windows({ top: neck + 7, bottom: 250, ...office }, people(c, { on: .46, run: 6, full: .1, dark: .3, tones: ["b6", "b6", "c2", "w7"], off: "a3" }));
  right.windows({ top: neck + 7, bottom: 250, ...office }, people(c, { on: .36, run: 6, full: .07, dark: .3, tones: ["b6", "c1", "c2", "w6"], off: "b2" }));
  left.rule(neck, t); right.rule(neck, l);
  left.rule(neck + 3, "t6"); right.rule(neck + 3, "t5");
  // The prongs glow where they look at the ball, and a seam of light runs down the front.
  b.line([15, 0, neck - 1], [15, 0, top + 6], "t6"); b.line([0, 14, neck - 1], [0, 14, top + 6], "t5");
  b.line([0, 0, neck + 3], [0, 0, neck + 66], "t6"); b.line([.9, 0, neck + 3], [.9, 0, neck + 46], "t4");
  for (const [p, q] of [[21, 0], [0, 19]]) c.blink(...b.seen(p, q, top - 1), 7);
  // The ball: lit from inside, a dark belt round it, its light in the mist.
  const cx = x - 1, cy = neck - 15, R = 7, near = d * .98;
  for (let j = -R - 5; j <= R + 5; j++) for (let i = -R - 5; i <= R + 5; i++) {
    const out = Math.hypot(i + .5, j + .5), X = cx + i, Y = cy + j;
    if (out <= R) {
      const shade = Math.hypot(i + 2.5, j + 2.5);
      c.dot(X, Y, near, j === 1 || j === 2 ? (shade < 5 ? "t5" : "t4") : shade < 3 ? "c2" : shade < 6 ? "t7" : shade < 8.6 ? "t6" : "t5");
    } else if (out <= R + 2.4 ? (X + Y) % 2 === 0 : out <= R + 5 && X % 2 === 0 && Y % 2 === 0) c.dot(X, Y, d * 1.03, "t5");
  }
  b.line([0, 0, neck], [0, 0, neck - 8], r);
  return b;
}

/** Terraces that climb to one side, a lit hall on the highest and a needle beside it. */
export function stepped(c, { x, d, top, tones }) {
  const b = new Block(c, { x, d }), steps = [[0, 19, 0, 15, 46], [0, 15, 2, 15, 33], [0, 11, 4, 15, 21], [0, 7, 6, 15, 8]];
  steps.forEach(([a0, a1, b0, b1, y], i) => {
    const low = i ? top + steps[i - 1][4] : LOW, wall = { top: top + y + 4, bottom: Math.min(250, low - 2), gx: 3, gy: i ? 4 : 5, h: 2, margin: 0 };
    b.box(a0, a1, b0, b1, top + y, low, tones);
    b.left(a0, a1, b0).windows(wall, people(c, { on: .42, run: 3, dark: .25, tones: LATE, off: "a2" }));
    b.right(b0, b1, a0).windows(wall, people(c, { on: .3, run: 2, dark: .3, tones: HOME, off: "b2" }));
    b.left(a0, a1, b0).rule(top + y, "b4"); b.right(b0, b1, a0).rule(top + y, "b3");
    // A row of small lights and a few trees on every terrace.
    if (i < 3) for (let q = steps[i + 1][1] + 1; q < a1; q += 1.5) { const [sx, sy, sd] = b.seen(q, b0, top + y - 1); c.dot(sx, sy, sd * .99, q % 3 < 1.5 ? "g3" : "w6"); }
  });
  b.left(0, 7, 6).bar(x - 1, top + 11, 6, 6, "w6"); b.left(0, 7, 6).bar(x + 1, top + 11, 1, 6, "w5"); b.left(0, 7, 6).bar(x - 1, top + 11, 6, 1, "w7");
  const [mx, my, md] = b.mast(1.5, 13, top + 8, 27, "b2");
  b.mast(1.2, 12.4, top + 8, 15, "b2");
  c.blink(mx, my, md, 4, "r6", "r3");
  return b;
}

/** Slim, eight rows of windows between bare shafts, and a spire as long as a third of it. */
export function needle(c, { x, d, top, w, tones }) {
  const b = new Block(c, { x, d }), k = w * .22;
  b.box(0, w, 0, w, top + 16, LOW, tones);
  b.box(k, w - k, k, w - k, top + 6, top + 16, tones);
  b.spire(k, w - k, k, w - k, top - 16, top + 6, tones);
  for (const wall of [b.left(0, w), b.right(0, w)]) wall.windows({ top: top + 20, bottom: 220, gx: 2, gy: 3, margin: 1 }, people(c, { on: .3, run: 2, dark: .5, tones: ["b5", "b6", "w5"] }));
  b.left(k, w - k, k).rule(top + 8, "b5"); b.right(k, w - k, k).rule(top + 8, "a4");
  const [mx, my, md] = b.mast(w / 2, w / 2, top - 14, 9, tones[1]);
  c.blink(mx, my, md, 5, "r6", "r3");
  return b;
}

/** One roof cut at a steep slant, all of glass. */
export function slanted(c, { x, d, top, wl, wr, rise, tones }) {
  const b = new Block(c, { x, d });
  b.box(0, wl, 0, wr, [top + rise, top + rise * .55, top + rise * .45, top], LOW, tones);
  for (let k = 1; k < 4; k++) b.line([wl * k / 4, 0, top + rise * (1 - .45 * k / 4)], [wl * k / 4, wr, top + rise * .45 * (1 - k / 4)], "b3");
  b.left(0, wl).windows({ top: top + rise + 4, bottom: 250, gx: 1, gy: 3, margin: 1 }, people(c, { on: .25, run: 5, full: .08, dark: .45, tones: ["b6", "b5", "c1"], off: "a3" }));
  b.right(0, wr).windows({ top: top + rise + 4, bottom: 250, gx: 1, gy: 3, margin: 1 }, people(c, { on: .22, run: 5, full: .06, dark: .5, tones: ["b5", "b5", "b6"], off: "b2" }));
  b.line([0, 0, top + rise], [0, wr, top + rise * .45], "b5");
  return b;
}

/** Still being built: bare floors at the top, and the crane that brings the next one. */
export function unfinished(c, { x, d, top, wl, wr, tones }) {
  const b = new Block(c, { x, d }), walls = top + 26, dark = "k4";
  b.box(0, wl, 0, wr, walls, LOW, tones);
  b.left(0, wl).windows({ top: walls + 12, bottom: 250, gx: 4, gy: 6, w: 2, h: 2 }, people(c, { on: .12, run: 1, dark: .5, tones: HOME, off: "k4" }));
  b.right(0, wr).windows({ top: walls + 12, bottom: 250, gx: 4, gy: 6, w: 2, h: 2 }, people(c, { on: .1, run: 1, dark: .5, tones: HOME, off: "k4" }));
  // Sheets of dust net over the last finished floors.
  b.right(0, wr).bar(x + 5, walls, 9, 9, "t3"); b.right(0, wr).bar(x + 5, walls, 1, 9, "t4");
  for (let y = walls; y >= top; y -= 6) {
    b.box(0, wl, 0, wr, y, y + 1.6, ["b2", "k4", "k4"]);
    if (y > top) for (const [p, q] of [[0, 0], [wl * .33, 0], [wl * .66, 0], [wl, 0], [0, wr * .25], [0, wr * .5], [0, wr * .75], [0, wr], [wl, wr], [wl * .5, wr]]) b.line([p, q, y], [p, q, y - 5], dark);
  }
  for (const [p, q, y] of [[5, 0, walls - 3], [0, 7, walls - 9], [0, 15, walls - 3], [11, 0, walls - 15]]) { const [sx, sy, sd] = b.seen(p, q, y); c.bar(sx, sy, 2, 1, sd * .99, "w7"); }
  // Rods that wait for the next floor.
  for (const q of [2, 6, 11, 14, 19]) b.line([0, q, top], [0, q, top - 3], dark);
  // The crane: two posts with crossings, a long arm, a short one with a weight, a load.
  const cx = x - 9, foot = top + 4, arm = top - 24, near = d * .97, ink = "k3";
  for (let y = arm - 7; y < foot; y++) { c.dot(cx, y, near, ink); c.dot(cx + 3, y, near, ink); c.dot(cx + 1 + (y % 4 < 2 ? 0 : 1), y, near, y % 2 ? ink : null); }
  c.bar(cx - 30, arm, 47, 1, near, ink); c.bar(cx - 26, arm - 3, 26, 1, near, ink);
  for (let k = 0; k < 26; k++) c.dot(cx - 26 + k, arm - 1 - (k % 4 < 2 ? 0 : 1), near, k % 2 ? ink : null);
  c.bar(cx + 13, arm + 1, 4, 4, near, ink);
  c.cable(cx - 20, arm - 3, near, cx + 1, arm - 8, near, 0, ink); c.cable(cx + 2, arm - 8, near, cx + 16, arm, near, 0, ink);
  c.bar(cx + 1, arm + 1, 4, 3, near, ink); c.dot(cx + 2, arm + 2, near * .99, "w7");
  c.bar(cx - 18, arm + 1, 1, 17, near, ink); c.bar(cx - 21, arm + 18, 7, 2, near, "k4");
  c.blink(cx - 30, arm - 1, near * .99, 5); c.blink(cx + 1, arm - 9, near * .99, 5);
  return b;
}

/** A round tower with a restaurant under its roof. */
export function round(c, { x, d, top, r, tones, roof }) {
  const b = new Block(c, { x, d }), near = d - r * d / 816 * 1.02;
  b.drum(0, 0, r, r, top, LOW, tones, roof);
  b.drum(0, 0, r * .5, r * .5, top - 5, top, tones, roof);
  const wall = (i) => Math.floor(Math.sqrt(1 - (i / r) ** 2) * 1.6);         // rows sag in the middle
  for (let y = top + 3, k = 0; y < 262; y += 5, k++) {
    const line = people(c, { on: .3, run: 3, dark: .35, tones: LATE, off: "k4" })(k, 2 * r - 2);
    for (let i = -r + 1; i < r - 1; i++) {
      if (k === 0) { c.bar(x + i, y + wall(i), 1, 2, near, i % 4 === 0 ? "k3" : (i + r) % 7 < 4 ? "w7" : "w6"); continue; }
      c.dot(x + i, y + wall(i), near, i % 2 ? line[i + r - 1] : null);
      c.dot(x + i, y + 2 + wall(i), near, i < r * .3 ? "b3" : "k3");
    }
  }
  const [mx, my, md] = b.mast(0, 0, top - 5, 12, "k3");
  c.blink(mx, my, md, 6);
  return b;
}

/** A hall under a ribbed dome. */
export function dome(c, { x, d, top, r, tones }) {
  const b = new Block(c, { x, d }), foot = top + r * .72, near = d - r * d / 816 * 1.05;
  let last = [r, 0];
  b.drum(0, 0, r + 1, r + 1, foot, LOW, tones);
  for (let i = 1; i <= 6; i++) {
    const a = i / 6 * Math.PI / 2, now = [Math.cos(a) * r, r * .72 * Math.sin(a)];
    b.drum(0, 0, now[0], last[0], foot - now[1], foot - last[1], tones, i === 6 ? tones[1] : null);
    last = now;
  }
  for (const k of [-.92, -.62, -.22, .22, .62, .92]) for (let i = 0; i <= 26; i++) {
    const a = i / 26 * Math.PI / 2;
    c.dot(x + Math.sin(k * Math.PI / 2) * Math.cos(a) * r, foot - Math.sin(a) * r * .72, near, k < 0 ? "b3" : "k3");
  }
  c.bar(x - 2, top - 3, 5, 3, near, "k4"); c.bar(x - 1, top - 2, 3, 1, near * .99, "w7"); c.bar(x, top - 9, 1, 6, near, "k4");
  c.bar(x - r - 1, foot, 2 * r + 2, 1, near, "b4");
  for (let i = -r + 2; i < r - 1; i += 4) { c.bar(x + i, foot + 3, 2, 4, near, Math.abs(i) < 9 ? "w7" : "w5"); c.dot(x + i, foot + 3, near * .99, "w5"); }
  c.bar(x - r - 1, foot + 9, 2 * r + 2, 1, near, "k3");
  for (let i = -r + 3; i < r - 1; i += 3) if (c.chance(.4)) c.bar(x + i, foot + 13, 1, 2, near, c.pick(["b6", "w6"]));
  return b;
}

/** A plain block: what makes it something is drawn on it (city.js). */
export function plain(c, { x, d, top, wl, wr, turn = 1, deep, tones }) {
  const b = new Block(c, { x, d, turn, deep });
  b.box(0, wl, 0, wr, top, LOW, tones);
  return b;
}

/** Flats with a balcony at every second window. */
export function flats(c, o) {
  const b = plain(c, o);
  for (const [wall, on, slab] of [[b.left(0, o.wl), .4, o.tones[2]], [b.right(0, o.wr), .5, o.tones[2]]]) {
    wall.windows({ top: o.top + 4, bottom: 262, gx: 5, gy: 7, w: 3, h: 3 }, people(c, { on, run: 1, full: 0, dark: .12, tones: HOME, off: "k3" }));
    for (let y = o.top + 7, i = 0; y < 262; y += 7, i++) for (let x = wall.x0 + 1 + (i % 2) * 5; x < wall.x1 - 4; x += 10) {
      wall.bar(x, y, 5, 1, slab, .99);
      if (c.chance(.35)) wall.dot(x + 1 + Math.floor(c.random() * 3), y - 1, c.pick(["e4", "s3", "t4"]), .985);
    }
  }
  return b;
}
