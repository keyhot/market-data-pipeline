// /world in three.js: the city behind the glass, seen only through the window, in the colours
// of its night (hours.js has the other hours, CITY in shaders.js the sky). This file says what stands where; city_kit.js is how it is built, city_towers.js the kinds of
// tall buildings, city_roofs.js what is close, traffic.js what flies.
//
// It is quiet on purpose: the room is what one looks at. No street lamps, no traffic lights.
import { BLINK, City, HORIZON, STREAM, cityCamera, ground, people } from "./city_kit.js";
import { billboard, garden, neighbours, oldRoof, signs, steam } from "./city_roofs.js";
import { COLD, HOME, LATE, OFFICE, TONES, dome, finned, flats, fork, needle, plain, round, slanted, stepped, twins, unfinished } from "./city_towers.js";
import { drive, launch } from "./traffic.js";

/** Pale shapes in the mist: only their outline counts, and a light here and there. */
function far(c) {
  const r = c.random;
  for (const [d, colour, from, spread, n, light] of [[660, "b4", 104, 36, 15, null], [500, "a3", 122, 34, 13, "b5"]]) {
    for (let i = 0; i < n; i++) {
      const w = 8 + r() * 13, x = 652 + (i + r() * .7) * 280 / n, y = from + r() * spread, kind = i % 5;
      c.flat(d, colour, x, y, x + w, y, x + w, 300, x, 300);
      if (kind === 0) c.flat(d, colour, x + w * .4, y, x + w * .5, y - 16, x + w * .6, y);
      if (kind === 1) c.flat(d, colour, x + 2, y, x + 2, y - 6, x + w - 2, y - 6, x + w - 2, y);
      if (kind === 2) c.flat(d, colour, x, y, x + w, y - 9, x + w, y);
      if (kind === 3) for (const k of [2, 4]) c.flat(d, colour, x + k, y, x + k, y - k * 2, x + w - k, y - k * 2, x + w - k, y);
      if (light) for (let k = 0; k < 5; k++) c.dot(x + 2 + r() * (w - 4), y + 4 + r() * 40, d * .99, light);
    }
  }
}

function towers(c) {
  needle(c, { x: 754, d: 420, top: 106, w: 7, tones: ["b3", "a2", "a3"] });    // where the street ends
  finned(c, { x: 677, d: 150, top: 62, wl: 22, wr: 13, tones: TONES.mainR });
  twins(c, { x: 706, d: 176, top: 74, tones: TONES.mainR });
  fork(c, { x: 789, d: 185, top: 58, tones: TONES.mainL });
  stepped(c, { x: 837, d: 165, top: 82, tones: TONES.mainL });
  slanted(c, { x: 868, d: 215, top: 98, wl: 11, wr: 13, rise: 16, tones: TONES.mainL });
  unfinished(c, { x: 908, d: 140, top: 104, wl: 19, wr: 24, tones: TONES.mainL });
}

function middle(c) {
  flats(c, { x: 672, d: 112, top: 146, wl: 24, wr: 20, tones: TONES.midR });
  // Offices with one floor still at work, and the billboard on top.
  const a = plain(c, { x: 712, d: 100, top: 170, wl: 18, wr: 17, tones: TONES.midR });
  for (const wall of [a.right(0, 17), a.left(0, 18)]) {
    const some = people(c, { on: .3, run: 5, full: 0, dark: .4, tones: COLD, off: "k3" });
    wall.windows({ top: 175, bottom: 262, gx: 2, gy: 5, h: 2 }, (i, n) => (i === 2 ? new Array(n).fill("b6").map((l, k) => (k % 5 === 3 ? "c2" : l)) : some(i, n)));
    wall.rule(171, "b4");
  }
  billboard(c, 696, 149, 101);
  const b = plain(c, { x: 794, d: 104, top: 170, wl: 15, wr: 20, tones: TONES.midL });
  b.left(0, 15).windows({ top: 175, bottom: 262, gx: 4, gy: 6, w: 2, h: 3 }, people(c, { on: .6, run: 2, dark: .1, tones: LATE, off: "k4" }));
  b.right(0, 20).windows({ top: 175, bottom: 262, gx: 4, gy: 6, w: 3, h: 2 }, people(c, { on: .5, run: 2, dark: .15, tones: HOME, off: "k3" }));
  b.left(0, 15).rule(170, "b4");
  c.bar(796, 163, 9, 6, 106, "k4"); c.bar(796, 163, 9, 1, 106, "a2"); c.bar(786, 160, 1, 9, 106, "k4"); steam(c, 799, 160, 105, 24, 6, "b5", "a4");
  dome(c, { x: 838, d: 116, top: 156, r: 19, tones: ["a2", "a2", "b2", "k4"] });
  round(c, { x: 878, d: 96, top: 152, r: 13, tones: ["a2", "a2", "b2", "k4", "k3"], roof: "b3" });
  flats(c, { x: 910, d: 108, top: 168, wl: 18, wr: 22, tones: TONES.midL });
  // What stands on these roofs: a tank, masts, a lit door, boxes that hum.
  c.art(897, 155, 111, ["  kkk  ", " kmmmk ", "kmmmssk", "kmmmssk", "kmmmssk", "kkkkkkk", " k k k ", " k k k ", " k k k ", " k k k "], { k: "k3", m: "b2", s: "k4" });
  c.bar(914, 151, 1, 14, 111, "k3"); c.bar(912, 153, 5, 1, 111, "k3"); c.bar(918, 158, 1, 8, 111, "k3");
  c.bar(808, 164, 5, 6, 107, "k3"); c.bar(809, 166, 2, 3, 106.5, "w6"); c.bar(813, 167, 4, 3, 107, "k4");
  c.bar(677, 134, 1, 10, 113, "k3"); c.bar(675, 137, 5, 1, 113, "k3"); c.bar(680, 141, 7, 4, 113, "k4"); c.bar(680, 141, 7, 1, 112.9, "b2");
}

const WALL = ["k2", "k2", "k4"];             // dark, so that the light between them counts

/** The canyon: the street far below, the houses along it, and two streams of tiny lights. */
function street(c) {
  const wide = (y) => (y - HORIZON) * .3 + 1, r = c.random;
  for (let y = HORIZON + 6; y < 290; y += 2) c.flat(Math.min(480, ground(y + 1)), "k3", 757 - wide(y), y, 757 + wide(y), y, 757 + wide(y + 2), y + 2, 757 - wide(y + 2), y + 2);
  for (const [x, d, top, wl, wr, tones] of [[737, 230, 142, 12, 8, WALL], [747, 330, 152, 9, 4, WALL], [776, 240, 148, 9, 12, WALL], [767, 340, 158, 4, 9, WALL]]) {
    const b = plain(c, { x, d, top, wl, wr, tones }), look = { on: .4, run: 2, dark: .2, tones: d > 300 ? ["b5", "b6"] : LATE };
    b.left(0, wl).windows({ top: top + 3, bottom: 262, gx: 2, gy: 3, margin: 0 }, people(c, look));
    b.right(0, wr).windows({ top: top + 3, bottom: 262, gx: 2, gy: 3, margin: 0 }, people(c, look));
  }
  // Shop windows on both sides, larger the nearer they are.
  for (let i = 0; i < 90; i++) {
    const y = HORIZON + 12 + r() ** 1.3 * 78, side = i % 2 ? 1 : -1, size = y > 215 ? 2 : 1;
    c.bar(757 + side * (wide(y) + r() * 3), y - 1 - r() * 5, size, size, ground(y) * .97, c.pick(["w6", "w7", "w7", "t6", "b6", "r5"]));
  }
  // Light on the wet road between the houses.
  for (let y = HORIZON + 8; y < 262; y++) for (let x = Math.ceil(757 - wide(y)); x < 757 + wide(y); x++) {
    const side = Math.abs(x - 757) / wide(y);
    if (side > .82) c.dot(x, y, Math.min(470, ground(y) * .985), "b3"); else if ((x + y) % 2 === 0 && r() < .16 + side * .2) c.dot(x, y, Math.min(470, ground(y) * .985), r() < .75 ? "w4" : "w5");
  }
  // Away from us red, towards us white.
  for (let i = 0; i < 64; i++) {
    const away = i % 2 === 0, lane = (away ? .18 : -.18) + (i % 4 < 2 ? .3 : 0) * (away ? 1 : -1), top = HORIZON + 31, low = 292, p = 46 + (i % 4) * 5;
    const a = [757 + lane * wide(top) * 1.3, top, ground(top) * .96], b = [757 + lane * wide(low) * 1.3, low, ground(low) * .96], [from, to] = away ? [b, a] : [a, b];
    c.alive(...from, STREAM, p, (i + r() * .8) / 64, 0, away ? "r5" : i % 3 ? "w8" : "c2", null, to);
  }
  // A glass bridge from house to house.
  c.bar(729, 197, 52, 1, 118, "b4"); c.bar(729, 198, 52, 3, 118, "a2"); c.bar(729, 201, 52, 1, 118, "k3");
  for (let x = 730; x < 780; x += 2) c.bar(x, 199, 1, 1, 117, x % 14 < 8 ? "w6" : "b5");
}

/** A few windows somebody switches on and off, minutes apart. */
function evenings(c) {
  const lit = [...c.dots.values()].filter(({ colour, d }) => d > 90 && d < 190 && ["b6", "w7", "c1", "w6"].includes(colour));
  for (let i = 0; i < 40; i++) {
    const { x, y, d, colour } = lit[Math.floor(c.random() * lit.length)];
    c.alive(x, y, d * .999, BLINK, 90 + c.random() * 260, c.random(), .45, d > 130 ? "a2" : "k3", colour);
  }
}

function near(c) {
  oldRoof(c);
  garden(c);
  neighbours(c);
  // Cables over the street.
  c.cable(690, 176, 57, 878, 190, 48, 9, "k0");
  c.cable(711, 180, 57, 907, 184, 49, 17, "k0");
}

/**
 * What a close-up sees left of the whole view's glass (x 590 to 652; cameras.js `window`): the
 * same kinds again, quiet, none of it reaching x 655 where the whole view's window begins.
 */
function west(c) {
  const r = c.random;
  for (const [d, colour, from, spread, n] of [[660, "b4", 104, 36, 4], [500, "a3", 122, 34, 3]]) {
    for (let i = 0; i < n; i++) {
      const x = 592 + (i + r() * .6) * 60 / n, w = Math.min(8 + r() * 13, 651 - x), y = from + r() * spread;
      c.flat(d, colour, x, y, x + w, y, x + w, 300, x, 300);
    }
  }
  const a = plain(c, { x: 626, d: 160, top: 96, wl: 26, wr: 24, tones: TONES.mainR });
  for (const wall of [a.right(0, 24), a.left(0, 26)]) wall.windows({ top: 102, bottom: 262, gx: 3, gy: 8, w: 2, h: 2 }, people(c, { on: .3, run: 3, dark: .3, tones: COLD, off: "k3" }));
  flats(c, { x: 604, d: 112, top: 156, wl: 20, wr: 14, tones: TONES.midR });
}

/** -> {scene, cam, life, cars}: what stands still, its camera, what moves, the vehicles. */
export function buildCity() {
  const c = new City(11);
  for (const part of [far, towers, middle, street, evenings, near, signs, west]) part(c);
  const cars = launch(c), life = c.life(cars.fleet.length);
  cars.at = life.material.uniforms.uRide.value;
  drive(cars, 0);
  return { scene: c.scene(), cam: cityCamera(), life, cars };
}
