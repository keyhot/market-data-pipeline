// /world in three.js: when the robot blinks and glances aside by itself. Seeded, so
// two runs are the same.
//
// Everything runs on seconds. What is left of a tick when something ends goes on to
// the next thing, so 30 and 60 frames a second give the same life. A long gap is
// never made up for: the caller hands over a short `dt` after one.

import { rng32 } from "../world/rules.js";

// [shortest, longest] wait between two, and how long one takes, in seconds.
const HABITS = [
  { name: "blink", wait: [2.4, 6.5], lasts: 0.2 },
  { name: "glance", wait: [6, 14], lasts: 2.4 }];

export function makeLife(seed) {
  const rand = rng32(seed);
  return { rand, habits: HABITS.map(({ name, wait, lasts }) => (
    { name, wait, lasts, left: wait[0] * (0.3 + rand()), at: -1, side: 1, size: 1 })) };
}

export function tickLife(life, dt) {
  const { rand, habits } = life;
  for (let i = 0; i < habits.length; i++) {
    const h = habits[i];
    let rest = dt;
    while (rest > 0) {
      if (h.at < 0) {
        const step = Math.min(rest, h.left);
        h.left -= step; rest -= step;
        if (h.left > 0) break;
        h.at = 0; h.side = rand() < 0.5 ? -1 : 1; h.size = 0.6 + 0.4 * rand();
      }
      const step = Math.min(rest, h.lasts - h.at);
      h.at += step; rest -= step;
      if (h.at < h.lasts) break;
      h.at = -1; h.left = h.wait[0] + rand() * (h.wait[1] - h.wait[0]);
    }
  }
}
