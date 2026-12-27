// /world in three.js: the light an event throws into the room. Its tier (0 to 3) is worked out
// from Python's cuts (../world/tiers.js), and how long it lasts is the shared rule of the
// swell (../world/rules.js): up in 0.7 s, there for 2.6 s, down in 1.8 s. The beacon alone
// stays until the robot has told what happened (`told`), at most SCENE seconds.
//
//   any tier above 0   the coin's chart shines more, the lights of the rack hurry
//   tier 3             a slow beacon over the wall as well: amber, or red if it is bad news
//
// Nothing here can strobe: a light only ever moves towards where it should be, at one pace,
// so a burst of events keeps it up instead of starting it again and again.
import { SWELL_DECAY_S, SWELL_FLOOR_S, SWELL_HOLD_S, SWELL_PUSH_S, SWELL_TIER, reactionFor, swellEase } from "../world/rules.js";
import { tierOf } from "../world/tiers.js";

const SCENE = 15;                          // s, its way up included
const STRONG = [0, .4, .7, 1];             // by tier
const BAD = new Set(["alarmed", "dejected", "grim"]);
const isBad = (event) => BAD.has(reactionFor(event).mood) || Number(event.payload?.return) < 0;

function makeLight() {
  let at = 0, want = 0, left = 0;
  return {
    up(much, stay = SWELL_PUSH_S + SWELL_HOLD_S) { want = left > 0 ? Math.max(want, much) : much; left = stay; },
    /** Not longer than this from now. */
    until(stay) { left = Math.min(left, Math.max(0, stay)); },
    rest() { at = want = left = 0; },
    tick(dt) {
      left = Math.max(0, left - dt);
      const to = left > 0 ? want : 0;
      at = to > at ? Math.min(to, at + dt / SWELL_PUSH_S) : Math.max(to, at - dt / SWELL_DECAY_S);
      return swellEase(at);
    },
  };
}

/** `symbols`: the coins in the order of their charts. */
export function makeGlow(symbols) {
  const charts = symbols.slice(0, 2).map(makeLight), rack = makeLight(), beacon = makeLight();
  let clock = 0, since = -Infinity;
  const now = { charts: charts.map(() => 0), rack: 0, beacon: 0, red: false };
  return {
    now,
    /** A live event. -> its tier. */
    happens(event) {
      const tier = event?.event_type ? tierOf(event.event_type, Number(event.severity) || 0) : 0;
      if (tier < 1) return 0;
      charts[symbols.indexOf(event.symbol)]?.up(STRONG[tier]);
      rack.up(STRONG[tier]);
      if (tier >= SWELL_TIER && clock - since >= SWELL_FLOOR_S) {
        since = clock;
        now.red = isBad(event);
        beacon.up(1, SCENE);
      }
      return tier;
    },
    /** The scene of the event that lit the beacon is over, or there is none. */
    told() { beacon.until(SWELL_PUSH_S + SWELL_HOLD_S - (clock - since)); },
    rest() { for (const light of [...charts, rack, beacon]) light.rest(); since = -Infinity; this.tick(0); },
    tick(dt) {
      clock += dt;
      charts.forEach((light, i) => { now.charts[i] = light.tick(dt); });
      now.rack = rack.tick(dt);
      // It breathes once: down a little and up again, and is still from then on.
      const t = Math.max(0, Math.min(1, (clock - since - SWELL_PUSH_S) / SWELL_HOLD_S));
      now.beacon = beacon.tick(dt) * (1 - .4 * Math.sin(Math.PI * t) ** 2);
    },
  };
}
