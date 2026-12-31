// /world in three.js: the trader's bones. A pose is plain numbers: where the hips are, how pelvis,
// chest, neck and head are turned, and where wrists and ankles must BE. The
// elbows and knees are solved from that, so hands and feet stay where they
// touch and bones never stretch, also halfway between two poses.
// Chair-local axes: he faces -x, y up, +z is his left (our side). Metres, radians.
export const add3 = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
export const sub3 = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const norm3 = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
export const cross3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const mix3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const comb = (a, x, b, y) => [a[0] * x + b[0] * y, a[1] * x + b[1] * y, a[2] * x + b[2] * y];

// A man of 1.79 m, bones by the usual shares of a man's height (upper arm .17, trunk .26, shoulders .21 between the joints).
export const BONE = { thigh: .44, shin: .435, arm: .305, fore: .258, hipHalf: .090, waist: .13, chest: .405, shoulderUp: .345, shoulderHalf: .188, neck: .099 };

/** yaw>0 turns to us, lean>0 leans back, roll>0 tips towards us */
export function frame([yaw, lean, roll]) {
  let F = [-1, 0, 0], U = [0, 1, 0], S = [0, 0, 1], c = Math.cos(yaw), s = Math.sin(yaw);
  [F, S] = [comb(F, c, S, s), comb(S, c, F, -s)]; c = Math.cos(lean); s = Math.sin(lean);
  [U, F] = [comb(U, c, F, -s), comb(F, c, U, s)]; c = Math.cos(roll); s = Math.sin(roll);
  [U, S] = [comb(U, c, S, s), comb(S, c, U, -s)]; return { F, U, S };
}
/** point at f forward, u up, s to his left of o */
export const at = (o, R, f, u, s) => [0, 1, 2].map((i) => o[i] + R.F[i] * f + R.U[i] * u + R.S[i] * s);

/** two bones from a to t, bending towards pole */
function reach(a, t, l1, l2, pole, name) {
  let v = sub3(t, a), d = Math.hypot(...v); const top = (l1 + l2) * .997;
  if (d > top) { if (d > top + .012) console.log(`reach ${name} short by ${(d - top).toFixed(3)}`); t = add3(a, v, top / d); v = sub3(t, a); d = top; }
  const n = norm3(v), k = (l1 * l1 - l2 * l2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, l1 * l1 - k * k));
  const p = norm3(add3(pole, n, -dot3(pole, n))); return [add3(add3(a, n, k), p, h), t];
}

export function solve(p) {
  const B = BONE, br = p.breath || 0, j = { pelvisR: frame(p.pelvisR), chestR: frame(p.chestR), neckR: frame(p.neckR), headR: frame(p.headR) };
  j.pelvis = p.pelvis; j.waist = at(j.pelvis, j.pelvisR, 0, B.waist, 0);
  j.neck = at(j.waist, j.chestR, -.018, B.chest + br * .006, 0);
  j.skull = at(j.neck, j.neckR, 0, B.neck, 0); j.head = at(j.skull, j.headR, .012, .082, 0);
  for (const [k, s] of [['N', 1], ['F', -1]]) {
    const h = p['hand' + k], f = p['foot' + k], sh = p['shoulder' + k];
    j['shoulder' + k] = at(j.waist, j.chestR, sh[0], B.shoulderUp + sh[1] + br * .006, s * B.shoulderHalf);
    [j['elbow' + k], j['wrist' + k]] = reach(j['shoulder' + k], h.at, B.arm, B.fore, h.pole, 'hand' + k);
    j['hip' + k] = at(j.pelvis, j.pelvisR, 0, 0, s * B.hipHalf);
    [j['knee' + k], j['ankle' + k]] = reach(j['hip' + k], f.at, B.thigh, B.shin, f.pole, 'foot' + k);
    // foot: heading in the floor plane, pitch>0 lifts the toes, tip>0 rolls it outwards
    const c = Math.cos(f.turn), q = Math.sin(f.turn), cp = Math.cos(f.pitch), sp = Math.sin(f.pitch), d = [-c * cp, sp, q * cp], side = [q, 0, c];
    const ct = Math.cos(f.tip * s), st = Math.sin(f.tip * s); let n = cross3(side, d); if (n[1] < 0) n = n.map((v) => -v);
    j['foot' + k] = { d, n: comb(n, ct, side, st), s: comb(side, ct, n, -st) };
    const hd = norm3(h.dir); let hs = norm3(cross3(hd, h.back)); j['hand' + k] = { d: hd, s: hs, n: cross3(hs, hd), side: s, curl: h.curl, thumb: h.thumb };
  }
  return j;
}

export function mixPose(a, b, t) {
  if (typeof a === 'number') return a + (b - a) * t;
  if (Array.isArray(a)) return a.map((v, i) => mixPose(v, b[i], t));
  if (a && typeof a === 'object') return Object.fromEntries(Object.keys(a).map((k) => [k, mixPose(a[k], b[k], t)]));
  return t < .5 ? a : b;
}
