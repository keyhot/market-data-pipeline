// /world in three.js: the cameras of the close-ups. Each stands still (D226) and is cut to,
// never moved to (cuts.js says when). They are cameras of their own nearer to things: a pixel
// is as large as in the whole view, so there is more in the picture and nothing is enlarged.
//
// A shot is told like this: `of`, a point of the room, is seen at the pixel `at`, `far` metres
// ahead; the camera looks `turn` radians to the right of the back wall's normal, from `high`
// metres above the floor, through a lens of `lens` (the whole view: .51, 4.25 and 3.5).
// `window`: how far the city is moved behind the glass, in pixels: the city is so far away
// that a camera a few steps nearer sees it no larger, only from another corner.
import { V, makeView } from "./kit.js";

export const SHOTS = {
  btc: { of: [-3.12, 2.13, 0], at: [660, 165], far: 5.2, turn: -.01, high: 1.65, lens: 2.45 },
  eth: { of: [-1.23, 2.17, 0], at: [715, 150], far: 9, turn: .5, high: 1.85, lens: 4.2 },
  trader: { of: [-1.27, 1.25, 2.42], at: [605, 215], far: 5.6, turn: .6, high: 2.2, lens: 3, window: [-10, -55] },
};

export function viewOf(name, { of, at, far, turn, high, lens, window = [0, 0] }) {
  const ahead = V(Math.sin(turn), 0, -Math.cos(turn)), side = V(-ahead.z, 0, ahead.x), point = V(...of);
  const eye = point.clone().addScaledVector(ahead, -far).addScaledVector(side, -(at[0] - 480) * far / (480 * lens)).setY(high);
  return { ...makeView(name, eye, ahead, lens, [480, at[1] + 480 * lens * (point.y - high) / far], .8, 60), window };
}

const BEHIND = .5;                     // metres: what is nearer to the eye than this has no place in the picture
/**
 * Where the glass of each screen lands in a view: a Map like `panels` (panels.js), of those
 * that are in the picture. `k`: how much larger than in the whole view it is written on.
 */
export function panelsIn(view, panels) {
  const out = new Map();
  for (const [name, panel] of panels) {
    const points = Object.values(panel.corners);
    if (points.some((p) => view.depth(p) < BEHIND)) continue;
    const [tl, tr, bl, br] = ["tl", "tr", "bl", "br"].map((key) => view.project(panel.corners[key]));
    if (Math.max(tr[0], br[0]) < 0 || Math.min(tl[0], bl[0]) > 960 || Math.max(bl[1], br[1]) < 0 || Math.min(tl[1], tr[1]) > 480) continue;
    const k = Math.min((tr[0] - tl[0]) / (panel.tr[0] - panel.tl[0]), (bl[1] - tl[1]) / (panel.bl[1] - panel.tl[1]), (br[1] - tr[1]) / (panel.br[1] - panel.tr[1]));
    out.set(name, { name, tl, tr, bl, br, k });
  }
  return out;
}
