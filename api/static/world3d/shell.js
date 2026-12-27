// /world in three.js: walls, floor, the window's frame and the cables.
import { V, box, lines, onBack, onWin, onY, room, span, tube } from "./kit.js";
import { dark, mat, navy, newId } from "./material.js";

/** -> {floor, seam, windowTop}: the wet floor, the material of drawn seams, that edge's height. */
export function buildShell() {
  const wall = mat('wall'), seam = mat('wall', { shift: -1.2, noedge: 1, bias: .01 });
  newId();       // unused; the stains on everything after it follow these numbers (material.js)
  const floor = span(V(-9, -.02, -.02), V(.02, 0, 9), mat('dark', { shift: .4 }));
  span(V(-9, 0, -.06), V(0, 4.8, 0), wall);
  const w0 = onWin(655, 24), w1 = onWin(932, 24), w2 = onWin(655, 206), zt = w0.z, zb = w1.z, yt = w0.y,
    yb = w2.y;
  span(V(0, 0, 0), V(.14, yb, 8), wall);
  span(V(0, yt, 0), V(.14, 4.8, 8), wall);
  span(V(0, yb, 0), V(.14, yt, zt), wall);
  span(V(0, yb, zb), V(.14, yt, 8), wall);
  for (const x of [-7.2, -5.72, -4.62, -3.06, -1.55]) { lines([V(x, 0, .002), V(x, 4.8, .002)], seam); }
  lines([V(-9, 2.62, .003), V(0, 2.62, .003), V(-9, .14, .02), V(0, .14, .02)], seam);
  span(V(-9, 0, 0), V(-.02, .13, .02), navy(-.6));
  span(V(-.07, 0, 0), V(0, 4.8, .07), navy(-.8)); // corner conduit
  span(V(-.14, 0, .10), V(-.0, 4.8, .15), dark(.4));
  // ---- window
  const fr = () => navy(.35), t = .10, dp = .09;
  span(V(-dp, yt, zt - t), V(0, yt + t, zb + t), fr());
  span(V(-dp - .05, yb - t, zt - t), V(0, yb, zb + t), fr());
  span(V(-dp, yb, zt - t), V(0, yt, zt), fr());
  span(V(-dp, yb, zb), V(0, yt, zb + t), fr());
  span(V(.02, yb, zt), V(.12, yb + .03, zb), navy(.6));
  span(V(.09, yb, zt), V(.10, yt, zb), mat('navy', { city: 1 }), room, { cast: false });
  return { floor, seam, windowTop: yt };
}

export function buildCables() {
  const cb = (pts, r = .016, m = dark(.5)) => tube(pts, r, m, room, { sides: 5 });
  const B = (x, y, z = .05) => onBack(x, y, z);
  cb([B(158, 134, .12), B(172, 142, .10), B(188, 142, .08), B(200, 126, .08)]);
  cb([B(96, 0, .2), B(100, 20, .2), B(98, 44, .2)], .02);
  cb([B(150, -4, .04), B(158, 10, .04), B(168, 24, .02)], .018);
  cb([B(172, 48, .02), B(182, 74, .04), B(187, 104, .04), B(178, 130, .04), B(150, 142, .06)], .018);
  cb([B(330, 0, .2), B(390, 16, .25), B(450, 14, .25), B(520, -4, .2)], .018);
  cb([B(350, 0, .2), B(400, 9, .25), B(440, 8, .25), B(490, -4, .2)], .014);
  cb([B(150, 238, .06), B(152, 262, .1), B(146, 290, .2)], .016);
  cb([B(160, 238, .06), B(164, 270, .1), B(158, 300, .2)], .016);
  cb([B(355, 256, .05), B(357, 275, .05), B(352, 300, .1)], .015);
  cb([B(364, 256, .05), B(367, 280, .05), B(372, 304, .1)], .015);
  cb([B(446, 236, .05), B(448, 252, .05), B(440, 275, .1)], .015);
  cb([B(456, 234, .05), B(459, 250, .06), B(455, 275, .1)], .015);
  cb([B(575, 236, .05), B(577, 250, .05), B(570, 262, .1)], .014);
  const fl = (x, y) => onY(x, y, .02);
  cb([fl(168, 418), fl(196, 436), fl(236, 452), fl(290, 446), fl(330, 420), fl(352, 398), fl(392, 380)],
    .022);
  cb([fl(160, 406), fl(200, 412), fl(240, 404), fl(300, 396), fl(340, 402), fl(395, 372)], .018);
  cb([fl(305, 432), fl(340, 440), fl(372, 424), fl(384, 400), fl(398, 390)], .015,
    mat('ochre', { shift: -1 }));
  cb([V(-.28, .62, 2.2), V(-.34, .36, 2.4), V(-.34, .34, 2.7), V(-.28, .62, 2.95)], .015);
  cb([V(-.28, .62, 2.25), V(-.36, .44, 2.42), V(-.36, .42, 2.65), V(-.28, .62, 2.85)], .012);
  span(B(170, 250, .0).setZ(0), B(176, 330, 0).setZ(.04), dark(.4));
  span(B(180, 246, .0).setZ(0), B(186, 340, 0).setZ(.04), dark(.4));
  {
    const p = B(300, 330, 0);
    box(.24, .2, .05, navy(.1, .4), V(p.x, p.y, .025), room);
    box(.09, .09, .02, dark(), V(p.x - .05, p.y, .05), room);
    box(.09, .09, .02, dark(), V(p.x + .06, p.y, .05), room);
  }
}
