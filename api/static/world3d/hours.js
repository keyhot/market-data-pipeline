// /world in three.js: what the hour and the weather do to the colours, as tables. Python says
// how much of night, dawn, day and dusk there is (world/daylight.py); here is what each of
// them looks like outside the window, and what light it lets into the room.
//
// Nothing is tinted. `tables` works out, for every colour the city is built in, which colour
// of the palette it has now, and the shader looks it up. There is nothing between two hours:
// sky, towers and roofs always wear the colours of one, and all of them change over together,
// dot by dot in one pattern, in less than a minute (`hourTexture`, air.js). Colours that went
// their way one by one left rose pieces between blue towers. At night in clear weather every
// colour is its own: the picture of S24 R4a.
import { AIR, IDX, NAMES, PAL } from "./palette.js";
import { THREE } from "./kit.js";

export const HOURS = ["night", "dawn", "day", "dusk"];

const pairs = (text) => Object.fromEntries(text.trim().split(/\s+/).map((one) => one.split(":")));
/**
 * `walls`: colour as built -> colour at this hour, for everything beyond the near roofs, and
 * `near` for those. `fog`: what it all fades towards. `sky`: six bands from the top down.
 * `cloud`: its shaded side, body, lit side, edge towards the light. `orb`: the moon or the sun,
 * [middle, rest, glow], and `at` its column, row and size, 0 for none; `below`: its light comes from the
 * horizon. `busy`: how many of the windows are lit. `snow`: in light, in shade; `flake`: falling;
 * `bolt`: three tones of cloud with lightning behind it.
 * `gleam`: what rain and wet roofs shine towards.
 */
export const LOOKS = {
  night: {
    walls: {}, near: {}, fog: "a4", sky: "b3 a3 a3 b4 b4 a4", cloud: "a2 b3 a3 b4", orb: "c2 c1 b4", at: [709, 57, 6],
    below: 0, stars: 1, busy: 1, snow: "b6 b5", flake: "c1", bolt: "a3 b4 b5", gleam: "c1",
  },
  dawn: {
    walls: pairs("k0:k2 k1:k3 k2:p2 k3:p2 k4:p2 k5:a3 k6:a3 b2:a2 a2:b3 b3:a3 a3:b4 b4:l4 a4:l4 b5:l5 k7:l4 b6:s5 c1:s5"),
    near: pairs("k1:k2 k2:k3 k3:p2 k4:a2 k5:a3 k6:l4 k7:l5"),
    fog: "l5", sky: "b3 b4 l4 l4 l5 l5", cloud: "b4 l4 s4 s5", orb: "w8 s5 s4", at: [819, 110, 7],
    below: 1, stars: .25, busy: .55, snow: "l5 l4", flake: "c1", bolt: "l4 l5 c1", gleam: "s5",
  },
  day: {
    walls: pairs("k0:k3 k1:b2 k2:a2 k3:b3 k4:a3 k5:b4 k6:a4 k7:b5 b2:b3 a2:b4 b3:a4 a3:a4 b4:b5 a4:b5 b5:d4 b6:b6 t2:t3 t3:t4 t5:t4 t6:t5 t7:t6 w3:w4 w8:w7 r3:s3"),
    near: pairs("k0:k1 k1:k2 k2:k3 k3:b2 k4:a2 k5:k6 k6:a4 k7:b5 t5:t4 t6:t5 t7:t6 g2:g3 g3:g4 g4:g5 w8:w7 o3:o4"),
    fog: "b6", sky: "b5 d4 d4 b6 b6 d5", cloud: "b5 d4 d5 c2", orb: "c2 d5 d5", at: [0, 0, 0],
    below: 0, stars: 0, busy: .1, snow: "c2 b6", flake: "c2", bolt: "d4 b6 d5", gleam: "c2",
  },
  dusk: {
    walls: pairs("k3:p2 k4:p2 k5:p3 k6:p3 k7:p4 b2:p2 a2:p3 b3:p3 a3:p4 b4:p5 a4:p5 b5:s4 b6:w7 c1:w7 c2:w8 w5:w6"),
    near: pairs("k3:p2 k4:p2 k5:p3 k6:p4 k7:p4 b2:p3 b3:p4 b4:p4"),
    fog: "p5", sky: "p2 p3 p4 p5 s4 w7", cloud: "p2 p3 p5 w7", orb: "w8 w7 s5", at: [755, 116, 11],
    below: 1, stars: .12, busy: 1.6, snow: "c1 l5", flake: "c2", bolt: "p4 p5 s4", gleam: "s5",
  },
};

/** The light each hour lets in, against the night's: [red, green, blue] times what it was built with. */
export const ROOM = {
  night: { moon: [1, 1, 1], street: [1, 1, 1], sky: [1, 1, 1], desk: 1 },
  dawn: { moon: [1.6, 1.45, 1.5], street: [3.4, 2, 1.7], sky: [1.35, 1.2, 1.25], desk: .8 },
  day: { moon: [1.9, 2.1, 2.1], street: [2.6, 2.7, 2.5], sky: [1.45, 1.55, 1.5], desk: .5 },
  dusk: { moon: [2.2, 1.1, .8], street: [3.8, 1.4, .8], sky: [1.2, 1, 1.1], desk: 1 },
};

/** `room.time.mix` as four shares that add up to 1. What cannot be read is night. */
export function sharesOf(time) {
  const mix = time?.mix, shares = HOURS.map((name) => {
    const n = Number(mix && typeof mix === "object" && Object.hasOwn(mix, name) ? mix[name] : 0);
    return Number.isFinite(n) && n > 0 ? n : 0;
  });
  const sum = shares.reduce((a, b) => a + b, 0);
  return sum > 0 ? shares.map((n) => n / sum) : [1, 0, 0, 0];
}

/** The hour that most of it is; `now`, the one it was, as long as no other is more. */
export function hourOf(shares, now = 0) {
  return shares.reduce((best, s, i) => (s > shares[best] ? i : best), now);
}

/** The same shares, the greater ones greater: for what does change little by little, the light in
 *  the room and how many windows are lit, so that it is not long between two hours either. */
export function settled(shares) {
  const steep = shares.map((s) => s ** 3), sum = steep.reduce((a, b) => a + b, 0);
  return steep.map((s) => s / sum);
}

const rgb = (name) => [1, 3, 5].map((i) => parseInt(PAL[name].slice(i, i + 2), 16));
const RGB = Object.fromEntries(NAMES.map((name) => [name, rgb(name)]));
// What is not a light stays blue or grey on its way from one colour to another, with the violets of
// dawn and dusk only while it is dawn or dusk; a light and the sky may also turn warm.
const names = (what) => NAMES.filter((n) => what.test(n));
const WARM = names(/^([wtrcg]\d|s[345]|k[4-7]|o\d)$/), SKYLIGHT = "s4 s5 w7 w8 c2".split(" ");
const lists = new Map();
function listsFor(key) {
  if (!lists.has(key)) {
    const cool = names(new RegExp(`^(k[0-3]|[ba]\\d${["", "|l\\d|p2", "|d\\d", "|p\\d"][key]})$`));
    lists.set(key, { cool, any: [...cool, ...WARM], sky: [...cool, ...SKYLIGHT], found: { cool: new Map(), any: new Map(), sky: new Map() } });
  }
  return lists.get(key);
}
const code = (c) => c[0] << 16 | c[1] << 8 | c[2], EXACT = new Map(NAMES.map((n) => [code(RGB[n]), n]));
const REMEMBER = 3000;                 // colours worked out before, for each list: they come again and again, but not for ever
/** The colour of `which` list ("cool", "any", "sky") nearest to [r, g, b]. */
function nearest(c, among, which) {
  c = c.map(Math.round);
  const key = code(c), found = among.found[which];
  if (EXACT.has(key)) return EXACT.get(key);
  if (found.has(key)) return found.get(key);
  let best = 1e9, name = "k0";
  for (const n of among[which]) {
    const p = RGB[n], e = .35 * (p[0] - c[0]) ** 2 + .45 * (p[1] - c[1]) ** 2 + .3 * (p[2] - c[2]) ** 2;
    if (e < best) { best = e; name = n; }
  }
  if (found.size >= REMEMBER) found.clear();
  found.set(key, name);
  return name;
}
const towards = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);

export const WIDE = 64, STEPS = 8;
// Rows of the table: walls at 0 to 7 steps into the mist, near things, one and two steps
// lighter, what the sky and the ground are made of.
export const ROW = { walls: 0, near: STEPS, gleam: STEPS + 1, bright: STEPS + 2, sky: STEPS + 3, count: STEPS + 4 };
// Columns of the last row.
export const COL = { band: 0, cloud: 6, orb: 10, star: 13, snow: 15, bolt: 17, flake: 20 };

// What shines by itself: mist takes less from it, and by day it may be of any colour.
const GLOWS = new Set(NAMES.filter((n) => /^([wtr]\d|b[56]|c\d)$/.test(n)));
/** Every hour's own colours: hour -> row -> column -> [r, g, b]. The mist of the night goes by AIR. */
const OWN = Object.fromEntries(HOURS.map((hour) => {
  const look = LOOKS[hour], rows = [], fog = RGB[look.fog], out = (n) => look.walls[n] ?? n;
  for (let s = 0; s < STEPS; s++) rows.push(NAMES.map((n) => {
    if (hour === "night") { for (let k = 0; k < s; k++) n = AIR[n] ?? n; return RGB[n]; }
    return towards(RGB[out(n)], fog, 1 - .7 ** (GLOWS.has(n) ? s * .3 : s));
  }));
  rows.push(NAMES.map((n) => RGB[look.near[n] ?? n]));
  const gleam = RGB[look.gleam];
  rows.push(NAMES.map((n) => (hour === "night" && AIR[n] ? RGB[AIR[n]] : towards(RGB[n], gleam, .3))));
  rows.push(NAMES.map((n) => towards(RGB[n], gleam, .55)));
  rows.push([look.sky, look.cloud, look.orb, "b5 c1", look.snow, look.bolt, look.flake].join(" ").split(" ").map((n) => RGB[n]));
  return [hour, rows];
}));

/**
 * Fill `data` (WIDE x ROW.count, one byte a colour) for the hour that most of `shares` is. `gloom`: 0 to 1,
 * how much heavy cloud takes from the light. `flat`: 0 to 1, how much of the sky's own colours a closed cover hides.
 */
export function tables(shares, { gloom = 0, flat = 0 } = {}, data = new Uint8Array(WIDE * ROW.count)) {
  const hour = hourOf(shares), own = OWN[HOURS[hour]], among = listsFor(hour);
  for (let row = 0; row < ROW.count; row++) {
    const n = own[row].length;
    for (let i = 0; i < n; i++) {
      const c = [...own[row][i]];
      const sky = row === ROW.sky, lit = sky ? i >= COL.star : row > ROW.near || GLOWS.has(NAMES[i]);
      if (!lit && (gloom || flat)) {
        if (sky && i < COL.orb && flat) { const grey = c[0] * .3 + c[1] * .4 + c[2] * .3; c.forEach((v, k) => { c[k] = v + (grey * [.86, 1, 1.12][k] - v) * flat * .5; }); }
        // Heavy clouds: their folds go black before what is behind them does.
        const dim = 1 - gloom * (sky ? [.56, .4, .18, .1][i - COL.cloud] ?? .38 : .3);
        for (let k = 0; k < 3; k++) c[k] *= dim;
      }
      data[row * WIDE + i] = IDX[nearest(c, among, sky || row > ROW.near && /^[kbacpld]/.test(NAMES[i]) ? "sky" : /^[kba]/.test(NAMES[i]) && !GLOWS.has(NAMES[i]) ? "cool" : "any")];
    }
  }
  return data;
}

/** On the way to the next hour its colours come in on this many dots of each 4 x 4, in this order. */
export const DOTS = 16, PATTERN = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
/** Where the texture says how many of them have changed over (a column no colour has). */
export const TURNED = WIDE - 1;
/** The table as a texture, twice: the hour that is, and above it the one that comes. `fill(from, to, dots, weather)`
 *  sets both, of HOURS by number. */
export function hourTexture() {
  const size = WIDE * ROW.count, t = new THREE.DataTexture(new Uint8Array(2 * size), WIDE, 2 * ROW.count, THREE.RedFormat, THREE.UnsignedByteType);
  const only = (hour) => HOURS.map((_, i) => +(i === hour));
  t.minFilter = t.magFilter = THREE.NearestFilter;
  t.unpackAlignment = 1;
  return { texture: t, fill(from, to, dots, weather) {
    const data = t.image.data;
    tables(only(from), weather, data.subarray(0, size));
    if (dots) tables(only(to), weather, data.subarray(size));
    data[TURNED] = dots;
    t.needsUpdate = true;
  } };
}

/** The window's light now: {moon, street, sky: [r, g, b], desk}. */
export function roomLight(shares, gloom = 0) {
  const out = { moon: [0, 0, 0], street: [0, 0, 0], sky: [0, 0, 0], desk: 0 };
  shares.forEach((s, i) => {
    const of = ROOM[HOURS[i]];
    for (const name of ["moon", "street", "sky"]) for (let k = 0; k < 3; k++) out[name][k] += of[name][k] * s;
    out.desk += of.desk * s;
  });
  for (const [name, much] of [["moon", .45], ["street", .5], ["sky", .12]]) out[name] = out[name].map((v) => v * (1 - much * gloom));
  return out;
}
/** What a look says as a number, for these shares. */
export const mixed = (shares, of) => shares.reduce((sum, s, i) => sum + s * of(LOOKS[HOURS[i]]), 0);
