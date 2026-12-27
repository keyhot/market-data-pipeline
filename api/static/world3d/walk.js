// /world in three.js: how the robot gets about. A walk is a list of footfalls, made
// when it sets out: turn on the spot towards the goal, short steps along a straight
// line, turn to face the way it should stand. Away from us it goes backwards, like any
// machine that has a reverse, so that we see its face and not its back. Only one foot moves at a time and the
// other does not move at all, so no foot can slide. The body is always half way
// between the feet. Plain numbers, no scene: `puppet.js` bends the legs to it.
//
// A new goal in mid-walk takes effect at the next footfall, from the feet as they
// then stand.

import { clamp, smooth } from "./ease.js";

// Metres, radians, seconds. `half` is how far a foot stands from the middle.
// An old machine: short steps, and it stands a moment on each.
export const GAIT = { stride: 0.21, turn: 0.62, step: 0.36, pivot: 0.3, high: 0.045 };
const MOST = 128;                    // footfalls in one walk; the room is not 25 m wide
const VIEWER = -0.51;               // the heading that looks into the camera
const HERE = 0.03;                   // nearer than this is there already

const foot = () => ({ x: 0, z: 0, yaw: 0, y: 0, pitch: 0 });

// The same heading within half a turn of the viewer's, which is 0.
export const wrap = (a) => a - 2 * Math.PI * Math.round(a / (2 * Math.PI));

// The way from one heading to another. Where both ways are about as long it turns
// past the viewer, who then sees its face and not its back.
export function turnBetween(from, to) {
  const direct = wrap(to) - wrap(from);
  return Math.abs(direct) <= 3.7 ? direct : direct - 2 * Math.PI * Math.sign(direct);
}

// Feet are [its left, its right].
export function makeWalk(x, z, yaw, half) {
  const walk = {
    x, z, yaw, half, feet: [foot(), foot()], from: foot(), goal: { x, z, yaw },
    back: 1, asked: false, count: 0, at: 0, spent: 0, going: 0,
    which: new Uint8Array(MOST), toX: new Float64Array(MOST), toZ: new Float64Array(MOST),
    toYaw: new Float64Array(MOST), lasts: new Float64Array(MOST) };
  for (let i = 0; i < 2; i++) spot(walk, i, x, z, yaw, walk.feet[i]);
  return walk;
}

// Where foot `i` stands when the body is at x, z.
function spot({ half }, i, x, z, yaw, out) {
  const side = i ? -half : half;
  out.x = x + side * Math.cos(yaw); out.z = z - side * Math.sin(yaw); out.yaw = yaw;
}

const scratch = foot();
function footfall(walk, i, x, z, yaw, lasts) {
  if (walk.count === MOST) return;
  const n = walk.count++;
  spot(walk, i, x, z, yaw, scratch);
  walk.which[n] = i; walk.lasts[n] = lasts;
  walk.toX[n] = scratch.x; walk.toZ[n] = scratch.z; walk.toYaw[n] = yaw;
}

// The outer foot opens, the other closes: toes never point at each other.
function turnSteps(walk, x, z, from, by) {
  const n = Math.ceil(Math.abs(by) / GAIT.turn - 1e-9), lead = by > 0 ? 0 : 1;
  for (let k = 1; k <= n; k++) {
    footfall(walk, lead, x, z, from + by * k / n, GAIT.pivot);
    footfall(walk, 1 - lead, x, z, from + by * k / n, GAIT.pivot);
  }
}

function plan(walk) {
  const { x, z, goal } = walk;
  walk.asked = false; walk.count = walk.at = 0; walk.spent = 0;
  const far = Math.hypot(goal.x - x, goal.z - z);
  let yaw = walk.yaw;
  if (far > HERE) {
    const ahead = Math.atan2(goal.x - x, goal.z - z);
    walk.back = Math.abs(ahead - VIEWER) > Math.PI / 2 && Math.abs(ahead - VIEWER) < Math.PI * 1.5 ? -1 : 1;
    const by = turnBetween(yaw, walk.back < 0 ? ahead + Math.PI : ahead);
    turnSteps(walk, x, z, yaw, by);
    yaw += by;
    const n = Math.ceil(far / GAIT.stride);
    for (let k = 1; k <= n; k++) {
      footfall(walk, k % 2, x + (goal.x - x) * k / n, z + (goal.z - z) * k / n, yaw, GAIT.step);
    }
    footfall(walk, 1 - n % 2, goal.x, goal.z, yaw, GAIT.step);
  }
  turnSteps(walk, goal.x, goal.z, yaw, turnBetween(yaw, goal.yaw));
  // It was stopped with its feet apart, or turned a hair: bring them home.
  const last = yaw + turnBetween(yaw, goal.yaw);
  for (let i = 0; i < 2; i++) {
    spot(walk, i, goal.x, goal.z, last, scratch);
    let { x: fx, z: fz, yaw: turned } = walk.feet[i];
    for (let k = 0; k < walk.count; k++) {
      if (walk.which[k] === i) { fx = walk.toX[k]; fz = walk.toZ[k]; turned = walk.toYaw[k]; }
    }
    if (Math.hypot(fx - scratch.x, fz - scratch.z) > 1e-6 || Math.abs(turned - last) > 1e-6) {
      footfall(walk, i, goal.x, goal.z, last, GAIT.pivot);
    }
  }
}

export function setOut(walk, x, z, yaw) {
  walk.goal.x = x; walk.goal.z = z; walk.goal.yaw = yaw;
  walk.asked = true;
}
export const arrived = (walk) => !walk.asked && walk.at >= walk.count;

export function tickWalk(walk, dt) {
  let left = dt;
  while (left > 0) {
    if (walk.spent === 0) {
      if (walk.asked) plan(walk);
      if (walk.at >= walk.count) break;
      const f = walk.feet[walk.which[walk.at]];
      walk.from.x = f.x; walk.from.z = f.z; walk.from.yaw = f.yaw;
    }
    const n = walk.at, f = walk.feet[walk.which[n]], { from } = walk;
    const step = Math.min(left, walk.lasts[n] - walk.spent);
    walk.spent += step; left -= step;
    const done = walk.spent >= walk.lasts[n] - 1e-9;
    // Both feet are on the floor for the first and the last bit of a step.
    const q = done ? 1 : clamp(walk.spent / walk.lasts[n] * 1.16 - 0.08, 0, 1), u = smooth(q);
    f.x = from.x + (walk.toX[n] - from.x) * u;
    f.z = from.z + (walk.toZ[n] - from.z) * u;
    f.yaw = from.yaw + (walk.toYaw[n] - from.yaw) * u;
    const air = done ? 0 : Math.sin(Math.PI * q);
    f.y = GAIT.high * air * air;
    f.pitch = done ? 0 : walk.back * 0.5 * air * air * (1 - 2 * q);
    if (done) { walk.at++; walk.spent = 0; }
  }
  const a = walk.feet[0], b = walk.feet[1], busy = walk.at < walk.count;
  walk.x = (a.x + b.x) / 2; walk.z = (a.z + b.z) / 2; walk.yaw = (a.yaw + b.yaw) / 2;
  walk.going = clamp(walk.going + (busy ? dt : -dt) / 0.25, 0, 1);
}
