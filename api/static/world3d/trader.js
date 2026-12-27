// /world in three.js: what the trader does with his time. He is a set of finished bodies
// (bodies.js, wardrobe.js): a pose breathes, and one pose turns into its neighbour through a
// few steps. Showing a body costs nothing. Which pose, and for how long, is decided here:
//
//   the market (Python's `room.cast.market`)   what he does, minutes at a time
//     quiet      rests, watches, sleeps now and then
//     normal     watches and works
//     nervous    sits tense, watches
//   an event (Python's `room.trader`)          for a while, then back to the above
//     tense      a big fall, or a trade that lost money
//     pleased    a trade that made money: nothing else, ever
//     working    he has opened a trade
//     look       something else worth a look
//     stir       the robot was judged: he leans in to see
//   nothing, for long                          once in ten minutes or so, unless he is tense
//     stretch    both arms up, a few seconds; whatever happens comes before it
//
// He needs no trades to look alive. A trade nobody knows the result of is worth a look and
// no more, and that is Python's decision too (world/reactions.py, `trader_moment`).
import { rng32 } from "../world/rules.js";
import { FIRST, STEPS_A_SECOND, atRest, route, steps } from "./bodies.js";

// [pose, shortest, longest] in seconds. One after the other, never the same twice running.
export const DAYS = {
  quiet: [["resting", 150, 280], ["watching", 120, 240], ["asleep", 180, 330], ["resting", 100, 200], ["working", 90, 180], ["watching", 150, 260]],
  normal: [["watching", 120, 220], ["working", 130, 240], ["watching", 100, 180], ["working", 120, 200], ["resting", 70, 120]],
  nervous: [["tense", 80, 150], ["watching", 60, 110]],
};
// How long a moment keeps him: [pose, seconds].
export const MOMENTS = { tense: ["tense", 60], pleased: ["pleased", 24], working: ["working", 75], look: ["watching", 26], stir: ["working", 11], stretch: ["stretching", 4.5] };
const STRETCH = [420, 900];            // s from one to the next
const WEIGHT = { stretch: -1, look: 0, stir: 0, working: 1, pleased: 2, tense: 2 };
const NOD_OFF = 40;                    // s he lies awake before he is asleep, so it is never at once
const LINGER = 0.55;                   // s he stays in a pose he only passes through

/** `has(name)`: whether that body is here yet; `show(name)`: put it on. */
export function makeTrader({ has, show, seed = 5 }) {
  const rand = rng32(seed);
  let market = "quiet", at = 0, pose = FIRST, want = FIRST, held = 0, since = 0, until = 45, moment = null, left = 0;
  let way = [], from = 0, shown = null, step = 0, stretched = STRETCH[0];
  const put = (name) => { if (name !== shown && has(name)) { shown = name; show(name); } };
  const span = ([, least, most]) => least + rand() * (most - least);

  // What he does next by himself.
  function carryOn() {
    const day = DAYS[market];
    for (let i = 0; i < day.length; i++) {
      const next = day[at++ % day.length];
      if (next[0] === want) continue;
      want = next[0];
      until = span(next) + (want === "asleep" ? NOD_OFF : 0);
      held = 0;
      return;
    }
  }
  // The steps to the next pose on the way to `goal`; nothing if a body is still being made.
  function setOut(goal) {
    const next = route(pose, goal)?.[0];
    if (!next || !has(next)) return;
    way = [...steps(pose, next).filter(has), next];
    from = 0; step = 0;
    pose = next;
  }

  function tick(dt) {
    since += dt;
    if (way.length) {
      step += dt * STEPS_A_SECOND;
      from = Math.min(way.length - 1, Math.floor(step));
      put(way[from]);
      if (step >= way.length) { way = []; since = 0; }
      return;
    }
    if (moment && (left -= dt) <= 0) { moment = null; held = 0; }
    if (!moment && (held += dt) > until) carryOn();
    if ((stretched -= dt) < 0 && !moment && market !== "nervous" && pose === "watching" && want === "watching" && has("stretching")) {
      moment = "stretch"; left = MOMENTS.stretch[1] + 1;
      stretched = span(["", ...STRETCH]);
    }
    const goal = moment ? MOMENTS[moment][0] : want;
    // On the way to sleep he lies awake first.
    const drowsy = goal === "asleep" && pose === "resting" && since < NOD_OFF;
    if (goal !== pose && !drowsy && since > (pose === want ? 0 : LINGER)) setOut(goal);
    if (!way.length) put(atRest(pose, since));
  }

  return {
    tick,
    /** `quiet`, `normal` or `nervous`; anything else is quiet. */
    market(name) {
      const now = Object.hasOwn(DAYS, name) ? name : "quiet";
      if (now === market) return;
      const worse = now === "nervous" || market === "quiet";
      market = now; at = 0;
      if (worse) { held = until; } else until = Math.min(until, held + 30);
    },
    /** One of MOMENTS. A lesser one does not take the place of a greater. */
    react(name) {
      if (!Object.hasOwn(MOMENTS, name)) return;
      if (moment && WEIGHT[moment] > WEIGHT[name]) return;
      moment = name; left = MOMENTS[name][1];
    },
    /** The robot has something to show: he opens his eyes, or looks up from his work, or, if he
     *  was watching anyway, leans in. So that he always moves, and it says nothing of his money. */
    glance() { if (!moment || moment === "stretch") { moment = pose === "watching" ? "stir" : "look"; left = 11; } },
    /** Whatever he was doing because of an event is long over: back to his day. */
    over() { left = 0; },
    /** The first body, whenever it is there. */
    begin() { put(FIRST); },
    get pose() { return pose; }, get shown() { return shown; }, get moment() { return moment; }, get want() { return want; },
    /** In a pose, and not on the way to another. */
    get settled() { return !way.length && !moment; },
    get awake() { return pose !== "asleep"; },
  };
}
