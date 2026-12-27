// /world in three.js: where the robot can stand and what it can look at. Places are given by
// the pixel of the picture its feet stand on: 461 is by the wall screens, more is nearer to us,
// and past 480 its feet leave the picture. Every one is chosen so that nothing of it, standing
// there, hides a word of a screen (tests/api/room3d/test_room3d_cast.py measures that).
import { V, onBack, onWin, onY } from "./kit.js";

const stand = (x, y, turn) => { const { x: wx, z } = onY(x, y); return { x: wx, z, turn }; };
/** `turn`: which way it faces when it has nothing to look at there; 0 is towards +z. */
export const PLACES = {
  home: stand(251, 461, -.10),
  chart1: stand(262, 475, .05),
  chart2: stand(386, 594, -.05),
  rack: stand(148, 552, .30),
  desk: stand(330, 600, -.10),
};
/** What it can turn to: a point of the room. */
export const SIGHTS = {
  chart1: onBack(301, 124, .1),
  chart2: onBack(493, 106, .1),
  log: onBack(128, 194, .1),
  record: onBack(364, 226, .1),
  rack: onY(62, 420).setY(1.15),
  trader: V(-1.15, 1.15, 2.35),
  window: onWin(800, 130),
};
/** Where the tip of its finger goes to show a chart, a pixel just under that chart. */
export const TIPS = { chart1: [313, 198], chart2: [440, 245] };
/** Which way it turns its body to show or read something: never its back to us. */
export const TOWARDS = { chart1: .35, chart2: .40, rack: -1.60, window: .60, trader: .55, log: -1.1, record: .45 };
/** We are at -.51. Farther round than this its face is gone, so there its head stops: a look
 *  at a chart is half its face and the way it leans, not the back of its head. */
export const FACING = [-1.95, .80];
