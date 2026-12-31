// /world in three.js: the trader and his chair, as numbers: no three.js in here, so a Web Worker can
// make him. skeleton.js says where the joints are, poses.js holds the poses,
// face.js draws the face by hand; here each garment is one soft body wrapped
// round the joints, and its folds follow from the bends. What comes out is a
// `Body` (parts with a material number each, a few instanced primitives, points);
// pack.js makes one buffer of it and wardrobe.js shows that.
import { limb, egg, rbox, blend, skinRaw as skin, smin, smax, ridge } from './sdf_core.js';
import { solve, at, add3, sub3, dot3, norm3, cross3, mix3, mixPose, frame } from './skeleton.js';
import { POSES } from './poses.js';
import { drawFace, drawLines } from './face.js';
import { fwd, placement, right } from './trader_cam.js';

const S = 0.011, lerp = (a, b, t) => a + (b - a) * t, clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
/** His materials, in the order the first body used them (that order sets their ids in the room, so keep it). A part carries an index into this table;
 *  `look` is the painted light of paint.js, `chair` marks the furniture, `joins` draws no black line towards that other material. Ink: one material per letter of the face. */
const INK = { K: 'k0', k: 'k1', i: 'h2', b: 'h3', 2: 's2', 3: 's3', 4: 's4', 5: 's5', w: 'e6', g: 'c1', m: 'r3', a: 'w5', A: 'w6', t: 't5', o: 'o4', h: 's2', L: 'k7', l: 'k6', n: 'b2', N: 'k3' };
export const MATERIALS = [
  ['chair', 'navy', { shift: 1.2 }], ['metal', 'steel', { shift: -1.2 }], ['headrest', 'navy', { shift: 1.4 }], ['armrest1', 'navy', { shift: .4 }], ['armrest-1', 'navy', { shift: .4 }], ['base', 'navy', { shift: .3 }],
  ['sweater', 'cloth', { look: 'cloth' }], ['rib', 'cloth', { shift: -1.1 }], ['cuffN', 'cloth', { shift: -1.1 }], ['cuffF', 'cloth', { shift: -1.1 }], ['jeans', 'jeans', { shift: .75, look: 'jeans' }],
  ['shoeN', 'navy', { shift: 1, look: 'shoe' }], ['soleN', 'paint', { shift: -.9 }], ['sockN', 'dark', { shift: .6 }], ['shoeF', 'navy', { shift: 1, look: 'shoe' }], ['soleF', 'paint', { shift: -.9 }], ['sockF', 'dark', { shift: .6 }],
  ['skin', 'skin', { shift: .9, look: 'skin' }], ['hair', 'hair', { shift: -.5, look: 'hair', joins: 'skin' }], ['collar', 'cloth', { shift: -1.1 }], ['handN', 'skin', { shift: .3, look: 'hand' }], ['handF', 'skin', { shift: .3, look: 'hand' }], ['neck', 'skin', { look: 'neck', joins: 'skin' }],
  ...Object.entries(INK).map(([c, glow]) => ['ink' + c, 'skin', { glow, noedge: 1 }]),
  // his faded sides, from the hair to the skin; last, so that the numbers of the others stay
  ['fadeA', 'hair', { shift: -.6, look: 'fadeA', joins: 'skin' }], ['fadeM', 'skin', { shift: -1.6, look: 'fadeM', joins: 'skin' }], ['fadeB', 'skin', { shift: -.6, look: 'fadeB', joins: 'skin' }],
];
const NUMBER = new Map(MATERIALS.map((r, i) => [r[0], i])), m = (key) => { if (!NUMBER.has(key)) throw new Error('no material ' + key); return NUMBER.get(key); };
/** The few shapes three.js can make from a few numbers, so they need not travel: wardrobe.js builds each once. */
export const PRIMS = {
  cuff: { type: 'lathe', pts: [[.026, -.034], [.038, -.034], [.0405, -.028], [.0405, 0], [.038, .006], [.026, .006]], seg: 14 },
  sock: { type: 'cylinder', args: [.039, .038, .09, 12, 1, true] }, collar: { type: 'torus', args: [.062, .0135, 6, 16], rotateX: Math.PI / 2 },
  column: { type: 'cylinder', args: [.028, .028, .2, 16] }, hub: { type: 'cylinder', args: [.045, .05, .08, 16] },
};
/** A shape is made once per key and used again: stiff parts always, cloth when only the breath or the head differs. */
const kept = new Map(), geo = (key, make) => { if (!kept.has(key)) kept.set(key, make()); return kept.get(key); };
/** a part: shape arrays {P, N, I} in the chair's own frame, a material number and where it stands (a 4x4, column-major, or null) */
const add = (raw, mat, _, g) => { const e = { raw, mat, matrix: null }; g.parts.push(e); return e; };
const inst = (g, prim, mat, matrix) => { g.insts.push({ prim, mat, matrix }); };
const move = (x, y, z) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];
const HOME = frame([0, 0, 0]);
/** put a part that was made at the origin where frame R at o says */
const basis = (R, o) => [-R.F[0], -R.F[1], -R.F[2], 0, ...R.U, 0, ...R.S, 0, ...o, 1], put = (g, raw, material, R, o) => add(raw, material, null, g).matrix = basis(R, o);
const putInst = (g, prim, material, R, o) => inst(g, prim, material, basis(R, o));
/** box round some points */
const around = (pts, r) => [[0, 1, 2].map((i) => Math.min(...pts.map((p) => p[i])) - r), [0, 1, 2].map((i) => Math.max(...pts.map((p) => p[i])) + r)];
/** where the surface is when you walk from p along dir */
const surf = (f, p, dir) => { const d = norm3(dir); let t = 0; for (let i = 0; i < 40; i++) { const v = f(...add3(p, d, t)); if (v > -.0008) break; t += Math.max(.002, -v * .9); } return add3(p, d, t); };
const folds = (f, list, much = 1) => (x, y, z) => { let d = f(x, y, z); if (d < .04 && d > -.06) for (const k of list) d += k(x, y, z) * much; return d; };

// ---------------------------------------------------------------- chair
const PIV = [.17, .53], REC0 = Math.atan2(.62, .785);
function chairBody(p) {
  const c = Math.cos(p.rec - REC0), s = Math.sin(p.rec - REC0), rot = (q) => { const x = q[0] - PIV[0], y = q[1] - PIV[1]; return [PIV[0] + x * c + y * s, PIV[1] - x * s + y * c, q[2]]; };
  const up = [Math.sin(p.rec), Math.cos(p.rec), 0], back = [up[1], -up[0], 0], side = [0, 0, 1], hr = add3(rot([.585, 1.115, 0]), up, p.headrest);
  const seat = blend(.05, rbox([-.03, .455, 0], [.25, .045, .245], .04), rbox([-.25, .44, 0], [.05, .05, .23], .045));
  const rest = blend(.06, rbox(rot([.375, .79, 0]), [.34, .05, .26], .045, up, back, side), rbox(rot([.27, .66, 0]), [.14, .05, .2], .05, up, back, side));
  const head = rbox(hr, [.085, .045, .15], .04, up, back, side), arm = (q) => rbox([.06, .635, .285 * q], [.15, .02, .04], .018);
  const post = (q) => limb(rot([.50, 1.0, .07 * q]), add3(hr, [0, 0, .07 * q]), .014, .014);
  return { up, back, hr, seat, rest, head, arm, post, top: rot([.60, 1.10, 0]), solid: (x, y, z) => Math.min(seat(x, y, z), rest(x, y, z), head(x, y, z)), arms: (x, y, z) => Math.min(arm(1)(x, y, z), arm(-1)(x, y, z)) };
}
function buildChair(g, p) { // stiff parts, made once; the back and headrest turn on the pivot
  const C = chairBody({ rec: REC0, headrest: 0 }), chair = m('chair', 'navy', { shift: 1.2 }), metal = m('metal', 'steel', { shift: -1.2 });
  const a = p.rec - REC0, turn = (e, up = 0) => { const c = Math.cos(-a), s = Math.sin(-a); e.matrix = [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, PIV[0] + Math.sin(p.rec) * up - PIV[0] * Math.cos(a) - PIV[1] * Math.sin(a), PIV[1] + Math.cos(p.rec) * up + PIV[0] * Math.sin(a) - PIV[1] * Math.cos(a), 0, 1]; };
  add(geo('seat', () => skin(C.seat, [-.36, .36, -.30], [.28, .55, .30], .012, 380)), chair, null, g);
  turn(add(geo('rest', () => skin(C.rest, [.08, .44, -.32], [.72, 1.16, .32], .012, 600)), chair, null, g));
  turn(add(geo('headrest', () => skin(C.head, ...around([C.hr], .19), .010, 280)), m('headrest', 'navy', { shift: 1.4 }), null, g), p.headrest);
  turn(add(geo('posts', () => skin((x, y, z) => Math.min(C.post(1)(x, y, z), C.post(-1)(x, y, z)), ...around([C.hr, C.top], .13), .008, 80)), metal, null, g), p.headrest);
  for (const s of [1, -1]) {
    add(geo('arm' + s, () => skin(C.arm(s), [-.12, .59, .285 * s - .06], [.24, .68, .285 * s + .06], .008, 130)), m('armrest' + s, 'navy', { shift: .4 }), null, g);
    add(geo('bracket' + s, () => skin(blend(.01, limb([.08, .62, .29 * s], [.10, .47, .29 * s], .018, .018), limb([.10, .46, .29 * s], [.05, .43, .1 * s], .018, .018)), [.0, .39, Math.min(.05 * s, .33 * s)], [.15, .65, Math.max(.05 * s, .33 * s)], .008, 110)), metal, null, g);
  }
  inst(g, 'column', metal, move(.03, .33, 0)); inst(g, 'hub', chair, move(.03, .2, 0));
  add(geo('base', () => { const base = []; for (let i = 0; i < 5; i++) { const a = i * 1.2566 + .5, c = Math.cos(a), s = Math.sin(a); base.push(limb([.03, .15, 0], [.03 + c * .3, .085, s * .3], .032, .02)); base.push(egg([.03 + c * .31, .035, s * .31], [.034, .034, .024], [c, 0, s], [0, 1, 0], [-s, 0, c])); }
    return skin(blend(.012, ...base), [-.36, -.005, -.38], [.42, .2, .38], .010, 760); }), m('base', 'navy', { shift: .3 }), null, g);
}

// ---------------------------------------------------------------- jeans
function leg(j, k, s) {
  const H = j['hip' + k], K = j['knee' + k], A = j['ankle' + k], foot = j['foot' + k];
  const th = norm3(sub3(K, H)), sh = norm3(sub3(A, K)), bend = Math.acos(clamp(dot3(th, sh), -1, 1));
  const front = norm3(add3(sub3(th, sh), foot.d, .12)), calf = norm3(add3(front, sh, -dot3(front, sh))).map((v) => -v); // out over the kneecap; and the back of the shin
  const kneecap = egg(add3(add3(K, front, .006), sh, .025), [.052, .095, .058], front, norm3(add3(sh, front, -dot3(sh, front))), norm3(cross3(front, sh)));
  const hem = add3(A, sh, -.012), tube = blend(.03, limb(K, add3(A, sh, .02), .062, .061), egg(add3(add3(K, sh, .15), calf, .018), [.058, .12, .056], calf, sh, norm3(cross3(calf, sh))), egg(add3(add3(A, sh, -.050), foot.d, .006), [.064, .045, .062], foot.d, sh, norm3(cross3(foot.d, sh))));
  const shin = (x, y, z) => smax(tube(x, y, z), (x - hem[0]) * sh[0] + (y - hem[1]) * sh[1] + (z - hem[2]) * sh[2], .012);
  const thigh = blend(.05, limb(H, add3(K, th, -.02), .094, .066), egg(add3(mix3(H, K, .42), front, .012), [.078, .16, .082], norm3(add3(front, th, -dot3(front, th))), th, norm3(cross3(front, th))));
  const f = (x, y, z) => smin(smin(thigh(x, y, z), shin(x, y, z), .045), kneecap(x, y, z), .055);
  return { f, H, K, A, th, sh, bend, front, calf, out: norm3(cross3(front, th)), hem };
}
function jeansFolds(f, L) {
  const q = clamp(L.bend / 1.5), o = L.out, on = (p, d) => surf(f, p, d), r = [], hollow = add3(L.K, L.front, -.02);
  for (const e of [1, -1]) { const side = o.map((v) => v * e); // cloth pinched behind the knee, spraying forward
    r.push(ridge(on(hollow, add3(side, L.front, -.9)), on(add3(L.K, L.th, -.10), add3(side, L.front, .5)), .018, .009 * q));
    r.push(ridge(on(add3(hollow, L.sh, .03), add3(side, L.front, -.8)), on(add3(L.K, L.sh, .09), add3(side, L.front, .5)), .016, .008 * q));
    r.push(ridge(on(add3(hollow, L.sh, .01), add3(side, L.front, -.8)), on(add3(L.K, L.th, -.03), add3(side, L.front, .3)), .012, -.007 * q)); // the crease between them
    r.push(ridge(on(add3(L.H, L.th, .05), add3(side, L.front, .8)), on(add3(L.H, L.th, .17), add3(side, L.front, .1)), .021, .009)); }
  const lo = (u, a, b, w, amp) => ridge(on(add3(L.A, L.sh, -u), add3(o, L.front, a)), on(add3(L.A, L.sh, -u - b), add3(o.map((v) => -v), L.front, a)), w, amp); // stacked over the shoe
  r.push(lo(.050, .9, .018, .010, .013), lo(.088, .7, -.022, .010, .011), lo(.13, .4, .03, .010, .007));
  return r;
}

/** The same places as drawn lines: two short ones at the hip, two from behind the knee, one over the shoe. */
function jeansLines(f, L, other) {
  const q = clamp(L.bend / 1.5), r = [], hollow = add3(L.K, L.front, -.02), on = (p, d) => surf(f, p, d);
  for (const e of [1, -1]) { const side = L.out.map((v) => v * e);
    if (q > .3) { r.push(['N', on(add3(hollow, L.th, -.012), add3(side, L.front, -.7)), on(add3(L.K, L.th, -.045), add3(side, L.front, .05)), on(add3(L.K, L.th, -.085), add3(side, L.front, .45))]);
      r.push(['N', on(add3(hollow, L.sh, .040), add3(side, L.front, -.6)), on(add3(L.K, L.sh, .070), add3(side, L.front, .15))]); }
    if (L.bend > 1.4 || dot3(side, sub3(other.H, L.H)) > 0) r.push(['N', on(add3(L.H, L.th, .045), add3(side, L.front, 1.6)), on(add3(L.H, L.th, .085), add3(side, L.front, .9)), on(add3(L.H, L.th, .10), add3(side, L.front, .4))]);
    r.push(['n', on(add3(L.A, L.sh, -.062), add3(side, L.front, -.3)), on(add3(L.A, L.sh, -.050), add3(side, L.front, .5)), on(add3(L.A, L.sh, -.058), add3(side, L.front, 1.6))]); }
  return r;
}

// ---------------------------------------------------------------- sweater
function sweaterBody(j, p) {
  const P = j.pelvisR, C = j.chestR, W = j.waist, b = p.breath || 0;
  // A man's trunk under wool: ribcage, chest, shoulder blades, hips, and the cloth that falls straight from the ribs to the hem instead of following the waist.
  const mU = norm3(add3(P.U, C.U)), mF = norm3(add3(P.F, C.F)), mS = norm3(cross3(mF, mU)).map((v) => -v);
  const ribs = egg(at(W, C, .002 + b * .004, .215, 0), [.116 + b * .007, .215, .160 + b * .003], C.F, C.U, C.S), top = egg(at(W, C, -.010, .310, 0), [.092, .082, .172], C.F, C.U, C.S);
  const drape = egg(at(W, { F: mF, U: mU, S: P.S }, .004, .03, 0), [.108, .31, .153], mF, mU, P.S), hips = egg(at(j.pelvis, P, -.012, .055, 0), [.114, .085, .162], P.F, P.U, P.S);
  const parts = [ribs, top, drape, hips];
  for (const s of [1, -1]) parts.push(egg(at(W, C, .072 + b * .005, .250, s * .070), [.044, .058, .076], C.F, C.U, C.S), egg(at(W, C, -.072, .265, s * .080), [.038, .088, .062], C.F, C.U, C.S));
  for (const k of ['N', 'F']) { const s = k === 'N' ? 1 : -1; parts.push(limb(at(j.neck, C, -.016, .014, s * .034), add3(mix3(j['shoulder' + k], at(j.neck, C, 0, 0, s * .1), .16), C.U, .004), .044, .046)); }
  const torso = blend(.05, ...parts), arm = (k) => { const a = j['shoulder' + k], e = j['elbow' + k], w = j['wrist' + k], ua = norm3(sub3(e, a)), fa = norm3(sub3(w, e)), bow = norm3(sub3(ua, fa)), bend = Math.acos(clamp(dot3(ua, fa), -1, 1)); const cut = add3(w, fa, -.004);
    const bu = norm3(add3(bow, ua, -dot3(bow, ua))), bf = norm3(add3(bow, fa, -dot3(bow, fa)));
    const out = add3(C.S.map((v) => v * (k === 'N' ? 1 : -1)), C.U, .45), side = norm3(add3(out, ua, -dot3(out, ua))), up = blend(.03, limb(a, e, .054, .046), egg(add3(add3(a, ua, .045), side, .006), [.058, .082, .056], norm3(cross3(side, ua)), ua, side), egg(add3(add3(a, ua, .06), bu, .006), [.058, .085, .056], bu, ua, norm3(cross3(bu, ua))),
      egg(add3(add3(a, ua, .172), bu, -.020), [.049, .080, .062], bu, ua, norm3(cross3(bu, ua))), egg(add3(add3(a, ua, .145), bu, .021), [.052, .094, .064], bu, ua, norm3(cross3(bu, ua)))), // biceps in front, triceps behind
      lo = blend(.03, limb(e, w, .047, .037), egg(add3(e, fa, .075), [.051, .085, .051], bf, fa, norm3(cross3(bf, fa)))), point = egg(add3(e, bow, .014), [.036, .038, .036]);
    const f = (x, y, z) => smin(smin(up(x, y, z), smax(lo(x, y, z), (x - cut[0]) * fa[0] + (y - cut[1]) * fa[1] + (z - cut[2]) * fa[2], .01), .03), point(x, y, z), .03); return { f, a, e, w, ua, fa, bow, bend, cut }; };
  const N = arm('N'), F = arm('F');
  const seam = (A, x, y, z) => lerp(.040, .006, clamp((Math.hypot(x - A.a[0], y - A.a[1], z - A.a[2]) - .05) / .10)); // the arm grows out of the shoulder, then lies against the ribs
  return { torso, N, F, seam };
}
function sweaterFolds(b, j) {
  const C = j.chestR, P = j.pelvisR, W = j.waist, on = (o, d) => surf(b.torso, o, d), r = [], F = (a, q) => add3(C.F.map((v) => v * a), C.S, q), flex = clamp(1 - dot3(C.U, P.U) + .25, 0, 1);
  const mid = (u) => at(W, C, 0, u, 0);
  r.push(ridge(on(mid(.005), F(.35, 1)), on(mid(.030), F(1, -.10)), .020, .010 + .012 * flex)); // bunched at the waist: two long soft rolls that miss each other
  r.push(ridge(on(mid(.085), F(1, .9)), on(mid(.060), F(1, -.8)), .021, .008 + .014 * flex));
  for (const [A, s] of [[b.N, 1], [b.F, -1]]) { const pit = at(A.a, C, .02, -.075, -s * .02), lift = clamp(dot3(A.ua, C.U) * -.5 + .5);
    r.push(ridge(on(pit, F(.9, s)), on(mid(.14), F(1, s * .35)), .012, .012)); // pulled from the armpit
    r.push(ridge(on(at(pit, C, 0, -.05, 0), F(.35, s)), on(mid(.07), F(.8, s * .8)), .012, .009 + .004 * lift));
    const q = clamp(A.bend / 1.4), o = norm3(cross3(A.ua, A.bow)), sf = (c, d) => surf(A.f, c, d), inn = A.bow.map((v) => -v); // creases in the crook of the arm
    for (const e of [1, -1]) { const si = o.map((v) => v * e);
      r.push(ridge(sf(A.e, add3(inn, si, .5)), sf(add3(A.e, A.ua, -.085), add3(si, A.bow, .4)), .011, .013 * q)); r.push(ridge(sf(add3(A.e, A.fa, .025), add3(inn, si, .6)), sf(add3(A.e, A.fa, .085), add3(si, A.bow, .3)), .010, .011 * q));
      r.push(ridge(sf(add3(A.w, A.fa, -.055), add3(si, inn, .5)), sf(add3(A.w, A.fa, -.065), add3(si, inn, -.8)), .013, .006)); } }
  return r;
}

// ---------------------------------------------------------------- head, hands, shoes
export const Q = 1.05;
/** The long hair on top, swept to his left: its shape, and its strands (in and out). a: forward, b: up, s: to his left. */
const wave = Math.sin;
const TOP = (E, Lm, blend) => ({ shape: blend(.022, E(-.016, .054, .003, [.088, .086, .0725]), Lm([.044, .096, -.030], [.048, .108, .010], .014, .021), Lm([.048, .108, .010], [.032, .100, .052], .021, .018), Lm([.006, .116, -.010], [-.004, .110, .044], .020, .021), Lm([-.050, .098, -.010], [-.050, .094, .036], .024, .022), Lm([.060, .090, -.006], [.056, .088, .034], .010, .010)),
    locks: (a, b, s) => .0024 * wave(a * 190 + s * 95) + (Math.abs(s + .040) < .0045 && a > -.035 ? .006 : 0) });
export function headBody(j) {
  const R = j.headR, C = j.head, h = (f, u, s) => at(C, R, f * Q, u * Q, s * Q), E = (f, u, s, r) => egg(h(f, u, s), r.map((v) => v * Q), R.F, R.U, R.S), Lm = (a, b, r0, r1) => limb(h(...a), h(...b), r0 * Q, r1 * Q);
  const two = (make) => blend(.012, make(1), make(-1));
  const skull = blend(.012, E(-.012, .028, 0, [.094, .084, .0705]), E(.015, .057, 0, [.0665, .047, .052])), brow = Lm([.0715, .032, -.028], [.0715, .032, .028], .0120, .0120); // an upright forehead
  const jaw = blend(.022, E(.014, -.040, 0, [.058, .056, .0445]), two((s) => Lm([-.004, -.048, .0465 * s], [.054, -.090, .0160 * s], .0145, .0150)), E(.0635, -.0920, 0, [.0205, .0165, .0195])); // the angle of the jaw, and the chin
  const cheek = two((s) => E(.051, -.007, .0415 * s, [.021, .013, .0145])), flesh = blend(.010, E(.026, -.047, .021, [.0425, .042, .0225]), E(.026, -.047, -.021, [.0425, .042, .0225])), // the cheekbone, and the flesh from there to the corner of the mouth
    socket = blend(.012, E(.096, .008, .034, [.017, .0095, .018]), E(.096, .008, -.034, [.017, .0095, .018]), E(.1050, .0195, 0, [.0225, .0070, .018])); // the eyes, and the dip between brow and nose
  const nose = blend(.009, Lm([.0745, .0190, 0], [.0900, -.008, 0], .0065, .0074), Lm([.0900, -.008, 0], [.0965, -.0240, 0], .0074, .0090), Lm([.087, -.0285, -.0100], [.087, -.0285, .0100], .0070, .0070));
  const lips = blend(.004, Lm([.0805, -.0495, -.011], [.0805, -.0495, .011], .0058, .0058), Lm([.0780, -.0615, -.009], [.0780, -.0615, .009], .0066, .0066));
  // ears: a plate that leans back a little, a rim around it and a lobe
  const lean = [R.F.map((v, i) => v * .97 + R.U[i] * .24), R.U.map((v, i) => v * .97 - R.F[i] * .24)], plate = (s, r) => egg(h(-.0110, .0015, .0715 * s), r.map((v) => v * Q), lean[0], lean[1], R.S);
  const RIM = [[.002, .011, .0705], [-.0025, .0235, .0730], [-.0125, .0295, .0755], [-.0238, .0230, .0775], [-.0256, .007, .0775], [-.0178, -.0115, .0750], [-.0080, -.0235, .0710]];
  const ears = (s) => blend(.005, plate(s, [.0145, .0262, .0060]), ...RIM.slice(1).map((q, i) => Lm([RIM[i][0], RIM[i][1], RIM[i][2] * s], [q[0], q[1], q[2] * s], i > 4 ? .0046 : .0042, i > 3 ? .0052 : .0042))), eN = ears(1), eF = ears(-1), pN = plate(1, [.0178, .0295, .0095]), pF = plate(-1, [.0178, .0295, .0095]);
  const nb = j.neck, nt = h(-.026, -.052, 0), nd = norm3(sub3(nt, nb)), neck = blend(.02, limb(add3(nb, nd, -.05), nt, .056, .052), limb(add3(nb, nd, -.05), h(-.055, -.03, 0), .046, .045));
  const face = (x, y, z) => smin(smin(smax(smin(smin(smin(smin(skull(x, y, z), jaw(x, y, z), .045), flesh(x, y, z), .016), brow(x, y, z), .020), cheek(x, y, z), .045), -socket(x, y, z), .014), nose(x, y, z), .011), lips(x, y, z), .010);
  const bone = (x, y, z) => smin(face(x, y, z), Math.min(eN(x, y, z), eF(x, y, z)), .006), f = (x, y, z) => smin(bone(x, y, z), neck(x, y, z), .022);
  // hair: long on top, the sides fade into the skin in two thinner layers, each a step nearer to its colour
  const cap = blend(.03, E(-.014, .036, 0, [.097, .091, .0750]), E(-.050, -.014, 0, [.055, .070, .0595]));
  const local = (x, y, z) => { const d = [x - C[0], y - C[1], z - C[2]]; return [dot3(d, R.F) / Q, dot3(d, R.U) / Q, dot3(d, R.S) / Q]; };
  const rise = (a) => .062 + (a > 0 ? a * .12 : a * .34); // how high the fade ends: over the ear, lower behind
  const edge = (a, b, s) => { const t = Math.abs(s), side = a - (.054 + .010 * Math.cos(s * 38) - (b < .05 ? (.05 - b) * 1.35 : 0)), straight = (.0815 - Math.max(0, t - .040) * 1.5 + .0015 * wave(s * 260)) - b, w = clamp((t - .044) / .016), front = lerp(straight, side, w), burn = Math.max(-(b + .012), a - .012); // hairline over the forehead; sideburn before the ear
    const line = t > .058 ? Math.min(Math.max(front, .036 - b), Math.max(burn, front * .5)) : Math.max(front, .0 - b + (a < -.02 ? -.1 : 0));
    return Math.min(line, Math.max(a + .03, -b - .054 + (a + .03) * .45)) * Q; };
  const cut = TOP(E, Lm, blend);
  const hair = (x, y, z) => { const c = cap(x, y, z); if (c > .09) return c; const [a, b, s] = local(x, y, z), long = cut.shape(x, y, z) + cut.locks(a, b, s), up = (rise(a) - b) * Q;
    return Math.max(smin(Math.max(c + cut.locks(a, b, s) * .5, edge(a, b, s)), long, .010), up + .0012 * wave(a * 330)); };
  const layer = (thin, from, to) => (x, y, z) => { const c = cap(x, y, z); if (c > .06) return c; const [a, b, s] = local(x, y, z); return Math.max(c + thin, edge(a, b, s), (rise(a) - to - b) * Q, (b - rise(a) - from) * Q); };
  const fadeA = layer(.0008, .012, .012), fadeM = layer(.0014, -.008, .025), fadeB = layer(.0020, -.021, .046), nape = layer(.0026, -.043, .20);
  // What the light sees: the big planes of the face, not every dent, so light and shadow lie on it in clear shapes.
  const mask = blend(.045, E(-.004, .012, 0, [.092, .112, .068]), E(.002, -.066, 0, [.084, .092, .0475]), E(.056, -.094, 0, [.024, .022, .022])), calm = (x, y, z) => smin(smin(mask(x, y, z), nose(x, y, z), .014), Math.min(pN(x, y, z), pF(x, y, z)), .004);
  return { f, bone, calm, neck, hair, fadeA, fadeM, fadeB, nape, h, local, R, neckDir: nd, top: nt };
}
/** The painted light on a hand (paint.js): from where, as the camera sees it, and its planes. */
export const HAND = { sun: [-.30, .75, .58], planes: [['s5', .52], ['s4', -.25], ['s3']] };
/** What a line on that skin is drawn in: the next darker plane, nothing on the darkest. `round`: the shape the light sees. */
const crease = (g, round) => (q) => {
  const e = .004, n = norm3([0, 1, 2].map((i) => { const d = [0, 0, 0]; d[i] = e; return round(...add3(q, d)) - round(...add3(q, d, -1)); })), w = sub3(g.world(add3(q, n)), g.world(q));
  const lit = dot3([dot3(w, right), w[1], -dot3(w, fwd)], norm3(HAND.sun)), k = HAND.planes.findIndex(([, least]) => least === undefined || lit > least);
  return HAND.planes[k + 1]?.[0][1] ?? null;
};
function handBody(w, H, soft = 0) { // soft: the same hand as a mitten, for the light
  const k = .94, q = (a, b, c) => [0, 1, 2].map((i) => w[i] + (H.d[i] * a + H.s[i] * b * -H.side + H.n[i] * c) * k), sg = [H.s, H.n]; // b>0: little finger side
  const tips = [], palm = blend(.02, rbox(q(.044, .002, 0), [.046 * k, .038 * k, .016 * k], .015, H.d, ...sg), limb(q(-.004, 0, 0), q(.02, 0, 0), .027, .029)), F = [];
  for (let i = 0; i < 4; i++) { const b = (i - 1.5) * .0205, L = [.074, .082, .076, .060][i], c = H.curl * [.85, 1, 1.08, 1.2][i], r = [.0112, .0115, .0112, .0100][i] * k;
    const a1 = c * .55, a2 = c * 1.45, k0 = [.084 - Math.abs(i - 1.2) * .004, b, .002], k1 = [k0[0] + Math.cos(a1) * L * .52, b * 1.06, k0[2] - Math.sin(a1) * L * .52], k2 = [k1[0] + Math.cos(a2) * L * .5, b * 1.04, k1[2] - Math.sin(a2) * L * .5]; tips.push([k0, k1, k2]); F.push(blend(.004, limb(q(...k0), q(...k1), r, r), limb(q(...k1), q(...k2), r, r * .88))); }
  const o = H.thumb, t1 = q(.012, -.030, -.006), t2 = q(.046, -.046 - .016 * o, -.012), t3 = q(.078, -.040 - .030 * o, -.020), th = blend(.008, limb(t1, t2, .0165 * k, .0135 * k), limb(t2, t3, .0130 * k, .0105 * k));
  const f = (x, y, z) => { let d = smin(palm(x, y, z), th(x, y, z), soft || .010); for (const e of F) d = smin(d, e(x, y, z), soft || .0022); return d; };
  f.lines = [0, 1, 2].map((i) => ['', ...[[0, .55], [1, 0], [1, H.curl > .6 ? .3 : 1]].map(([s, t]) => { const p = mix3(tips[i][s], tips[i][s + 1] || tips[i][s], t), r = mix3(tips[i + 1][s], tips[i + 1][s + 1] || tips[i + 1][s], t); return q(...mix3(p, r, .5)); })]);
  f.lines.push(['', q(.030, -.040, -.004), q(.072, -.036 - .013 * o, -.006)]); // the thumb lies against the hand
  return f;
}
function shoeBody(j, k) {
  const { d, n, s } = j['foot' + k], A = j['ankle' + k], q = (a, u, b = 0) => [0, 1, 2].map((i) => A[i] + d[i] * a + n[i] * u + s[i] * b), out = k === 'N' ? 1 : -1;
  const upper = blend(.035, egg(q(-.025, -.032), [.052, .050, .040], d, n, s), limb(q(-.015, -.01), q(.02, .02), .040, .038), limb(q(.02, -.022), q(.115, -.048, .004 * out), .040, .030), egg(q(.128, -.056, .004 * out), [.062, .030, .046], d, n, s));
  const foot = blend(.03, egg(q(-.028, -.075), [.056, .05, .040], d, n, s), egg(q(.05, -.075, .002 * out), [.10, .05, .038], d, n, s), egg(q(.125, -.075, .005 * out), [.075, .05, .049], d, n, s)), hgt = (x, y, z) => (x - A[0]) * n[0] + (y - A[1]) * n[1] + (z - A[2]) * n[2];
  const len = (x, y, z) => (x - A[0]) * d[0] + (y - A[1]) * d[1] + (z - A[2]) * d[2];
  const sole = (x, y, z) => { const h = hgt(x, y, z), l = len(x, y, z), arch = .006 * Math.exp(-((l - .035) ** 2) / .0006); return Math.max(foot(x, y, z) - .004, h + .066 - .004 * clamp((l - .13) / .06), -.0855 + arch - h); };
  return { upper: (x, y, z) => Math.max(upper(x, y, z), -.070 - hgt(x, y, z)), sole, q };
}

// ---------------------------------------------------------------- him
export function buildBody(g, p) {
  const j = solve(p), C = chairBody(p); g.joints = j; buildChair(g, p);
  const { breath, face, home, headR, neckR, place, ...rest } = p, still = JSON.stringify(rest), now = still + (breath || 0); // what the cloth depends on
  const press = (f, gap, k = .03) => (x, y, z) => { const d = f(x, y, z); return d > .05 ? d : smax(d, gap - C.solid(x, y, z), k); }; // cloth flattens on the chair
  // sweater: the trunk is cut at the hem, the arms may hang past it
  const sw = sweaterBody(j, p), P = j.pelvisR, hemO = at(j.pelvis, P, 0, .028, 0), up = P.U, hemH = (x, y, z) => (x - hemO[0]) * up[0] + (y - hemO[1]) * up[1] + (z - hemO[2]) * up[2];
  add(geo('sweater' + now, () => { const both = (x, y, z) => { let d = Math.max(sw.torso(x, y, z), -hemH(x, y, z)); for (const A of [sw.N, sw.F]) d = smin(d, A.f(x, y, z), sw.seam(A, x, y, z)); return d; };
    return skin(press(folds(both, sweaterFolds(sw, j)), .002), ...around([j.pelvis, j.neck, ...['N', 'F'].flatMap((k) => [j['shoulder' + k], j['elbow' + k], j['wrist' + k]])], .20), S, 3600, press(folds(both, sweaterFolds(sw, j), .22), .002)); }), m('sweater', 'cloth', { look: 'cloth' }), null, g);
  add(geo('rib' + still, () => skin(press((x, y, z) => { const h = hemH(x, y, z); return Math.max(sw.torso(x, y, z) - .005, h - .034, -.006 - h); }, .000), ...around([j.pelvis, j.waist], .20), .0085, 460)), m('rib', 'cloth', { shift: -1.1 }), null, g);
    for (const k of ['N', 'F']) { const A = sw[k], x = norm3(cross3(A.fa, A.bow)); putInst(g, 'cuff', m('cuff' + k, 'cloth', { shift: -1.1 }), { F: x.map((v) => -v), U: A.fa, S: cross3(x, A.fa) }, A.cut); }
  // jeans
  const lN = leg(j, 'N', 1), lF = leg(j, 'F', -1), seatOf = blend(.05, egg(at(j.pelvis, P, -.01, .02, 0), [.112, .105, .160], P.F, P.U, P.S), egg(at(j.pelvis, P, -.045, -.02, .075), [.085, .085, .085]), egg(at(j.pelvis, P, -.045, -.02, -.075), [.085, .085, .085]));
  const bare = (x, y, z) => { const s = seatOf(x, y, z); return smin(smin(lN.f(x, y, z), s, .05), smin(lF.f(x, y, z), s, .05), .010); };
  add(geo('jeans' + still, () => { const jn = press(folds(bare, [...jeansFolds(lN.f, lN), ...jeansFolds(lF.f, lF)]), .001, .035);
    return skin((x, y, z) => { const d = jn(x, y, z); return d > .05 ? d : Math.max(d, -.006 - sw.torso(x, y, z) - (hemH(x, y, z) < .02 ? 1 : 0)); }, ...around([j.pelvis, lN.K, lN.A, lF.K, lF.A], .16), S, 2750, bare); }), m('jeans', 'jeans', { shift: .75, look: 'jeans' }), null, g);
  for (const [L, o] of [[lN, lF], [lF, lN]]) drawLines(g, bare, jeansLines(bare, L, o), .03);
  // shoes and socks
  for (const k of ['N', 'F']) { const s = shoeBody(j, k), L = k === 'N' ? lN : lF, ft = j['foot' + k], A = j['ankle' + k], R = { F: ft.d, U: ft.n, S: ft.s }, own = () => { const s = shoeBody({ ['ankle' + k]: [0, 0, 0], ['foot' + k]: { d: HOME.F, n: HOME.U, s: HOME.S } }, k); return [s, around([s.q(-.06, -.04), s.q(.08, -.04), s.q(.16, -.05)], .085)]; };
    put(g, geo('shoe' + k, () => { const [s, b] = own(); return skin(s.upper, ...b, .0075, 360); }), m('shoe' + k, 'navy', { shift: 1.0, look: 'shoe' }), R, A); put(g, geo('sole' + k, () => { const [s, b] = own(); return skin(s.sole, ...b, .0065, 230); }), m('sole' + k, 'paint', { shift: -.9 }), R, A);
    const top = add3(L.A, L.sh, -.06), low = s.q(0, -.01), y = norm3(sub3(top, low)), x = norm3(cross3(y, [.1, 0, 1])); putInst(g, 'sock', m('sock' + k, 'dark', { shift: .6 }), { F: x.map((v) => -v), U: y, S: cross3(x, y) }, mix3(top, low, .5));
    drawLines(g, (x, y, z) => Math.min(s.upper(x, y, z), bare(x, y, z) - .012), [.034, .054, .074].map((a) => ['l', ...[-.013, .015].map((b) => surf(s.upper, s.q(a, -.045, b), ft.n))]), .03); }
  // head: stiff; the neck is made for each body
  const hd = headBody(j), own = () => headBody({ headR: HOME, head: [0, 0, 0], neck: [.02, -.2, 0] }), box = [[-.19, -.17, -.17], [.19, .21, .17]];
  put(g, geo('head', () => skin(own().bone, ...box, .0048, 3000, own().calm)), m('skin', 'skin', { shift: .9, look: 'skin' }), j.headR, j.head);
  add(geo('neck' + now + JSON.stringify([neckR, headR]), () => skin((x, y, z) => Math.max(hd.neck(x, y, z), -.004 - sw.torso(x, y, z)), ...around([j.neck, hd.top], .08), .009, 180)), m('neck'), null, g);
  put(g, geo('hair', () => skin(own().hair, ...box, .0048, 2600)), m('hair'), j.headR, j.head);
  for (const k of ['fadeA', 'fadeM', 'fadeB', 'nape']) put(g, geo(k, () => skin(own()[k], ...box, .0048, 1100, own().calm)), m(k === 'nape' ? 'skin' : k), j.headR, j.head);
  const cn = norm3(add3(hd.neckDir, j.chestR.U, .8)), cx = norm3(cross3(cn, j.chestR.F)); // ribbed neckband
  putInst(g, 'collar', m('collar', 'cloth', { shift: -1.1 }), { F: cx.map((v) => -v), U: cn, S: cross3(cx, cn) }, add3(j.neck, hd.neckDir, .018));
  // hands: nothing of them reaches back past the cuff
  for (const k of ['N', 'F']) { const w = j['wrist' + k], H = j['hand' + k], { cut: c, fa: u } = sw[k];
    add(geo('hand' + k + still, () => { const f = handBody(w, H); return skin((x, y, z) => Math.max(f(x, y, z), -.004 - (x - c[0]) * u[0] - (y - c[1]) * u[1] - (z - c[2]) * u[2]), ...around([add3(w, H.d, -.01), add3(w, H.d, .12)], .11), .0050, 1180, handBody(w, H, .03)); }), m('hand' + k), null, g); const f = handBody(w, H), tone = crease(g, handBody(w, H, .03)); drawLines(g, f, f.lines.map(([, ...at]) => [tone, ...at])); }
  g.touch = () => { // how far he is from what he should touch, in millimetres
    const near = (key, f) => { let d = 9; for (const o of g.parts) if (o.mat === m(key)) { const P = o.raw.P, e = o.matrix || move(0, 0, 0); for (let i = 0; i < P.length; i += 3) { const x = P[i], y = P[i + 1], z = P[i + 2]; d = Math.min(d, f(e[0] * x + e[4] * y + e[8] * z + e[12], e[1] * x + e[5] * y + e[9] * z + e[13], e[2] * x + e[6] * y + e[10] * z + e[14])); } } return Math.round(d * 1000); };
    const head = (x, y, z) => Math.min(hd.f(x, y, z), hd.hair(x, y, z)), out = { backrest: near('sweater', C.rest), seat: near('jeans', C.seat), headrest: near('hair', C.head) };
    for (const k of ['N', 'F']) { out['sole' + k] = near('sole' + k, (x, y) => y); out['elbow' + k + '-arm'] = near('sweater', C.arm(k === 'N' ? 1 : -1)); out['elbow' + k + '-thigh'] = Math.round(bare(...j['elbow' + k]) * 1000 - 45); out['hand' + k] = { arm: near('hand' + k, C.arm(k === 'N' ? 1 : -1)), thigh: near('hand' + k, bare), head: near('hand' + k, head), desk: near('hand' + k, (x, y) => Math.abs(y - .77)), keys: near('hand' + k, (x, y) => Math.abs(y - .835)) }; }
    return JSON.stringify(out); };
  drawFace(g, hd, p, headBody);
}

/** 'asleep', or 'asleep:watching:0.5', or 'asleep*0.7' for a breath */
export function poseOf(spec) {
  const [n, b] = spec.split('*'), [a, c, t] = n.split(':'), A = POSES[a], p = c ? mixPose(A, POSES[c], +t) : { ...A }; p.face = c && +t >= .5 ? POSES[c].face : A.face; p.home = c && +t >= .5 ? POSES[c] : A; p.breath = +(b || 0); return p;
}
/** What a body is while it is being made: parts and primitives (in the chair's frame), points (his face and laces), and where he stands. */
/** A drawn pixel that is for one picture only carries this on top of its material's number (wardrobe.js). */
export const ONLY = { far: 64, near: 128 };
export const newBody = (place) => { const g = { parts: [], insts: [], pts: [], place, ...placement(place) }; g.world = g.toWorld; g.local = g.toLocal; g.points = (letter, q, which) => g.pts.push({ mat: m('ink' + letter) + (which ? ONLY[which] : 0), q }); return g; };
/** One finished body with its chair, in place, not yet in the room. */
export function makeBody(spec) {
  const p = poseOf(spec), g = newBody(p.place), t = performance.now(); buildBody(g, p); g.ms = performance.now() - t; g.spec = spec; return g;
}
/** Drop the shapes that were kept for sharing. */
export const forget = () => kept.clear();
