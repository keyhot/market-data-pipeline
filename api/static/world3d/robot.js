// /world in three.js: the robot, an old service machine put together from the same boxes as
// the room. It faces +z. Every joint is a group; whoever turns one brings it back.
import { THREE, V, add, box, cyl, lines, prism, room, tube } from "./kit.js";
import { mat } from "./material.js";
import { hangFaces } from "./robot_faces.js";

/** -> {group, joints, faces, face}: `joints` by name, those there are two of as [its right, its
 *  left]; `faces` what its screen can show (robot_faces.js), `face(out)` where the light of
 *  that screen comes from. */
export function buildRobot(pos, yaw) {
  const g = new THREE.Group();
  g.name = "robot";
  g.position.copy(pos);
  g.rotation.y = yaw;
  room.add(g);
  const j = { hip: [], knee: [], ank: [], arm: [], elbow: [], wrist: [], fingers: [] };
  const paint = () => mat('paint', { wear: .8 }), dull = () => mat('paint', { wear: .9, shift: -.7 }),
    steel = () => mat('steel', { wear: .5, shift: -.3 }), dark = () => mat('navy', { shift: -.6 }),
    rub = () => mat('dark');
  const J = (p, x, y, z, rx = 0, ry = 0, rz = 0) => {
    const o = new THREE.Group();
    o.position.set(x, y, z);
    o.rotation.set(rx, ry, rz);
    p.add(o);
    return o;
  };
  const disc = (p, r, w, x, y, z, m = steel()) => {
    const c = cyl(r, r, w, m, V(x, y, z), p, { seg: 14 });
    c.rotation.z = Math.PI / 2;
    const k = cyl(r * .42, r * .42, w + .02, dark(), V(x, y, z), p, { seg: 10 });
    k.rotation.z = Math.PI / 2;
    return c;
  };
  const bolt = (p, x, y, z, m) => box(.014, .014, .008, m || dark(), V(x, y, z), p);
  // legs
  for (const s of [-1, 1]) {
    const hip = J(g, s * .135, .98, 0, s < 0 ? -.05 : .04, s * .06, 0);
    disc(hip, .078, .13, 0, 0, 0);
    box(.12, .30, .13, dull(), V(0, -.20, 0), hip);
    box(.07, .2, .02, dark(), V(0, -.2, .07), hip);
    const knee = J(hip, 0, -.40, 0, s < 0 ? .09 : -.02); disc(knee, .07, .16, 0, 0, 0);
    prism([[-.075, -.02], [.075, -.02], [.085, -.36], [-.085, -.36]], .15, paint(), V(0, -.045, -.08),
      knee);
    box(.10, .13, .02, dark(), V(0, -.24, .078), knee);
    for (let i = 0; i < 3; i++) box(.08, .012, .01, steel(), V(0, -.2 - i * .035, .092), knee);
    const ps = cyl(.013, .013, .34, steel(), V(s * .1, -.17, -.03), knee, { seg: 6 });
    ps.rotation.x = .05;
    cyl(.022, .022, .16, dark(), V(s * .1, -.25, -.035), knee, { seg: 8 });
    const ank = J(knee, 0, -.44, 0, s < 0 ? -.04 : -.02); disc(ank, .05, .15, 0, -.005, 0);
    j.hip.push(hip); j.knee.push(knee); j.ank.push(ank);
    prism([[-.12, .0], [.22, .0], [.22, .045], [.06, .10], [-.10, .10]], .19, paint(),
      V(.095, -.115, .03), ank).rotation.y = -Math.PI / 2;
    box(.21, .03, .37, rub(), V(0, -.125, .08), ank);
  }
  const wa = J(g, 0, .98, 0);
  box(.36, .15, .22, dull(), V(0, .03, 0), wa);
  box(.14, .09, .03, dark(), V(0, .03, .12), wa);
  bolt(wa, .15, .06, .115);
  bolt(wa, -.15, .06, .115);
  for (let i = 0; i < 4; i++) cyl(.115 - (i % 2) * .022, .115 - (i % 2) * .022, .032, rub(),
    V(0, .12 + i * .03, 0), wa, { seg: 14 });
  tube([V(.13, .06, .1), V(.2, .14, .14), V(.17, .25, .13)], .014, mat('ochre'), wa);
  tube([V(-.13, .08, .1), V(-.19, .15, .12), V(-.16, .25, .12)], .012, rub(), wa);
  // chest: a rack case
  const ch = J(g, 0, 1.22, 0, .05); const cw = .54, hh = .47;
  box(cw, hh, .33, paint(), V(0, hh / 2, 0), ch);
  box(cw + .03, .035, .36, dull(), V(0, hh - .01, 0), ch);
  box(cw + .02, .03, .35, dull(), V(0, .015, 0), ch);
  const fz = .17; box(.27, .19, .012, dark(), V(-.09, .32, fz), ch); // drive bays
  for (let i = 0; i < 4; i++) {
    box(.235, .03, .016, steel(), V(-.09, .385 - i * .043, fz + .006), ch);
    box(.014, .014, .02, mat('navy', { glow: ['t6', 't6', 'w7', 't5'][i] }),
      V(.005, .385 - i * .043, fz + .01), ch);
  }
  cyl(.052, .052, .02, steel(), V(.155, .34, fz), ch).rotation.x = Math.PI / 2;
  cyl(.04, .04, .026, mat('navy', { glow: 'k3' }), V(.155, .34, fz), ch).rotation.x = Math.PI / 2;
  lines([V(.155, .335, fz + .02), V(.178, .362, fz + .02)], mat('navy', { glow: 'w7', noedge: 1 }), ch);
  for (let i = 0; i < 5; i++) box(.30, .012, .012, dark(), V(-.07, .175 - i * .026, fz), ch);
  box(.10, .10, .014, mat('ochre', { wear: .9 }), V(.17, .13, fz), ch);
  bolt(ch, .135, .165, fz + .01);
  bolt(ch, .205, .165, fz + .01);
  bolt(ch, .135, .095, fz + .01);
  bolt(ch, .205, .095, fz + .01);
  box(.02, .3, .2, dark(), V(-cw / 2, .24, 0), ch);
  for (let i = 0; i < 5; i++) box(.02, .014, .16, steel(), V(-cw / 2 - .008, .14 + i * .05, 0), ch);
  // arms
  const arm = (s, sh, el, wr, m2) => {
    const a = J(ch, s * (cw / 2 + .06), hh - .08, 0, sh, 0, s * .07);
    disc(a, .085, .11, 0, 0, 0, dull());
    box(.085, .28, .09, steel(), V(s * .01, -.2, 0), a);
    box(.05, .18, .02, dark(), V(s * .01, -.2, .05), a);
    const e = J(a, s * .01, -.375, 0, el); disc(e, .062, .13, 0, 0, 0);
    prism([[-.058, -.03], [.058, -.03], [.075, -.12], [.07, -.30], [-.07, -.30], [-.075, -.12]], .13,
      m2, V(0, 0, -.065), e);
    box(.08, .06, .012, dark(), V(0, -.2, .07), e);
    box(.016, .016, .02, mat('navy', { glow: 'r5' }), V(.02, -.2, .072), e);
    // From the elbow's motor to the wrist: both ends on the forearm, so it hangs from nothing however the arm folds.
    tube([V(s * .055, -.01, -.03), V(s * .115, -.10, -.045), V(s * .105, -.22, -.04), V(s * .05, -.285, -.02)], .011, rub(), e);
    const w = J(e, 0, -.32, 0, wr);
    cyl(.04, .045, .05, steel(), V(0, 0, 0), w, { seg: 10 });
    box(.12, .04, .09, dull(), V(0, -.04, 0), w);
    const hand = [];
    j.arm.push(a); j.elbow.push(e); j.wrist.push(w); j.fingers.push(hand);
    for (const [x, z, t] of [[-.045, .03, .16], [.0, .035, .1], [.045, .03, -.16], [0, -.035, 0]]) {
      const f = J(w, x, -.06, z, z > 0 ? -.12 : .25, 0, t * -1);
      box(.026, .085, .026, steel(), V(0, -.04, 0), f);
      const t2 = J(f, 0, -.085, 0, z > 0 ? .5 : -.5, 0, t * 1.4);
      box(.022, .065, .022, rub(), V(0, -.03, 0), t2);
      hand.push([f, t2]);
    }
  };
  arm(-1, .06, -.16, 0, paint()); arm(1, -.10, -.42, .05, mat('ochre', { wear: .55 }));
  // neck and head
  cyl(.06, .075, .06, rub(), V(0, hh + .035, -.02), ch);
  box(.09, .09, .08, steel(), V(0, hh + .09, -.02), ch);
  const hd = J(ch, 0, hh + .13, .0, -.10, -.30, .035), W = .47, Hh = .37;
  const cream = paint(); box(W, Hh, .20, cream, V(0, Hh / 2, .05), hd);
  const t = new THREE.CylinderGeometry(.17, .30, .19, 4, 1);
  t.rotateY(Math.PI / 4);
  t.rotateX(-Math.PI / 2);
  const tb = add(t, dull(), V(0, Hh / 2, -.145), hd);
  tb.scale.y = .8;
  const z = .155, bw = .035; box(W - .10, bw * .8, .02, dark(), V(-.025, Hh - .035, z), hd);
  box(W - .125, Hh - .10, .014, mat('navy', { glow: 'k1' }), V(-.03, Hh / 2 + .008, z), hd,
    { cast: false });
  const fx = -.03, fy = Hh / 2 + .008, faces = hangFaces(hd, V(fx, fy, z + .003), W - .155, Hh - .13);
  for (let i = 0; i < 3; i++) box(.026, .026, .02, i ? dark() : mat('navy', { glow: 'w7' }),
    V(W / 2 - .032, Hh - .07 - i * .055, z), hd);
  for (let i = 0; i < 4; i++) box(.034, .008, .016, dark(), V(W / 2 - .032, .055 + i * .022, z), hd);
  box(.12, .02, .04, dark(), V(0, Hh + .01, .05), hd); // carrying handle
  for (let i = 0; i < 5; i++) box(.012, .014, .12, dark(), V(-W / 2, Hh * .3 + i * .035, .05), hd);
  tube([V(.12, .1, -.2), V(.24, -.05, -.24), V(.2, -.25, -.2)], .016, rub(), hd);
  tube([V(-.10, .1, -.22), V(-.27, -.06, -.2), V(-.2, -.28, -.16)], .013, mat('ochre', { shift: -1 }),
    hd);
  // The head turns about its neck first and nods then, whichever way it looks.
  for (const o of [hd, ch, wa]) o.rotation.reorder("YXZ");
  Object.assign(j, { waist: wa, chest: ch, head: hd });
  return { group: g, joints: j, faces, face: (out = V(0, 0, 0)) => hd.localToWorld(out.set(fx, fy + .022, .5)) };
}
