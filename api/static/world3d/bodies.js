// /world in three.js: which bodies the trader has, and how they get to the page. Every one
// is made once, in a worker, and showing him means picking one: nothing is built while he
// moves. A body has a name: a pose ("asleep"), a pose with some breath in it ("asleep*0.67")
// or a step on the way from one pose to another ("asleep:resting:0.250").
import { POSES } from "./poses.js";

export const FIRST = "asleep";
export const STEPS_A_SECOND = 12;
const BREATH = [0, .33, .67, 1, 1, .67, .33, 0], BREATH_S = 4.5;
/** Which poses can follow each other, and in how many steps; back again through the same. */
export const BLENDS = [["asleep", "resting", 3], ["resting", "watching", 6], ["watching", "working", 6],
  ["watching", "tense", 6], ["watching", "pleased", 5], ["watching", "stretching", 6]];
const breath = (pose, k) => (k ? `${pose}*${k}` : pose);
const between = ([a, b, n]) => Array.from({ length: n }, (_, i) => `${a}:${b}:${((i + 1) / (n + 1)).toFixed(3)}`);
/** The order they are made in: what he may need first. The one he starts in, every pose he can be
 *  asked for, the breath of the first, the steps between poses; then the other breaths, and last
 *  the pose that is only for himself (he holds his breath in it). */
const OWN = "stretching", ALL = Object.keys(POSES).filter((pose) => pose !== OWN), breaths = (pose) => BREATH.map((k) => breath(pose, k));
export const SPECS = [...new Set([FIRST, ...ALL, ...breaths(FIRST), ...BLENDS.filter(([, to]) => to !== OWN).flatMap(between), ...ALL.flatMap(breaths), OWN, ...BLENDS.flatMap(between)])];
/** After each the worker rests `REST` times as long as it took, so that a room that opens does not
 *  take a whole core. He sleeps for the first 45 s; by then most poses are there, all bodies after
 *  about eight minutes, and until then he goes from pose to pose with fewer steps. */
export const REST = 17;
/** A worker that fails is started again, `times` times, `after` ms later, for what is missing. */
export const RETRY = { times: 3, after: 30000 };

/** The body of a pose held for `t` seconds: he breathes. */
export const atRest = (pose, t) => breath(pose, BREATH[Math.floor(t / BREATH_S * BREATH.length) % BREATH.length]);
/** The bodies from one pose to a neighbour, both ends left out. */
export function steps(from, to) {
  for (const blend of BLENDS) {
    if (blend[0] === from && blend[1] === to) return between(blend);
    if (blend[1] === from && blend[0] === to) return between(blend).reverse();
  }
  return [];
}
/** The poses to go through, `from` left out: there are few, and no way has a choice. */
export function route(from, to, seen = [from]) {
  if (from === to) return [];
  for (const [a, b] of BLENDS) {
    const next = a === from ? b : b === from ? a : null;
    if (!next || seen.includes(next)) continue;
    const rest = route(next, to, [...seen, next]);
    if (rest) return [next, ...rest];
  }
  return null;
}

/**
 * Starts the worker and calls `keep(spec, head, buf)` for each body as it comes. Whatever
 * goes wrong (no worker, a fault in it, `stall` ms without a word) he keeps what came
 * before, and without a first body that one is made here, once, with `build(spec)`. Then
 * RETRY; after the last try he carries on with what he has.
 * -> {first: promise that he can be shown, stats, failed, stop()}
 */
export function fetchBodies({ keep, build, specs = SPECS, stall = 30000, retry = RETRY, now = () => performance.now(),
  make = () => new Worker(new URL("./bodies_worker.js", import.meta.url), { type: "module" }) }) {
  const from = now(), stats = { first: null, all: null, count: 0, tries: 0, errors: [] }, missing = new Set(specs);
  let worker = null, timer = 0, failed = null, ready;
  const first = new Promise((done) => { ready = done; });
  const stop = () => { clearTimeout(timer); worker?.terminate(); worker = null; };
  const take = (spec, head, buf) => {
    keep(spec, head, buf);
    missing.delete(spec);
    stats.count++;
    if (spec === FIRST && stats.first === null) { stats.first = Math.round(now() - from); ready(); }
  };
  const fail = async (reason) => {
    failed = reason;
    stop();
    const again = stats.tries <= retry.times;
    console.warn("room: the trader's worker:", reason, again ? "- once more later" : `- he keeps ${stats.count} bodies`);
    if (again) timer = setTimeout(start, retry.after);
    if (stats.first !== null) return;
    try { const { head, buf } = await build(FIRST); take(FIRST, head, buf); }
    catch (e) { console.error("room: no trader", e); ready(); }
  };
  const watch = () => { clearTimeout(timer); timer = setTimeout(() => fail("silent"), stall); };
  function start() {
    stats.tries++;
    try {
      const mine = worker = make(), on = (fn) => (e) => { if (worker === mine) fn(e); };
      mine.onerror = on((e) => { fail("error " + (e.message ?? "")); });
      mine.onmessageerror = on(() => { fail("unreadable"); });
      mine.onmessage = on(({ data }) => {
        watch();
        if (data.type === "body") take(data.spec, data.head, data.buf);
        else if (data.type === "done") { stats.all = Math.round(now() - from); stop(); }
        else {
          stats.errors.push(data.spec);
          console.warn("room: a body of the trader", data.spec, data.message);
          if (data.spec === FIRST) fail("no first body");
        }
      });
      watch();
      mine.postMessage({ specs: [...missing], rest: REST });
    } catch (e) { fail("none: " + e.message); }
  }
  start();
  return { first, stats, stop, get failed() { return failed; } };
}
