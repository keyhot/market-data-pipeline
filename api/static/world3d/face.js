// /world in three.js: his face. Each expression is two small pictures, one letter per screen pixel, for
// the way the head is turned in that pose: `far` as the camera of the whole room sees him, `near`
// as his close-up does. Only what is drawn is in them (eyes, brows, mouth, a few shadows); the skin is
// lit like the rest of him. The pixels are glued to the head: they move with it as a block while it
// hardly turns (breathing), and one by one while it swings to another pose.
import { CLOSE, WHOLE, placement } from './trader_cam.js';
import { solve } from './skeleton.js';
import { FACES } from './faces.js';

/** dots: [pixel x, pixel y, depth, letter]; a letter of ink is a material of trader_core's table, 'ink' + letter. `which`: the only picture they are for */
function put(g, dots, cam = WHOLE, which) { for (const [x, y, z, c] of dots) g.points(c, g.local(cam.at(cam.ray(x + .5, y + .5), z - .035)), which); }
const pixel = (g, q, cam) => { const w = g.world(q), [x, y] = cam.project(w); return [Math.floor(x), Math.floor(y), cam.depth(w)]; };
const anchorOf = (hd) => hd.h(.09, 0, 0);

const glued = {}, placed = (place) => { const p = placement(place); return { world: p.toWorld, local: p.toLocal }; };
function glue({ at: [ox, oy], px }, pose, headBody, cam) { // the pixels of a picture as points on the head, once
  const g = placed(pose.place), hd = headBody(solve({ ...pose, breath: 0 })), [ax, ay, az] = pixel(g, anchorOf(hd), cam), out = [];
  px.forEach((row, r) => [...row].forEach((c, k) => { if (c === '.') return;
    const dx = ox + k, dy = oy + r, d = cam.ray(ax + dx + .5, ay + dy + .5); let z = az - .16, hit = false;
    for (let i = 0; i < 90 && z < az + .16; i++) { const q = g.local(cam.at(d, z)), v = Math.min(hd.f(...q), hd.hair(...q)); if (v < .0006) { hit = true; break; } z += Math.max(v * .8, .0008); }
    if (!hit) z = az; out.push({ dx, dy, dz: z - az, l: hd.local(...g.local(cam.at(d, z))), c }); }));
  return { dots: out, F: hd.R.F, U: hd.R.U, yaw: pose.place[2] };
}
export function drawFace(g, hd, p, headBody) {
  g.anchor = pixel(g, anchorOf(hd), WHOLE).slice(0, 2); if (!FACES[p.face]) return;
  for (const [which, cam] of [['far', WHOLE], ['near', CLOSE]]) {
    const s = glued[p.face + which] ||= glue(FACES[p.face][which], p.home, headBody, cam), [ax, ay, az] = pixel(g, anchorOf(hd), cam);
    const same = hd.R.F.reduce((a, v, i) => a + v * s.F[i], 0) + hd.R.U.reduce((a, v, i) => a + v * s.U[i], 0) - Math.abs(p.place[2] - s.yaw) > 1.997;
    if (same) { put(g, s.dots.map((d) => [ax + d.dx, ay + d.dy, az + d.dz, d.c]), cam, which); continue; }
    const by = new Map(); for (const d of s.dots) { const q = [...pixel(g, hd.h(...d.l), cam), d.c]; by.set(q[0] * 1000 + q[1], q); }
    for (const [k, q] of [...by]) for (const e of [1, 1000]) { const r = by.get(k + 2 * e); if (r && r[3] === q[3] && !by.has(k + e)) by.set(k + e, [q[0] + (e > 1 ? 1 : 0), q[1] + (e > 1 ? 0 : 1), q[2], q[3]]); } // close the gaps the turn tears into one line, and never join an eye to its brow
    put(g, [...by.values()], cam, which);
  }
}
/** Thin drawn lines (between fingers, folds in the jeans): each is [letter, a, b, ...] with points on or just in `f`, the letter also as a function of the point; only what the camera can see of it is drawn, never two lines touching, and no crumbs. */
export function drawLines(g, f, lines, deep = .02) {
  const all = new Map();
  for (const [c, ...pts] of lines) { const dots = new Map(); for (let i = 1; i < pts.length; i++) {
    const [a, b] = [pts[i - 1], pts[i]].map((q) => { const w = g.world(q); return [...WHOLE.project(w), WHOLE.depth(w)]; }), n = Math.max(1, Math.round(Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]))));
    for (let k = 0; k <= n; k++) { const t = k / n, x = Math.floor(a[0] + (b[0] - a[0]) * t), y = Math.floor(a[1] + (b[1] - a[1]) * t), z0 = a[2] + (b[2] - a[2]) * t, d = WHOLE.ray(x + .5, y + .5); let z = z0 - .12;
      for (let s = 0; s < 60 && z < z0 + .04; s++) { const v = f(...g.local(WHOLE.at(d, z))); if (v < .0012) { if (z > z0 - deep) { const q = g.local(WHOLE.at(d, z)), l = typeof c === 'function' ? c(q) : c; if (l) dots.set(x + ',' + y, [x, y, z + .022, l]); } break; } z += Math.max(v * .8, .001); } } }
    const free = [...dots].filter(([, [x, y]]) => ![-1, 0, 1].some((a) => [-1, 0, 1].some((b) => all.has((x + a) + ',' + (y + b))))); if (free.length > 2) for (const [k, q] of free) all.set(k, q); }
  put(g, [...all.values()]);
}
