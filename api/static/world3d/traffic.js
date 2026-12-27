// /world in three.js: what flies over the city. Every vehicle keeps to a lane: a row, a
// distance and a direction. It moves by whole pixels, so its shape never shimmers, and
// turns back far outside the window, so none appears or vanishes in view. The buildings
// in front of a lane hide it.
import { RIDE } from "./city_kit.js";

// Seen from the side, nose to the right. b body, l its light upper edge, c cabin, g glow
// under it, w front lamp, W its bright middle, r tail lamp, k underside.
const KINDS = {
  car: ["      lllllll       ", "    llccckcccl      ", " rrlbbbbbkbbbbblll  ", "rrbbbbbbbbbbbbbbbbww", " rbbbbbbbbbbbbbbbbWW", "   kkggggggggggkk   "],
  van: ["   lllllllllllll    ", "  lbbbbbbbbbblccl   ", "rrlbbkbbbbkbbbcccbl ", "rrbbbkbbbbkbbbbbbbww", " rbbbbbbbbbbbbbbbbWW", "   kkggggggggggkk   "],
  small: ["   lll   ", "rlbccbbbW", " bbbbbbb ", "  g   g  "],
  far: [" bb  ", "rbbbW"],
  freighter: ["                          lll   ", "  llllllllllllllllllllll lccl   ", " lbbkbbbkbbbkbbbkbbbkbbblbbbbbW ", "rbbbkbbbkbbbkbbbkbbbkbbbbbbbbbWW", "rbbbbbbbbbbbbbbbbbbbbbbbbbbbbb  ", "   gg    w    gg    w    gg     "],
  drone: ["lll lll", " kbbbk ", "  r w  "],
};
const PAINT = {
  dark: { b: "k3", l: "k6", c: "t5", g: "t5", w: "w7", W: "w8", r: "r5", k: "k1" },
  warm: { b: "w3", l: "w5", c: "w7", g: "w5", w: "w7", W: "w8", r: "r5", k: "k1" },
  pale: { b: "b2", l: "b4", c: "b5", g: "t5", w: "c1", W: "c2", r: "r5", k: "k3" },
};
// Three distances: before the middle row, between it and the towers, behind the towers.
// `from`: where its left end is when the page opens.
const FLEET = [
  { kind: "car", paint: "dark", y: 124, d: 78, way: 1, speed: 15, from: 742, rest: 500 },
  { kind: "van", paint: "warm", y: 136, d: 80, way: -1, speed: 11, from: 1210, rest: 520 },
  { kind: "car", paint: "warm", y: 124, d: 78, way: 1, speed: 15, from: 360, rest: 500 },
  { kind: "small", paint: "dark", y: 142, d: 126, way: 1, speed: 9, from: 690, rest: 430 },
  { kind: "small", paint: "warm", y: 142, d: 126, way: 1, speed: 9, from: 560, rest: 430 },
  { kind: "small", paint: "pale", y: 98, d: 128, way: -1, speed: 8, from: 857, rest: 460 },
  { kind: "small", paint: "dark", y: 98, d: 128, way: -1, speed: 8, from: 1040, rest: 460 },
  { kind: "far", paint: "pale", y: 114, d: 270, way: 1, speed: 4, from: 732, rest: 210 },
  { kind: "far", paint: "pale", y: 114, d: 270, way: 1, speed: 4, from: 815, rest: 210 },
  { kind: "far", paint: "pale", y: 131, d: 270, way: -1, speed: 5, from: 763, rest: 240 },
  { kind: "freighter", paint: "pale", y: 70, d: 230, way: -1, speed: 3, from: 960, rest: 700 },
  { kind: "drone", paint: "dark", y: 166, d: 70, way: 1, speed: 6, from: 600, rest: 340 },
];
// A little more than the drawn city, from its left edge (WINDOW in renderer.js) to the picture's right edge.
const FROM = 580, TO = 970;

/** Draw the vehicles into the city's live dots. -> what `drive` needs. */
export function launch(city) {
  const fleet = FLEET.map((v, n) => {
    const rows = KINDS[v.kind], width = Math.max(...rows.map((line) => line.length));
    rows.forEach((line, j) => [...line].forEach((letter, i) => {
      if (letter !== " ") city.alive(v.way > 0 ? i : width - 1 - i, v.y + j, v.d, RIDE, n, 0, 0, PAINT[v.paint][letter]);
    }));
    return { ...v, width };
  });
  return { fleet, at: null };
}

/** Every vehicle where it is `t` seconds after the page opened: the column of its left end. */
export function drive({ fleet, at }, t) {
  fleet.forEach(({ way, speed, from, rest, width }, i) => {
    const lo = FROM - width - rest / 2, span = TO - FROM + width + rest;
    at[i] = lo + Math.floor((((from + way * speed * t - lo) % span) + span) % span);
  });
}
