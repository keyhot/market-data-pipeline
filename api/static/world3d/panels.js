// /world in three.js: the frames of the room's screens. Each is hung where the approved
// picture has it; `panels` says where the corners of its glass land on the picture, which
// is all the lettering needs (sheet.js). What a panel shows is in screens.js.
import { THREE, V, box, project, onBack, prism, room } from "./kit.js";
import { dark, glow, mat, navy } from "./material.js";

// By name: {name, tl, tr, bl, br, corners}, the corners in picture pixels and in the room.
export const panels = new Map();

/** A framed screen. `at` gives its top-left pixel and size in pixels of the frame. */
function wallScreen(name, x, y, w, h, { z = .07, bez = .035, tone = 0 } = {}) {
  const a = onBack(x, y, z), b = onBack(x + w, y, z), d = onBack(x, y + h, z), W = b.x - a.x,
    H = a.y - d.y;
  const g = new THREE.Group();
  g.position.set(a.x, a.y, 0);
  room.add(g);
  return framed(name, g, W, H, z, bez, tone);
}
export function framed(name, g, W, H, z, bez, tone = 0) { // origin top-left of the front, x right, y up, z out
  const m = mat('navy', { shift: tone }),
    mk = (x, y, w, h, d = z) => box(w, h, d, m, V(x + w / 2, -y - h / 2, d / 2), g);
  mk(0, 0, W, bez);
  mk(0, H - bez, W, bez);
  mk(0, bez, bez, H - 2 * bez);
  mk(W - bez, bez, bez, H - 2 * bez);
  box(W - bez, H - bez, .01, glow('k1', { over: 1 }), V(W / 2, -H / 2, z - .022), g, { cast: false });
  g.updateMatrixWorld(true); const c = (x, y) => g.localToWorld(V(x, y, z - .017));
  const corners = { tl: c(bez, -bez), tr: c(W - bez, -bez), bl: c(bez, bez - H), br: c(W - bez, bez - H) };
  panels.set(name, { name, corners, ...Object.fromEntries(Object.entries(corners).map(([key, at]) => [key, project(at)])) });
  return { g, W, H };
}
/** A row of small lights that never go out. */
export const leds = (g, x, y, z, n, dx, cols, s = .012) => {
  for (let i = 0; i < n; i++) box(s, s, .01, glow(cols[i % cols.length]), V(x + i * dx, y, z), g,
    { cast: false });
};

/** Every screen but the trader's own, which stands on his desk (furniture.js). */
export function hangPanels() {
  wallScreen('sign', 160, 27, 444, 19, { z: .05, bez: .018, tone: -.3 });
  wallScreen('chart1', 197, 58, 208, 132, { z: .09, bez: .042, tone: .4 });
  wallScreen('chart2', 415, 50, 156, 112, { z: .08, bez: .038, tone: .3 });
  wallScreen('record', 322, 194, 84, 64, { bez: .025 });
  wallScreen('day', 414, 170, 88, 64, { bez: .025 });
  wallScreen('swing', 510, 155, 88, 31, { bez: .022 });
  wallScreen('bets', 510, 188, 88, 45, { bez: .022 });
  wallScreen('log', 66, 150, 124, 88, { z: .06, bez: .03, tone: -.2 });
  { // fear and greed: an old tube monitor hung from an arm, tilted down
    const a = onBack(12, 40, .5), g = new THREE.Group();
    g.position.copy(a);
    g.rotation.x = .16;
    room.add(g);
    const W = 1.12, H = .74;
    framed('fear', g, W, H, .06, .05, .5);
    box(W + .02, H + .02, .16, navy(.1, .5), V(W / 2, -H / 2, -.08), g);
    prism([[0.1, -.06], [W - .1, -.06], [W - .2, -H + .16], [.2, -H + .16]], .22, navy(-.3),
      V(0, 0, -.38), g);
    box(.1, .1, .3, dark(.6), V(W / 2, -H * .4, -.5), g);
    leds(g, W - .2, -H + .022, .065, 2, .05, ['w7', 't6'], .016);
  }
  // receiver under it
  {
    const a = onBack(66, 128, .24), g = new THREE.Group();
    g.position.copy(a);
    room.add(g);
    box(.78, .13, .24, navy(0, .4), V(.42, -.065, -.12), g);
    leds(g, .1, -.045, 0, 5, .07, ['t5', 't6', 't5', 'k5', 't5'], .03);
    leds(g, .56, -.08, 0, 4, .045, ['w7', 'r5', 'k5', 'w7']);
    box(.34, .012, .01, dark(), V(.24, -.095, 0), g);
  }
}
