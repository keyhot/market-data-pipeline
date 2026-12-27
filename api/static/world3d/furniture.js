// /world in three.js: what stands in the room: rack, cabinet, desk with all that lies on it, the
// console under the window and the low table in front. Built once, never moved.
import {
  THREE, V, add, box, cyl, lines, onWin, onY, prism, rng, room, span,
} from "./kit.js";
import { dark, glow, mat, navy, newId } from "./material.js";
import { framed, leds } from "./panels.js";
import { bonsai, fern, shrub } from "./plants.js";

const TOP = .77, CONSOLE_X = -.80, DESK_END = 4.05;        // metres: the desk's height, its inner edge, its near end
// Where the desk lamp stands; lamps.js puts its light there.
export const LAMP_FOOT = V(-.36, TOP, .80);

/** `seam`: the material of drawn seams (shell.js), `windowTop` that edge's height. */
export function buildFurniture({ seam, windowTop: yt }) {
  const T = TOP, bx = CONSOLE_X, z1 = DESK_END;
  // ---- rack, far left, cut by the frame
  {
    const p = onY(-26, 440), g = new THREE.Group();
    g.position.set(p.x, 0, 0);
    room.add(g);
    const W = .76, Dp = p.z, H = 2.02;
    box(W, H, Dp, navy(-.5, .4), V(W / 2, H / 2, Dp / 2), g);
    box(W - .08, H - .1, .02, dark(-.4), V(W / 2, H / 2, Dp), g);
    const r = rng(5);
    for (let i = 0; i < 12; i++) {
      const y = .16 + i * .148;
      box(W - .12, .128, .03, navy(-.2 + (i % 3) * .25, .3), V(W / 2, y + .06, Dp + .01), g);
      if (i % 4 === 1) for (let k = 0; k < 6; k++) box(.05, .08, .01, dark(.6),
        V(.14 + k * .09, y + .06, Dp + .03), g);
      else {
        leds(g, .5, y + .09, Dp + .03, 4, .04,
          [['t6', 't5', 'k5', 't6'], ['w7', 't5', 't6', 'k5'], ['t5', 't6', 't6', 'r5']][i % 3], .014);
        box(.28, .012, .01, dark(), V(.24, y + .05, Dp + .028), g);
        box(.28, .012, .01, dark(), V(.24, y + .08, Dp + .028), g);
      }
    }
    // Its small lights go out for a moment now and then (PICTURE in shaders.js).
    g.traverse(({ material: m }) => { if (m && m.uniforms.uCode.value >= 64) m.uniforms.uCode.value += 128; });
  }
  // ---- cabinet
  {
    const p = onY(92, 432), e = onY(172, 432), W = 1.0, H = 1.02, g = new THREE.Group();
    g.position.set(p.x, 0, p.z);
    room.add(g);
    prism([[0, 0], [0, H], [-.18, H + .10], [-.85, H + .10], [-.85, 0]], W, navy(.1, .5), V(0, 0, 0),
      g).rotation.y = Math.PI / 2 * -1;
    g.children[0].position.x = W;
    box(W - .12, .62, .02, navy(-.3, .5), V(W / 2, .37, .01), g);
    box(.03, .2, .03, navy(1), V(.13, .5, .03), g);
    box(.42, .08, .02, dark(), V(.6, .58, .025), g);
    leds(g, .45, .58, .04, 4, .06, ['c1', 'k6', 'c1', 'k7'], .014);
    box(.42, .11, .02, dark(), V(.72, .88, .005), g);
    leds(g, .62, .88, .02, 3, .07, ['c1', 'w7', 'k6'], .02);
    box(W - .12, .015, .015, dark(), V(W / 2, .74, .01), g);
    const top = new THREE.Group();
    top.position.set(0, H + .05, -.09);
    top.rotation.x = Math.atan2(.10, .18);
    g.add(top);
    box(.34, .012, .10, dark(), V(.3, .012, 0), top);
    leds(top, .18, .03, 0, 3, .05, ['t6', 't6', 't5'], .03);
    leds(top, .5, .03, .02, 2, .09, ['w7', 'w7'], .034);
    cyl(.10, .11, .03, navy(.4), V(.76, H + .115, -.45), g);
    cyl(.02, .02, .06, navy(1), V(.76, H + .13, -.45), g);
    box(.3, .06, .34, navy(-.1, .3), V(.28, H + .13, -.5), g);
    const f = cyl(.1, .1, .02, dark(), V(-.01, .8, -.45), g);
    f.rotation.z = Math.PI / 2;
    }
  // ---- the desk
  const L = onY(402, 416), Dz = L.z, X0 = L.x;
  const pid = newId();
  newId();             // unused, as in shell.js
  span(V(X0 - .02, T - .06, .0), V(0, T, Dz + .02), mat('navy', { id: pid, shift: .35 }));
  span(V(bx, T - .06, Dz + .02), V(0, T, z1), mat('navy', { id: pid, shift: .35 }));
  span(V(X0, 0, .04), V(X0 + .62, T - .06, Dz - .02), navy(.25, .4));
  span(V(X0 + .62, .0, .30), V(bx + .1, T - .06, .34), dark(.6));
  span(V(X0 + .60, 0, Dz - .08), V(X0 + .66, T - .06, Dz - .02), navy(-.4));
  span(V(-.30, 0, Dz - .1), V(-.26, T - .06, z1), dark(-.4));
  span(V(bx + .04, 0, z1 - .08), V(-.0, T - .06, z1), navy(-.2));
  lines([V(-.302, .42, Dz), V(-.302, .42, z1)], seam);
  span(V(X0 - .02, T, 0), V(X0 + .05, T + .13, .5), navy(.1)); // raised lip
  {
    const z = Dz * .5;
    box(.02, .34, .66, navy(-.35), V(X0 - .012, .44, z), room);
    box(.02, .04, .5, dark(), V(X0 - .024, .54, z), room);
    for (let i = 0; i < 6; i++) box(.012, .016, .02, glow(['c1', 'k6', 'k7', 'c1', 'k6', 'c1'][i]),
      V(X0 - .036, .54, z - .19 + i * .075), room);
    box(.02, .012, .56, dark(), V(X0 - .024, .34, z), room);
  }
  { // drawer front under the top, foreground side
    span(V(X0 + .06, .42, Dz - .02), V(X0 + .54, .66, Dz), navy(0, .3));
    span(V(X0 + .06, .10, Dz - .02), V(X0 + .54, .39, Dz), navy(0, .3));
    span(V(X0 + .22, .56, Dz), V(X0 + .38, .58, Dz + .02), navy(1.2));
    span(V(X0 + .22, .28, Dz), V(X0 + .38, .30, Dz + .02), navy(1.2));
    }
  // things on it
  bonsai(V(X0 + .30, T, .86), .74, room);
  const pod = (x, z, w, h, d, draw, tilt = .32) => {
    const g = new THREE.Group();
    g.position.set(x, T, z);
    room.add(g);
    const b = prism([[0, 0], [d, 0], [d - tilt * h, h], [0, h]], w, navy(.15, .3), V(w, 0, -d), g);
    b.rotation.y = -Math.PI / 2;
    b.position.set(w, 0, -d);
    const f = new THREE.Group();
    f.position.set(0, 0, 0);
    f.rotation.x = -Math.atan(tilt);
    g.add(f);
    draw(f, w, h * Math.hypot(1, tilt));
    return g;
  };
  pod(-2.29, .74, .29, .27, .22, (f, w, h) => {
    box(w - .06, h - .06, .01, dark(), V(w / 2, h / 2, .004), f);
    box(.12, .13, .012, glow('t5'), V(w / 2, h * .57, .008), f);
    box(.09, .10, .014, glow('t7'), V(w / 2, h * .57, .01), f);
    leds(f, .08, .045, .01, 4, .045, ['c1', 'k6', 'c1', 'k6'], .014);
  });
  const keys = (f, x, y, nx, ny, dx, dy, m, s = .024) => {
    for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) box(s, s * .8, .014, m(i, j),
      V(x + i * dx, y + j * dy, .012), f);
  };
  { // the trader's own low wide monitor
    const g = new THREE.Group();
    g.position.set(-1.97, T + .372, .58);
    g.rotation.x = -.08;
    room.add(g);
    framed('trades', g, 1.33, .36, .06, .028, .5);
    box(1.2, .32, .06, dark(.4), V(.65, -.18, -.03), g);
    box(.5, .02, .2, navy(-.1), V(.65, -.375, .06), g);
  }
  { // keyboard, instanced keys
    const g = new THREE.Group();
    g.position.set(-1.98, T, 1.12);
    g.rotation.set(.05, .03, 0);
    room.add(g);
    box(1.0, .035, .34, navy(-.2), V(.5, .018, 0), g);
    const m = navy(.75), n = navy(-.2);
    const im = new THREE.InstancedMesh(new THREE.BoxGeometry(.054, .02, .05), m, 80);
    let i = 0;
    const M = new THREE.Matrix4();
    for (let y = 0; y < 5; y++) for (let x = 0; x < 16; x++) {
      M.makeTranslation(.05 + x * .06, .045, -.125 + y * .062); im.setMatrixAt(i++, M);
    } im.receiveShadow = true;
    g.add(im);
    }
  {
    const g = new THREE.Group();
    g.position.set(-.72, T, 1.05);
    g.rotation.y = .1;
    room.add(g);
    box(.38, .008, .28, dark(.4), V(0, .005, 0), g);
    const m = add(new THREE.SphereGeometry(.05, 10, 8), navy(.4), V(.03, .02, 0), g);
    m.scale.set(.8, .55, 1.3);
  }
  // docks
  {
    const g = new THREE.Group();
    g.position.set(-2.52, T, 1.16);
    room.add(g);
    cyl(.12, .13, .05, navy(-.2, .5), V(0, .025, 0), g);
    cyl(.07, .08, .03, navy(.6), V(0, .06, 0), g);
    leds(g, -.05, .03, .125, 2, .05, ['t6'], .02);
    box(.14, .05, .10, navy(.2), V(.30, .04, .0), g);
    box(.05, .10, .10, navy(.4), V(.24, .05, 0), g);
    box(.05, .10, .10, navy(.4), V(.36, .05, 0), g);
  }
  // lamp: the only warm light
  {
    const g = new THREE.Group();
    g.position.copy(LAMP_FOOT);
    room.add(g);
    const br = mat('ochre', { shift: .4 });
    cyl(.10, .115, .03, br, V(0, .015, 0), g, { cast: false });
    cyl(.016, .022, .30, br, V(0, .17, 0), g, { cast: false });
    cyl(.035, .035, .03, br, V(0, .06, 0), g, { cast: false });
    const sh = [[.075, .15, .10, 'w8'], [.15, .185, .045, 'w7']];
    let y = .455;
    cyl(.07, .15, .095, glow('w8'), V(0, .425, 0), g, { cast: false, seg: 12 });
    cyl(.15, .182, .05, glow('w7'), V(0, .353, 0), g, { cast: false, seg: 12 });
    cyl(.182, .176, .016, glow('w6'), V(0, .32, 0), g, { cast: false, seg: 12 });
    cyl(.03, .07, .012, glow('w7'), V(0, .478, 0), g, { cast: false });
    lines([V(.05, .32, .05), V(.05, .22, .05)], glow('w7', { noedge: 1 }), g);
    }
  {
    const g = new THREE.Group();
    g.position.set(-.44, T, 1.30);    // left of where his head lies when he sleeps: behind it, the pens stood up out of his hair
    room.add(g);
    cyl(.06, .055, .15, navy(0, .4), V(0, .075, 0), g, { seg: 12 });
    for (const [a, b, m] of [[.03, .02, 'ochre'], [-.03, .01, 'steel'], [0, -.03, 'steel'], [.02, -.02, 'paint']]) {
      const c = cyl(.007, .007, .16, mat(m), V(a, .19, b), g, { seg: 5 });
      c.rotation.z = -a * 9;
      c.rotation.x = b * 8;
    }
  }
  { // mug and papers: someone works here
    const g = new THREE.Group();
    g.position.set(-.62, T, 1.22);
    room.add(g);
    cyl(.042, .038, .085, mat('paint', { shift: -.6 }), V(0, .043, 0), g, { seg: 12 });
    }
  { // a computer in the dark under the desk
    const g = new THREE.Group();
    g.position.set(-1.62, .1, Dz - .62);
    room.add(g);
    box(.24, .46, .3, navy(.6, .3), V(0, .23, .22), g);
    box(.16, .02, .01, dark(), V(0, .38, .375), g);
    box(.16, .02, .01, dark(), V(0, .33, .375), g);
    leds(g, -.06, .28, .375, 2, .05, ['t6', 'w7'], .016);
    }
  // ---- console under the window, sloped to the chair
  {
    const g = new THREE.Group();
    g.position.set(bx + .02, T, 1.62);
    room.add(g);
    const Ln = z1 - 1.66;
    prism([[0, 0], [.70, 0], [.70, .24], [0, .05]], Ln, navy(.2, .3), V(0, 0, 0), g);
    const f = new THREE.Group();
    f.position.set(0, .05, 0);
    f.rotation.z = Math.atan2(.19, .70);
    g.add(f);
    const P = (x, z, w, d, m, h = .016) => box(w, h, d, m, V(x + w / 2, h / 2, z + d / 2), f);
    P(.05, .05, .6, .48, dark(.6), .006);
    for (let i = 0; i < 3; i++) for (let k = 0; k < 5; k++) P(.12 + i * .17, .10 + k * .08, .09, .045, navy(1));
    P(.05, .60, .6, .62, dark(.6), .006);
    for (let i = 0; i < 6; i++) {
      P(.12, .66 + i * .09, .40, .012, dark(-1), .010);
      P(.16 + ((i * 37) % 5) * .055, .645 + i * .09, .05, .04, navy(1.4), .03);
    }
    P(.05, 1.28, .6, .60, dark(.6), .006);
    for (let i = 0; i < 5; i++) P(.55, 1.33 + i * .10, .04, .05, glow('w7'));
    for (let i = 0; i < 4; i++) for (let k = 0; k < 6; k++) P(.12 + i * .10, 1.33 + k * .085, .05, .05,
      navy(1 + ((i + k) % 3) * .2));
    P(.05, 1.94, .6, .38, dark(.6), .006);
    P(.46, 2.0, .12, .24, glow('t4'));
    P(.50, 2.03, .02, .16, glow('t6'), .02);
    P(.12, 2.02, .09, .10, glow('r5'), .03);
    P(.27, 2.02, .06, .06, glow('w6'));
    P(.27, 2.14, .06, .06, navy(1.2));
    P(.12, 2.18, .09, .06, navy(1.2));
    }
  // ---- top right box with a status light, as in the reference
  {
    const a = onWin(842, 0, -.3);
    const g = new THREE.Group();
    g.position.set(-.02, yt + .14, a.z - .3);
    room.add(g);
    prism([[0, 0], [-.30, .10], [-.30, .42], [0, .5]], .95, navy(0), V(0, 0, 0), g);
    for (let i = 0; i < 5; i++) box(.012, .02, .05, glow(i === 4 ? 'r5' : 't6'),
      V(-.31, .24, .2 + i * .13), g);
  }
  // ---- foreground: a low table with plants
  {
    const a = onY(772, 480, .55), z = a.z;
    const g = new THREE.Group();
    room.add(g);
    const c = onY(782, 440, .55);
    span(V(c.x, 0, c.z), V(.6, .55, c.z + 2.2), navy(.1), g);
    shrub(V(c.x + .30, .55, c.z + .52), .19, .16, 3, g);
    fern(V(c.x + 1.10, .55, c.z + .16), .20, .28,
      [[-.25, 1.0, -.4], [.35, .98, -.4], [.9, .72, -.3], [-.85, .70, -.3], [.12, 1.08, 0], [-.55, .92, 0], [.65, .88, 0], [-1, .48, .4], [1, .46, .4], [-.4, .55, .8], [.45, .52, .8]],
      .62, 8, g);
  }
}
