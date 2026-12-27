// /world in three.js: the ferns, the ficus and the bonsai.
import { THREE, V, add, cyl, rng, tube } from "./kit.js";
import { mat } from "./material.js";
import { blend, egg, limb, skin } from "./softbody.js";

function blades(list, m, parent) { // list of [base, tip, width, normal]
  const P = [], N = []; for (const [a, b, w, n] of list) {
    const d = b.clone().sub(a), s = d.clone().cross(n).normalize().multiplyScalar(w / 2),
      k = a.clone().addScaledVector(d, .3), k2 = a.clone().addScaledVector(d, .7),
      f = w > .06 ? .78 : .5;
    const l = k.clone().add(s), r = k.clone().sub(s), l2 = k2.clone().addScaledVector(s, f),
      r2 = k2.clone().addScaledVector(s, -f);
    for (const p of [l, r, l2, r2]) p.addScaledVector(n, -.15 * w);
    for (const [t, m2] of [[[a, l, l2], 1], [[a, l2, b], 1], [[a, r2, r], -1], [[a, b, r2], -1]]) {
      const nn = n.clone().addScaledVector(s, m2 * 5).normalize();
      for (const p of t) { P.push(p.x, p.y, p.z); N.push(nn.x, nn.y, nn.z); }
    } }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3));
  return add(g, m, null, parent);
}
export function pot(p, r, h, parent) { const g = new THREE.Group(); g.position.copy(p); parent.add(g);
  cyl(r * .92, r * .7, h * .75, mat('pot'), V(0, h * .37, 0), g, { seg: 20 });
  cyl(r, r * .96, h * .26, mat('pot', { shift: .5 }), V(0, h * .86, 0), g, { seg: 20 });
  cyl(r * .86, r * .86, .02, mat('dark'), V(0, h * 1.0, 0), g, { seg: 20 });
  return g;
  }
// leaves turn their faces to us, as a painter would draw them
const EYE = V(-.46, .30, .84).normalize();
export function fern(p, r, h, fronds, len, seed, parent) { // fronds: [lean -1..1, height 0..1, depth]
  const g = pot(p, r, h, parent), R = rng(seed), stem = mat('leaf', { shift: -1.5 }),
    across = V(.873, 0, .488);
  for (const [lean, tall, dep] of fronds) { const l = len * (.92 + R() * .16), pts = [], list = [];
    for (let k = 0; k <= 10; k++) {
      const t = k / 10;
      pts.push(V(0, h - .02, 0).addScaledVector(across,
        r * .3 * lean + l * lean * (t * .35 + t * t * .65)).addScaledVector(EYE,
        dep * l * t * .5).add(V(0, l * (tall * 1.5 * t - (.35 + .5 * Math.abs(lean)) * t * t), 0)));
    }
    tube(pts, .007, stem, g, { sides: 4 }); const c = new THREE.CatmullRomCurve3(pts), m = 9;
    for (let k = 2; k <= m; k++) {
      const t = k / m, q = c.getPoint(t * .97), tan = c.getTangent(t * .97),
        side = tan.clone().cross(EYE).normalize(), w = l * .36 * Math.sin(Math.PI * (t * .78 + .17));
      for (const s of [1, -1]) {
        const d = side.clone().multiplyScalar(s).addScaledVector(tan, .8).normalize();
        list.push([q, q.clone().addScaledVector(d, w), .040 + w * .06,
          EYE.clone().add(V(0, .55, 0)).addScaledVector(side, s * .35).normalize()]);
      }
    }
    list.push([c.getPoint(.95), c.getPoint(1).addScaledVector(c.getTangent(1), l * .10), .035, EYE]);
    blades(list, mat('leaf', { shift: dep * 1.2 }), g);
    }
  return g;
}
// small ficus: thick trunk, a few branches, a hand of leaves on each
export function shrub(p, r, h, seed, parent) { // small ficus: thick trunk, a few branches, a hand of leaves on each
  const g = pot(p, r, h, parent), R = rng(seed), bark = mat('ochre', { shift: .2 }),
    across = V(.873, 0, .488);
  tube([V(-.01, h - .02, 0), V(.03, h + .07, .01), V(-.015, h + .15, 0), V(.01, h + .24, 0)], .027,
    bark, g);
  for (const [lean, y0, up, l, dep] of [[-1, .12, .30, .27, .2], [1, .15, .36, .26, .1], [-.55, .20, .85, .25, 0], [.55, .21, .95, .27, 0], [.05, .22, 1.2, .24, -.2], [-.9, .08, -.08, .20, .5], [.95, .09, 0, .21, .5]]) {
    const o = across.clone().multiplyScalar(lean).addScaledVector(EYE, dep), b = V(.0, h + y0, 0),
      e = b.clone().addScaledVector(o, l).add(V(0, l * up, 0));
    tube([b, b.clone().lerp(e, .5).add(V(0, .02, 0)), e], .009, bark, g, { sides: 4 });
    const dir = e.clone().sub(b).normalize(), side = dir.clone().cross(EYE).normalize(), list = [];
    const leaf = (at, an, L, w) => {
      const d = dir.clone().multiplyScalar(Math.cos(an)).addScaledVector(side, Math.sin(an));
      list.push([at, at.clone().addScaledVector(d, L).add(V(0, -.025, 0)), w,
        EYE.clone().add(V(0, .5, 0)).addScaledVector(d, .3).normalize()]);
    };
    for (const [t, sd] of [[.42, 1], [.62, -1], [.80, 1], [.94, -1]]) leaf(b.clone().lerp(e, t),
      sd * (1.0 + R() * .35), .135 + R() * .03, .085);
    leaf(e, (R() - .5) * .5, .17, .09);
    blades(list, mat('leaf', { shift: dep }), g); }
  return g;
}
export function bonsai(p, k, parent) {
  const g = new THREE.Group();
  g.position.copy(p);
  g.scale.setScalar(k);
  parent.add(g);
  const bark = mat('ochre', { shift: -.4 });
  const pg = new THREE.CylinderGeometry(.21, .165, .10, 4, 1);
  pg.rotateY(Math.PI / 4);
  const b = add(pg, mat('pot'), V(0, .055, 0), g);
  b.scale.set(1.15, 1, .85);
  const rim = add(new THREE.CylinderGeometry(.228, .225, .03, 4, 1).rotateY(Math.PI / 4),
    mat('pot', { shift: .6 }), V(0, .105, 0), g);
  rim.scale.set(1.15, 1, .85);
  const so = add(new THREE.CylinderGeometry(.195, .195, .02, 4, 1).rotateY(Math.PI / 4),
    mat('leaf', { shift: -1.6 }), V(0, .118, 0), g);
  so.scale.set(1.15, 1, .85);
  const tr = blend(.03, limb([-.01, .11, 0], [.035, .20, .01], .036, .028),
    limb([.035, .20, .01], [-.005, .30, 0], .027, .021),
    limb([-.005, .30, 0], [.02, .40, 0], .02, .016), limb([.03, .20, 0], [-.13, .27, .02], .016, .012),
    limb([.0, .27, 0], [.16, .29, .02], .015, .011), limb([-.05, .11, .03], [0, .14, 0], .014, .02),
    limb([.06, .11, .03], [.01, .15, 0], .014, .02));
  add(skin(tr, [-.2, .1, -.08], [.24, .46, .1], .008), bark, null, g);
  const tuft = (c, r, id) => {
    const n = (x, y,
      z) => .012 * Math.sin(x * 88 + z * 40) * Math.sin(y * 92 + x * 30) + .008 * Math.sin(z * 120 + x * 70);
    const f = blend(.05, egg(c, r),
      egg([c[0] - r[0] * .45, c[1] - r[1] * .25, c[2] + .02], [r[0] * .6, r[1] * .75, r[2] * .7]),
      egg([c[0] + r[0] * .5, c[1] - r[1] * .3, c[2] + .03], [r[0] * .55, r[1] * .65, r[2] * .7]));
    add(skin((x, y, z) => f(x, y, z) + n(x, y, z), c.map((v, i) => v - r[i] * 1.35 - .03), c.map((v, i) => v + r[i] * 1.35 + .04), .010),
      mat('leaf', { shift: .3 }), null, g);
    };
  tuft([.02, .47, 0], [.17, .085, .13]);
  tuft([-.185, .30, .03], [.105, .058, .09]);
  tuft([.215, .315, .03], [.10, .055, .09]);
  return g;
}
