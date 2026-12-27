// /world in three.js: his face, placed by hand. Each expression is a small picture, one letter per
// screen pixel, drawn for the way the head is turned in that pose. The pixels
// are glued to the head: they move with it as a block while it hardly turns
// (breathing), and one by one while it swings to another pose.
import { camPos, ray, camAt, depthOf, project, placement } from './trader_cam.js';
import { solve } from './skeleton.js';
import { FACES } from './faces.js';

/** dots: [pixel x, pixel y, depth, letter]; a letter of ink is a material of trader_core's table, 'ink' + letter */
function put(g, dots) { for (const [x, y, z, c] of dots) g.points(c, g.local(camAt(ray(x + .5, y + .5), z - .035))); }
const pixel = (g, q) => { const w = g.world(q), [x, y] = project(w); return [Math.floor(x), Math.floor(y), depthOf(w)]; };
const anchorOf = (hd) => hd.h(.09, 0, 0);

const glued = {}, placed = (place) => { const p = placement(place); return { world: p.toWorld, local: p.toLocal }; };
function glue(name, pose, headBody) { // the pixels of an expression as points on the head, once
  const g = placed(pose.place), last = {};
  const hd = headBody(solve({ ...pose, breath: 0 })), [ax, ay, az] = pixel(g, anchorOf(hd)), out = [], { at: [ox, oy], px, more = '' } = FACES[name];
  const list = px.flatMap((row, r) => [...row].map((c, k) => [ox + k, oy + r, c])).filter((q) => q[2] !== '.');
  for (const m of more.split(';').filter(Boolean)) { const [c, at] = m.trim().split(':'); for (const q of at.split(' ')) list.push([...q.split(',').map(Number), c]); } // later pixels win
  for (const q of list) last[q[0] + ',' + q[1]] = q;
  for (const [dx, dy, c] of Object.values(last)) {
    const x = ax + dx, y = ay + dy, d = ray(x + .5, y + .5); let z = az - .16, hit = false;
    for (let i = 0; i < 90 && z < az + .16; i++) { const q = g.local(camAt(d, z)), v = Math.min(hd.f(...q), hd.hair(...q)); if (v < .0006) { hit = true; break; } z += Math.max(v * .8, .0008); }
    if (!hit) z = az; const q = g.local(camAt(d, z)); out.push({ dx, dy, dz: z - az, l: hd.local(...q), c }); }
  return { dots: out, F: hd.R.F, U: hd.R.U, yaw: pose.place[2] };
}
export function drawFace(g, hd, p, headBody) {
  const [ax, ay, az] = pixel(g, anchorOf(hd)); g.anchor = [ax, ay]; if (!FACES[p.face]) return;
  const s = glued[p.face] ||= glue(p.face, p.home, headBody), same = hd.R.F.reduce((a, v, i) => a + v * s.F[i], 0) + hd.R.U.reduce((a, v, i) => a + v * s.U[i], 0) - Math.abs(p.place[2] - s.yaw) > 1.997;
  if (same) return put(g, s.dots.map((d) => [ax + d.dx, ay + d.dy, az + d.dz, d.c]));
  const by = new Map(); for (const d of s.dots) { const q = [...pixel(g, hd.h(...d.l)), d.c]; by.set(q[0] * 1000 + q[1], q); }
  for (const [k, q] of [...by]) for (const e of [1, 1000]) { const r = by.get(k + 2 * e); if (r && !by.has(k + e)) by.set(k + e, [q[0] + (e > 1 ? 1 : 0), q[1] + (e > 1 ? 0 : 1), q[2], '2345'.includes(q[3]) ? q[3] : r[3]]); } // close the gaps the turn tears open
  put(g, [...by.values()]);
}
/** Thin drawn lines (between fingers, folds in the jeans): each is [letter, a, b, ...] with points on or just in `f`, the letter also as a function of the point; only what the camera can see of it is drawn, never two lines touching, and no crumbs. */
export function drawLines(g, f, lines, deep = .02) {
  const all = new Map();
  for (const [c, ...pts] of lines) { const dots = new Map(); for (let i = 1; i < pts.length; i++) {
    const [a, b] = [pts[i - 1], pts[i]].map((q) => { const w = g.world(q); return [...project(w), depthOf(w)]; }), n = Math.max(1, Math.round(Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]))));
    for (let k = 0; k <= n; k++) { const t = k / n, x = Math.floor(a[0] + (b[0] - a[0]) * t), y = Math.floor(a[1] + (b[1] - a[1]) * t), z0 = a[2] + (b[2] - a[2]) * t, d = ray(x + .5, y + .5); let z = z0 - .12;
      for (let s = 0; s < 60 && z < z0 + .04; s++) { const v = f(...g.local(camAt(d, z))); if (v < .0012) { if (z > z0 - deep) { const q = g.local(camAt(d, z)), l = typeof c === 'function' ? c(q) : c; if (l) dots.set(x + ',' + y, [x, y, z + .022, l]); } break; } z += Math.max(v * .8, .001); } } }
    const free = [...dots].filter(([, [x, y]]) => ![-1, 0, 1].some((a) => [-1, 0, 1].some((b) => all.has((x + a) + ',' + (y + b))))); if (free.length > 2) for (const [k, q] of free) all.set(k, q); }
  put(g, [...all.values()]);
}
