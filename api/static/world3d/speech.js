// /world in three.js: what somebody says, in a bubble beside him. One at a time. The words
// are Python's, as they come (`room.said`, or the director's own line), in the room's letters,
// broken into lines and never cut: a line that does not fit is said in Python's shorter
// words, or not at all. A bubble never lies over a screen, so never over a price or a guess.
//
// It is a flat sign in front of the room: a few flat pieces whose pixels are read from the
// same sheet the screens are written on (`over` in material.js).
import { THREE, V, WIDE as ROOM, add } from "./kit.js";
import { mat } from "./material.js";
import { Mover } from "./mover.js";
import { FONTS } from "./font.js";
import { panels } from "./panels.js";

export const SAY = { least: 5, most: 9, letter: .055, wait: 20, gap: .6, waiting: 3 };
const FONT = "body", LINE = 13, PAD = [8, 6], WIDE = 184, ROWS = 4, TAIL = 7, W = 960, H = 480;
// Paper, edge and ink of each: the robot's is its glass, square; the trader's is lamp light, round.
export const LOOKS = { robot: { paper: "t2", edge: "t6", ink: "t7", cut: 1 }, trader: { paper: "w3", edge: "w6", ink: "w8", cut: 3 } };

const widthOf = (text) => [...text].reduce((sum, c) => sum + (FONTS[FONT].g[c] ?? FONTS[FONT].g["?"])[0], 0);
/** Whether every letter of it is one the room has. */
export const readable = (text) => [...text].every((c) => c === "?" || FONTS[FONT].g[c]);
/** `text` in lines no wider than `wide`, or null: a word too long, or too many lines. */
export function wrapText(text, wide = WIDE - 2 * PAD[0], rows = ROWS) {
  const lines = [];
  for (const word of text.trim().split(/\s+/)) {
    if (widthOf(word) - 1 > wide) return null;
    const last = lines.at(-1), longer = last === undefined ? null : last + " " + word;
    if (longer !== null && widthOf(longer) - 1 <= wide) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  return lines.length && lines[0] && lines.length <= rows ? lines : null;
}
/** The first of `tries` that can be said -> its lines, or null. */
export function wording(tries) {
  for (const text of tries) {
    if (typeof text !== "string" || !text.trim() || !readable(text.trim())) continue;
    const lines = wrapText(text);
    if (lines) return lines;
  }
  return null;
}
export const secondsFor = (lines) => Math.min(SAY.most, Math.max(SAY.least, 2.5 + SAY.letter * lines.join(" ").length));

/** The box around the glass of a screen, [x, y, w, h]. */
export const boxOf = ({ tl, tr, bl, br }) => { const x = Math.min(tl[0], bl[0]), y = Math.min(tl[1], tr[1]); return [x, y, Math.max(tr[0], br[0]) - x, Math.max(bl[1], br[1]) - y]; };
export const meets = ([a, b, w, h], [c, d, u, v], by = 0) => a < c + u + by && c < a + w + by && b < d + v + by && d < b + h + by;
/**
 * Where a bubble of `w` by `h` pixels goes for a speaker whose head is `head` [x, y, w, h]:
 * beside, above or below it, off every screen (`taken`) and the head. -> {box, tail, side} or null
 */
export function placeBubble(head, w, h, taken) {
  const [x, y, hw, hh] = head, mid = x + hw / 2, right = x + hw + TAIL + 3, left = x - TAIL - 3 - w;
  const tries = [];
  for (const down of [hh * .4, hh * .8, hh, hh * .1, 1.3 * hh]) tries.push(["left", left, y + down - h / 2], ["right", right, y + down - h / 2]);
  for (const part of [.5, .2, .8]) tries.push(["above", mid - w * part, y - TAIL - 3 - h]);
  for (const [side, bx, by] of tries) {
    const box = [Math.round(bx), Math.round(by), w, h];
    if (box[0] < 4 || box[1] < 4 || box[0] + w > W - 4 || box[1] + h > H - 4) continue;
    if (taken.some((one) => meets(box, one, 2)) || meets(box, head)) continue;
    const at = side === "above" ? Math.max(box[0] + 8, Math.min(box[0] + w - 8, Math.round(mid))) : Math.max(box[1] + 8, Math.min(box[1] + h - 8, Math.round(y + hh * .6)));
    const point = side === "above" ? [at - 4, box[1] + h, 9, TAIL] : [side === "left" ? box[0] + w : box[0] - TAIL, at - 4, TAIL, 9];
    if (!taken.some((one) => meets(point, one))) return { box, tail: at, side };
  }
  return null;
}

const DEPTH = { wide: 7, near: 1 };    // metres before the eye: in front of everything there
/** The bubble as a thing the renderer can show: `lay(place, cut)` shapes it. */
function makeSign() {
  const root = new THREE.Group(), glass = mat("navy", { over: 1, noedge: 1 }), pieces = [];
  for (let i = 0; i < 4 + TAIL; i++) {
    const joint = new THREE.Group();
    root.add(joint);
    add(new THREE.PlaneGeometry(1, 1), glass, null, joint, { cast: false });
    pieces.push(joint);
  }
  const mover = new Mover(root);
  let unit = 1, mx = 0, my = 0;
  mover.flat = true;
  // A joint so that its piece covers exactly these pixels.
  const cover = (joint, x, y, w, h) => {
    joint.scale.set(w * unit, h * unit, 1);
    joint.position.set((x + w / 2 - mx) * unit, -((y + h / 2) - my) * unit, 0);
  };
  return {
    mover,
    /** It hangs before the camera of this view. */
    hang({ name, camera, lens, centre }) {
      const far = name === ROOM.name ? DEPTH.wide : DEPTH.near;
      root.quaternion.copy(camera.quaternion);
      root.position.copy(camera.position).addScaledVector(V(0, 0, -1).applyQuaternion(camera.quaternion), far);
      unit = far / lens / 480;
      [mx, my] = centre;
    },
    lay({ box: [x, y, w, h], tail, side: way }, cut) {
      const n = pieces.length;
      for (let i = 0; i < 4; i++) { const step = i * cut / 3; cover(pieces[i], x + Math.round(cut - step), y + Math.round(step), w - 2 * Math.round(cut - step), h - 2 * Math.round(step)); }
      for (let i = 4; i < n; i++) {
        const k = i - 4, thick = Math.max(1, TAIL - k) | 1, off = tail - (thick >> 1);
        if (way === "above") cover(pieces[i], off, y + h + k, thick, 1);
        else cover(pieces[i], way === "left" ? x + w + k : x - 1 - k, off, 1, thick);
      }
    },
  };
}

/** Writes the bubble on the sheet. -> the pixels touched, [x, y, w, h] */
export function paintBubble(surface, { lines, look, box: [x, y, w, h], tail, side }) {
  const { paper, edge, ink, cut } = LOOKS[look], { g } = FONTS[FONT];
  surface.fill(x, y, w, h, edge);
  for (let row = 1; row < h - 1; row++) {
    const near = Math.min(row, h - 1 - row), inset = Math.max(1, near < cut ? cut - near + 1 : 1);
    surface.fill(x + inset, y + row, w - 2 * inset, 1, paper);
  }
  // The tail, from the bubble outwards, its paper one pixel inside its edge.
  for (const [by, colour] of [[0, edge], [2, paper]]) for (let k = by ? -1 : 0; k < TAIL - by; k++) {
    const thick = (Math.max(1, TAIL - Math.max(k, 0)) | 1) - by, off = tail - (thick >> 1);
    if (thick < 1) continue;
    if (side === "above") surface.fill(off, y + h + k, thick, 1, colour);
    else surface.fill(side === "left" ? x + w + k : x - 1 - k, off, 1, thick, colour);
  }
  lines.forEach((line, row) => {
    let X = x + PAD[0];
    const Y = y + PAD[1] + 8 + row * LINE;
    for (const c of line) { const [advance, bits] = g[c] ?? g["?"]; for (const [a, b] of bits) surface.fill(X + a, Y + b, 1, 1, ink); X += advance; }
  });
  const [left, end, foot] = [Math.max(0, x - TAIL), Math.min(W, x + w + TAIL), Math.min(H, y + h + TAIL)];
  return [left, y, end - left, foot - y];
}

/** `headOf(who, view)`: [x, y, w, h] of that head in this view of the room (kit.js), or null.
 *  `blocked(view)`: the boxes no bubble may touch, the screens. `ready()`: whether the
 *  painted bubble has reached the GPU. `write()`: paint it now; `show(on)`: put the sign up. */
export function makeSpeech({ headOf, write, ready, show, sign = makeSign(), blocked = () => [...panels.values()].map(boxOf), wall = () => Date.now() }) {
  let queue = [], now = null, gap = 0, view = ROOM;
  // Where the bubble that is up goes in a view of the room, or null: no room for it there.
  function placeIn(seen) {
    if (now.places.has(seen)) return now.places.get(seen);
    const head = headOf(now.who, seen), place = head && placeBubble(head, now.w, now.h, blocked(seen));
    now.places.set(seen, place);
    return place;
  }
  sign.hang(view);
  function next() {
    while (queue.length) {
      const [one] = queue, { who, tries, came } = one, lines = wording(tries);
      queue.shift();
      if (!lines) continue;
      const w = Math.max(...lines.map(widthOf)) - 1 + 2 * PAD[0], h = lines.length * LINE - 2 + 2 * PAD[1];
      now = { who, came, look: who, lines, w, h, places: new Map(), left: secondsFor(lines), up: false };
      const place = placeIn(view);
      if (!place) {
        now = null;
        if (view === ROOM) continue;
        queue.unshift(one);                       // no room for it in a close-up: soon the room is back
        return;
      }
      sign.lay(place, LOOKS[who].cut);
      write();
      return;
    }
  }
  return {
    mover: sign.mover,
    /** `tries`: Python's wordings, the best first. */
    say(who, tries) { queue.push({ who, tries, came: wall(), waited: 0 }); if (queue.length > SAY.waiting) queue.shift(); },
    /** Pictures are drawn again after a gap: a line from before `since` (ms, wall clock) is not
     *  said any more, and a bubble with one goes at once. */
    back(since) {
      queue = queue.filter((one) => one.came >= since);
      if (now && now.came < since) { now = null; gap = 0; show(false); }
    },
    tick(dt, still = () => true) {
      for (const one of queue) one.waited += dt;
      queue = queue.some((one) => one.waited > SAY.wait) ? queue.filter((one) => one.waited <= SAY.wait) : queue;
      if (now) {
        if (!now.up) { if (ready()) { now.up = true; show(true); } return; }
        if ((now.left -= dt) <= 0) { now = null; gap = SAY.gap; show(false); }
      } else if ((gap -= dt) <= 0 && queue.length && still(queue[0].who)) next();
    },
    /** The bubble on the sheet of a view. */
    paint(surface, seen = view) {
      const place = now && placeIn(seen);
      return place ? paintBubble(surface, { ...now, ...place }) : [0, 0, 1, 1];
    },
    /** Whether whoever speaks can be read in this view too. */
    fits: (seen) => !now || Boolean(placeIn(seen)),
    /** This is the view on the screen now; its sheet already has the bubble. */
    seen(next) {
      view = next;
      sign.hang(view);
      const place = now && placeIn(view);
      if (place) sign.lay(place, LOOKS[now.who].cut);
      else if (now) { now = null; show(false); }
    },
    get now() { return now; }, get waiting() { return queue.length; },
  };
}
