// /world in three.js: what is close to the window: three roofs with things on them, a block
// of flats one can look into, cables, and the signs. Dark, with outlines; the only place
// of the city where a pixel is a hand's breadth and not a floor.
import { BLINK, FLICKER, FRAME, PACE, STEAM } from "./city_kit.js";
import { TONES, plain } from "./city_towers.js";

/** Steam from a vent whose mouth is at this pixel: puffs that rise, lean over and thin out. */
export function steam(c, x, y, d, high = 18, puffs = 6, from = "b6", to = "b4") {
  const PUFF = [[0, 0], [1, 0], [0, -1], [1, -1], [2, -1], [1, -2], [-1, -1], [0, -2]];
  for (let i = 0; i < puffs; i++) PUFF.forEach(([dx, dy], k) => {
    if (k < 4 || c.chance(.6)) c.alive(x + dx, y + dy, d, STEAM, 9, i / puffs + (k > 4 ? .02 : 0), high, k < 4 ? from : to, to);
  });
}

/** A round water tank on legs, its middle at column x, its feet in row y. */
export function tank(c, x, y, d) {
  c.art(x - 7, y - 25, d, [
    "       k       ",
    "     kkkkk     ",
    "   kkmmmddkk   ",
    " kkmmmmmddddkk ",
    "kkkkkkkkkkkkkkk",
    " klmmmmmmdddsk ",
    " klmmmmmmdddsk ",
    " kkkkkkkkkkkkk ",
    " klmmmmmmdddsk ",
    " klmmmmmmdddsk ",
    " klmmmmmmdddsk ",
    " kkkkkkkkkkkkk ",
    " klmmmmmmdddsk ",
    " klmmmmmmdddsk ",
    " kkkkkkkkkkkkk ",
    "  k k  k  k k  ",
    "  kk   k   kk  ",
    "  k k  k  k k  ",
    "  k  k k k  k  ",
    "  k   kkk   k  ",
    "  k  k k k  k  ",
    "  k k  k  k k  ",
    "  kk   k   kk  ",
    "  k    k    k  ",
    "  k    k    k  ",
  ], { k: "k0", l: "k6", m: "k5", d: "k4", s: "k3" });
}

export function dish(c, x, y, d) {
  c.art(x, y - 9, d, ["  kk    ", " klmk   ", "klmmmk k", "kmmmkkk ", " kmmk   ", "  kkk   ", "   k    ", "   k    ", "  kkk   "], { k: "k0", l: "k7", m: "k5" });
}

export function aerial(c, x, y, h, d) {
  c.bar(x, y - h, 1, h, d, "k0");
  for (const [k, w] of [[1, 3], [4, 4], [7, 2]]) if (k < h - 2) c.bar(x - w, y - h + k, w * 2 + 1, 1, d, "k0");
}

/** The box of an air conditioner. */
export function cooler(c, x, y, d) {
  c.art(x, y - 6, d, ["kkkkkkkk", "klllllsk", "klkkklsk", "klkskmsk", "klkkkmsk", "kkkkkkkk"], { k: "k0", l: "k5", m: "k4", s: "k3" });
}

/** On the left, below: an old roof with a tank, a hut with a light on, and the cat. */
export function oldRoof(c) {
  const d = 56, b = plain(c, { x: 694, d, top: 197, wl: 44, wr: 32, turn: .8, tones: TONES.nearR });
  b.left(0, 44).rule(198, "k3"); b.right(0, 32).rule(198, "k6");
  // A row of lit panes under the edge and a small red one.
  for (const x of [697, 703, 709]) b.right(0, 32).art(x, 203, ["kkkkk", "ktTtk", "ktttk", "kttsk", "kttsk", "ktssk", "kkkkk"], { k: "k0", t: "t5", T: "t6", s: "t4" });
  b.right(0, 32).art(717, 202, ["kkkkk", "krhrk", "krrrk", "krhrk", "krrrk", "krhrk", "kkkkk"], { k: "k0", r: "r5", h: "r6" });
  tank(c, 676, 197, d * 1.01);
  c.art(695, 180, d * .985, [
    "   kkkkkkkkkkkkkk",
    "  krrrrrrrrrrrrrk",
    "kkkkkkkkkkkkkkkkk",
    " kddddkmmmmmmmmk ",
    " kddddkmmkkkkkmk ",
    " kddddkmmkyyYkmk ",
    " kddddkmmkyyykmk ",
    " kddddkmmkkkkkmk ",
    " kddddkmmmmmmmmk ",
    " kddddkmmmmmmmmk ",
    " kddddkmmmpmmmmk ",
    " kddddkmmmpmmmmk ",
    " kddddkmmmpmmmmk ",
    " kddddkmmmpmmmmk ",
    " kddddkmmmpmmmmk ",
    " kkkkkkkkkkkkkkk ",
  ], { k: "k0", r: "k5", d: "k3", m: "k4", y: "w6", Y: "w7", p: "k6" });
  aerial(c, 690, 193, 17, d);
  // The cat sits on the edge and looks at the street. Its tail moves now and then, and it blinks.
  const at = d * .96;
  c.art(719, 188, at, ["   k k ", "   kkk ", "   kkkk", "   kkk ", "  kkkk ", " kkkkk ", " kkkkk ", " kkkkkk"], { k: "k0" });
  c.alive(724, 189, at * .99, BLINK, 6, .2, .94, "w7", "k0");
  for (const [x, y] of [[719, 194], [718, 193], [718, 192]]) c.alive(x, y, at, BLINK, 11, .3, .75, "k0");
  for (const [x, y] of [[719, 195], [718, 195], [717, 194]]) c.alive(x, y, at, BLINK, 11, .55, .25, "k0");
}

/** In the middle, below: a roof garden with a glass house, lamps on a string and vents. */
export function garden(c) {
  const d = 60, b = plain(c, { x: 806, d, top: 226, wl: 24, wr: 46, turn: 1.3, tones: TONES.nearL });
  b.left(0, 24).rule(227, "k6"); b.right(0, 46).rule(227, "k4");
  b.left(0, 24).windows({ top: 233, bottom: 262, gx: 6, gy: 9, w: 4, h: 5 }, (i, n) => Array.from({ length: n }, (_, k) => (i === 0 && k === 1 ? "w6" : "k2")));
  b.right(0, 46).windows({ top: 233, bottom: 262, gx: 7, gy: 9, w: 4, h: 5 }, (i, n) => Array.from({ length: n }, (_, k) => (i === 0 && (k === 1 || k === 4) ? "w5" : "k1")));
  // The glass house.
  c.art(806, 206, d * .985, [
    "        kk        ",
    "      kkttkk      ",
    "    kktTkktTkk    ",
    "  kktTttkkttTtkk  ",
    "kkkkkkkkkkkkkkkkkk",
    "ktTttkttTtkttttTtk",
    "kttggkttttkgttttgk",
    "ktgGgkgttgkgGttggk",
    "kgGggkGggGkgggGggk",
    "kggggkgGggkGgggggk",
    "kkkkkkkkkkkkkkkkkk",
  ], { k: "k0", t: "t5", T: "t6", g: "g3", G: "g4" });
  c.halo(806, 207, 18, 9, d * 1.02, "t4", 3);
  // Beds with bushes.
  c.art(784, 213, d * .975, ["   gg     gg   ", " gGGgg  gGGgg  ", "gGGgggggGGggggg", "gggghggghggghgg", "kkkkkkkkkkkkkkk", "kwwwwwwwwwwwwwk", "kkkkkkkkkkkkkkk"], { g: "g3", G: "g4", h: "g2", k: "k0", w: "w4" });
  c.art(827, 213, d * .985, ["  gG  ", " gGGg ", "gGGggh", " gggh ", "  kk  ", "  kk  ", " kwwk ", " kwwk ", " kkkk "], { g: "g3", G: "g4", h: "g2", k: "k0", w: "o3" });
  // Lamps on a string from pole to pole.
  c.bar(783, 203, 1, 17, d * .97, "k0"); c.bar(835, 203, 1, 21, d * .97, "k0");
  c.cable(783, 203, d * .97, 835, 203, d * .97, 5, "k0");
  for (let x = 787; x < 834; x += 6) { const s = (x - 783) / 52; c.dot(x, Math.floor(203 + 20 * s * (1 - s)) + 1, d * .965, x % 4 === 3 ? "w8" : "w7"); }
  cooler(c, 839, 228, d * .97);
  c.art(848, 217, d * .985, ["kkkkk", "kmmsk", "kkkkk", " kmk ", " kmk ", " kmk ", " kmk ", " kmk "], { k: "k0", m: "k5", s: "k3" });
  steam(c, 849, 215, d * .98, 30, 7);
}

const BAYS = {
  // f frame, l light, h bright, c curtain, d dark glass, s its shine
  home: ["ffffffffffff", "fcclllllllcf", "fccllhhlllcf", "fccllhhlllcf", "fcclllllllcf", "fcclllllllcf", "fcclllllllcf", "fcllllllllcf", "ffffffffffff"],
  shut: ["ffffffffffff", "fccccccccccf", "fcCccCccCccf", "fcCccCccCccf", "fcCccCccCccf", "fcCccCccCccf", "fcCccCccCccf", "fccccccccccf", "ffffffffffff"],
  dark: ["ffffffffffff", "fddddsddddcf", "fdddsdddddcf", "fddsddddddcf", "fdsdddddsdcf", "fdddddddddcf", "fdddddddddcf", "fdddddddddcf", "ffffffffffff"],
};
const WARM = { f: "k0", l: "w6", h: "w8", c: "w5" }, LOW_LIGHT = { f: "k0", c: "w5", C: "w4" }, OFF = { f: "k0", d: "k1", s: "b2", c: "k4" }, SCREEN = { f: "k0", l: "b3", h: "b3", c: "b2" };

/** On the right: flats one can look into, with balconies, washing and what hums on the wall. */
export function neighbours(c) {
  const d = 46, b = plain(c, { x: 874, d, top: 200, wl: 17, wr: 70, turn: 1.9, tones: TONES.nearL }), right = b.right(0, 70), left = b.left(0, 17);
  for (const y of [201, 224, 247]) { right.rule(y, "k4"); left.rule(y, "k5"); }
  right.rule(202, "k1");
  const rooms = [["home", WARM], ["dark", OFF], ["shut", LOW_LIGHT], ["dark", OFF], ["home", SCREEN], ["home", WARM]];
  rooms.forEach(([kind, key], i) => {
    const x = 877 + (i % 3) * 17, y = 206 + Math.floor(i / 3) * 23, z = right.far(x) * .99;
    right.art(x, y, BAYS[kind], key);
    // A balcony: its floor, its bars.
    if (i % 3 !== 1) {
      right.bar(x - 2, y + 13, 16, 1, "k6", .97); right.bar(x - 2, y + 14, 16, 1, "k0", .97); right.bar(x - 2, y + 8, 16, 1, "k6", .97);
      for (let k = -2; k < 14; k += 2) right.bar(x + k, y + 9, 1, 4, "k5", .97);
    } else right.bar(x - 1, y + 9, 14, 1, "k5", .98);
    if (key === SCREEN) for (let j = 0; j < 6; j++) for (let k = 0; k < 7; k++) if ((k + j * 3) % 4) c.alive(x + 3 + k, right.row(x + 3 + k, y + 1 + j), z, FLICKER, 1.6, (k + j) % 5 === 0 ? .4 : .1, 0, "b5", "b4");
    // Somebody walks up and down before the light.
    if (i === 0) ["  k ", " kkk", " kkk", "kkkk", "kkkk", "kkkk", "kkkk"].forEach((line, j) => [...line].forEach((l, k) => {
      if (l === "k") c.alive(x - 9 + k, right.row(x + 5, y + 1 + j), z, PACE, 46, .2, 30, "w3", null, [x + 3, x + 9, 0]);
    }));
  });
  // Below them a long room behind glass, green with plants.
  right.bar(876, 251, 50, 13, "k0", .985); right.bar(877, 252, 49, 11, "t4", .98); right.bar(877, 252, 49, 2, "t5", .978);
  for (let x = 877; x < 926; x += 12) right.bar(x + 11, 252, 1, 11, "k0", .97);
  for (let x = 878, i = 0; x < 922; x += 6, i++) right.art(x, 255 + i % 3, [" g g ", "ggGg ", " gGgg", "  g  ", "  g  ", " kkk ", " kkk ", " kkk "], { g: i % 2 ? "g3" : "g2", G: "g4", k: "k1" }, .976);
  // Coolers under the windows in the middle, a pipe, the washing.
  for (const [x, y] of [[896, 222]]) { const z = right.far(x) * .965; cooler(c, x, right.row(x, y), z); }
  for (let y = 203; y < 285; y++) right.dot(891, y, y % 12 === 0 ? "k6" : "k1", .985);
  const line = right.row(880, 238);
  c.bar(877, line, 13, 1, right.far(880) * .95, "k7");
  c.art(878, line + 1, right.far(880) * .95, ["aa bbb cc e", "aa bbb cc e", "aa bbb cc e", "a  bbb  c  "], { a: "e5", b: "s3", c: "b5", e: "t5" });
  // On the roof.
  cooler(c, 884, 199, d * 1.05); cooler(c, 893, 199, d * 1.05);
  dish(c, 877, 199, d * 1.03); aerial(c, 907, 198, 22, d * 1.06); aerial(c, 915, 198, 14, d * 1.06);
  c.art(899, 188, d * 1.08, ["kkkkkkkk", "kmmmmssk", "kmkkmssk", "kmkykssk"], { k: "k0", m: "k4", s: "k3", y: "w7" });
  // The narrow side: a stairwell with a light on each landing, and the pipes beside it.
  for (let y = 207, i = 0; y < 285; y += 23, i++) {
    left.art(861, y, ["kkkkkkk", "kcccvck", "kccvcck", "kcvccck", "kvcccck", "kddddvk", "kdddvdk", "kddvddk", "kkkkkkk"], { k: "k0", c: i === 1 ? "w5" : "b3", v: "k1", d: i === 1 ? "w4" : "b2" });
    left.bar(859, y + 11, 11, 1, "k5", .985);
  }
  for (let y = 202; y < 285; y++) { left.dot(871, y, y % 12 === 5 ? "k6" : "k1", .985); left.dot(858, y, "k3", .985); }
}

/** Signs. Nothing on them can be read: they are shapes, not letters or numbers. */
export function signs(c) {
  // Upright, teal, over the street: one ribbon that folds back and forth. No round shapes in
  // it and nothing red, or it is a traffic light from across the room.
  for (let j = 0; j < 22; j++) {
    const fold = Math.abs((j + 3) % 8 - 4);
    for (let i = 0; i < 7; i++) c.dot(777 + i, 178 + j, 90, i === 0 || i === 6 || j === 0 || j === 21 ? "t4" : i === fold + 1 ? "t7" : i === fold || i === fold + 2 ? "t5" : "t2");
  }
  c.halo(777, 178, 7, 22, 90.5, "t4", 3);
  // Red, small, on a roof far left; and a panel on the corner of the flats: a cat's head.
  c.art(664, 139, 111, ["rrrrrrrrrr", "rhhrhrrhhr", "rrrrrrrrrr", " k      k ", " k      k ", " k      k "], { r: "r5", h: "r6", k: "k3" });
  c.halo(664, 139, 10, 3, 112, "r3", 3);
  c.art(850, 228, 45, ["kkkkkkkkkkkkk", "krrrrrrrrrrrk", "krrrrrrrrrrrk", "krrhrrrrrhrrk", "krrhhrrrhhrrk", "krrhhhhhhhrrk", "krrhkhhhkhrrk", "krrhhhkhhhrrk", "krrrhhhhhrrrk", "kkkkkkkkkkkkk"], { k: "k0", r: "r5", h: "r6" });
  c.halo(850, 228, 13, 10, 45.5, "r3", 3);
  // Warm, over a shop door on the left.
  c.art(716, 200, 90, ["wwwwwwwwwww", "wkkwkwkwkkw", "wwkwwkwwkww", "wwwwwwwwwww"], { w: "w6", k: "w3" });
  c.halo(716, 200, 11, 4, 90.5, "w4", 3);
  // Teal, high up.
  c.art(871, 122, 200, ["  t  ", " ttt ", "tt tt", " ttt ", "  t  ", "     ", "ttttt", "     ", "t t t"], { t: "t6" });
  c.halo(871, 122, 5, 9, 200, "t4", 3);
}

/** The billboard: a fish swims through, a picture every three seconds. */
export function billboard(c, x, y, d) {
  const w = 30, h = 15, frames = 8, pause = 3;
  c.bar(x - 1, y - 1, w + 2, h + 2, d, "k1"); c.bar(x, y, w, h, d, "t2");
  c.bar(x + 3, y + h + 1, 1, 5, d, "k1"); c.bar(x + w - 4, y + h + 1, 1, 5, d, "k1");
  for (let i = 0; i < w; i++) { if (i % 4 < 2) c.dot(x + i, y + 1, d, "t4"); if (i % 4 > 1) c.dot(x + i, y + 2, d, "t3"); if (i % 5 < 3) c.dot(x + i, y + h - 1, d, "t3"); }
  c.halo(x - 1, y - 1, w + 2, h + 2, d * 1.01, "t3", 3);
  const fish = [["     ff    ", "t  ffffff  ", "tt fffffef ", " tfffffffff", "tt ffffff  ", "t    f     "], ["     ff    ", "   ffffff  ", "tt fffffef ", "tttffffffff", "tt ffffff  ", "     f     "]];
  for (let k = 0; k < frames; k++) {
    fish[k % 2].forEach((line, j) => [...line].forEach((l, i) => {
      const X = -10 + k * 6 + i;
      if (l !== " " && X >= 0 && X < w) c.alive(x + X, y + 5 + (k % 4 === 1 ? 1 : 0) + j, d * .99, FRAME, pause, (k + 5) % frames, frames, l === "e" ? "k1" : l === "t" ? "w5" : j < 2 ? "w7" : "w6");
    }));
    for (const [bx, by] of [[5, 11], [21, 9], [25, 12]]) { const Y = by - (k * 2 + bx) % 10; if (Y > 2) c.alive(x + bx, y + Y, d * .99, FRAME, pause, (k + 5) % frames, frames, "t5"); }
  }
}
