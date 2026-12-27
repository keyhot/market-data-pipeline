// /world in three.js: what the robot does, and when. Python decides the mood, the size (tier)
// and the meaning of everything; this stages it, so that a viewer without sound sees what it
// is about. puppet.js moves the joints.
//
//   a new guess        thinks in front of that chart, goes closer, points, and the guess is
//                      drawn on it; looks round at us, goes home. For the far chart it stays
//                      at home and does the rest from there
//   a verdict          looks at the chart; where the price went; the stamp; and only then its
//                      own reaction: right, an arm up; wrong, it slumps and looks at the trader
//   waiting            looks at the chart, where the minutes stand, and more often near the end
//   an event, tier 0   a look at the chart of that coin
//             tier 1   the reaction (REACT), then turns to the chart
//             tier 2+  the reaction, goes closer, points; a fall is told with an alarmed face
//   nothing, long      checks the rack, looks out of the window or at its own hand (IDLE)
//
// Rules that hold whatever comes: one thing at a time. A higher tier cuts a lesser event
// short; an equal or lower one waits, one place, some seconds. Guesses and verdicts wait in a
// line of their own, verdicts first; only a tier 3 event cuts a guess (the chart then ends it
// alone) and nothing cuts a verdict. At most one walk to the far chart in WALK_EVERY seconds.
// What is old when it arrives is not acted, nor what is old when the room is drawn again after
// a while without pictures (`back`). Everything ends by MAX_JOB seconds and at home.
import { reactionFor } from "../world/rules.js";
import { tierOf } from "../world/tiers.js";
import { faceOf } from "./robot_faces.js";

export const STAGE = {
  walkEvery: 180,      // s between two walks to the far chart
  far: "chart2",       // that one; the other is three steps away
  waitMax: 6, waitBig: 12,   // s a waiting event stays worth showing; the same at tier 3
  stories: 45,         // s a guess or a verdict waits; then the chart tells it alone
  stale: 480,          // s old on arrival and it is history (an event is dated by its bar)
  maxJob: 40,          // s: nothing lasts longer
  think: 2.6, point: [0, 0, 3, 3.6], look: 2.2, glance: 1.3,
  show: .8, lower: 1.4, // s the arm is up before a guess is drawn; what it takes to be out of the way
  sober: 20,           // s after a wrong guess in which it does not smile
  see: 1.2, reveal: 1.3, after: .5, react: 2.4, pity: 1.8,
  peek: [15, 22, 18],  // s between two looks at a chart that is about to be judged
  check: [48, 70, 57], // s the same, for a guess that has time yet
  idle: [75, 130, 95, 160],  // s of nothing before it does something of its own
};
/** Python's animations (world/reactions.py) on this body: [what it holds, once over it, seconds]. */
export const REACT = {
  jolt: ["start", null, 1.3], hop: ["start", null, 1.2], flicker: ["start", "shake", 1.8], shake: ["stand", "shake", 2.1],
  pulse: ["lean", "nod", 1.8], lean: ["lean", null, 1.8], shrug: ["shrug", null, 1.8], slump: ["slump", null, 2.8],
  cheer: ["raise", null, 2.6], wave: ["wave", "wave", 2.6], sleep: ["nap", null, 4], talk: ["stand", "nod", 1.8],
  pan: ["stand", null, .6], step: ["stand", "nod", 1.8], turn: ["stand", "nod", 1.8], idle: ["stand", null, .3] };
export const IDLE = ["rack", "window", "hand", "trader", "desk"];

/** {tier, mood, animation, symbol} of an event, as Python decided it. */
export function describe(event) {
  const own = event.room?.reaction, { mood, animation } = own?.mood && own?.animation ? own : reactionFor(event);
  const tier = tierOf(event.event_type, event.severity), fell = tier >= 2 && Number(event.payload?.return) < 0;
  return { tier, mood: fell && mood === "startled" ? "alarmed" : mood, animation, symbol: event.symbol ?? null };
}
/** How old an event is, in seconds; 0 if it does not say. */
export function ageOf(event, wall) {
  const then = Date.parse(event.occurred_at);
  return Number.isFinite(then) ? Math.max(0, (wall - then) / 1000) : 0;
}
const weigh = ({ story, tier, idle }) => (idle ? -1 : { guess: 2, verdict: 3 }[story] ?? tier);
/** What happens to `job` while `current` is on and `waiting` waits: "start", "wait" or "drop". */
export function admit(current, waiting, job) {
  if (!current || job.tier > weigh(current)) return "start";
  if (job.tier === 0 || (waiting && waiting.tier > job.tier)) return "drop";
  return "wait";
}

// A step: `enter` once, `during` as long as it lasts, and `done` is asked, not before `least` seconds.
const step = (least, enter, done = () => true, during = () => {}) => ({ least, enter, done, during });
// Between events after a wrong guess; a face that is worried or sad already stays.
const SOBER = "focused", SMILES = new Set(["content", "happy"]);

/**
 * `robot`: a puppet. `chartOf(symbol)`: the name of its chart, or null. `judged(symbol, told)`:
 * the hooks of a verdict (guesses.js). `open()`, `soon()`: coins with a guess, and with one that
 * is about to be judged. `trader`: `glance()`, he looks up. `notify(how, job)`: a scene begins
 * ("start"), has its moment ("moment": the arm is up, the price is drawn on), has been told
 * ("told"), or is over (anything else). `watched()`: a close-up shows it, so it does not walk off.
 */
export function makeLive({ robot, trader, chartOf, judged = () => null, open = () => [], soon = () => [], notify = () => {}, watched = () => false, wall = () => Date.now() }) {
  let now = 0, lastWalk = -Infinity, job = null, waiting = null, stories = [], base = "calm", quiet = 0, idles = 0, looked = 0, looks = 0, sober = -Infinity;
  const there = () => robot.there, mood = (name) => () => robot.mood(name);
  const near = (chart) => chart !== STAGE.far || now - lastWalk >= STAGE.walkEvery;
  // How it feels between events.
  const calm = () => robot.mood(now < sober && SMILES.has(faceOf(base)) ? SOBER : base);
  const free = () => { robot.hold("stand"); robot.pointAt(null); robot.lookAt(null); };

  // ---- the parts scenes are made of
  const face = (chart) => step(.1, () => { robot.turnTo(chart); robot.lookAt(chart); }, there);
  const closer = (chart) => step(.1, () => {
    if (!near(chart)) return;
    if (chart === STAGE.far) lastWalk = now;
    robot.goTo(chart);
    robot.lookAt(chart);
  }, there);
  // From where it stands by that chart, that is: from farther off its arm would hide a screen.
  // Close by it would hide the words at the chart's foot: seen there, it goes down before
  // anything is written.
  const lower = () => { if (watched() && robot.pointing) robot.pointAt(null); };
  const point = (chart, seconds, start = () => {}) => [
    step(.1, () => { robot.turnTo(chart); robot.lookAt(chart); }, there),
    step(.2, () => { if (robot.place === chart) robot.pointAt(chart); }, () => robot.pointing || robot.place !== chart),
    moment(), step(STAGE.show, () => {}), step(0, lower, () => !watched() || job.stepT >= STAGE.lower), step(seconds, start, undefined, lower), step(.1, () => robot.pointAt(null))];
  const us = (seconds = STAGE.glance) => step(seconds, () => { robot.hold("stand"); robot.turnTo(null); robot.lookAt("us"); }, there);
  const moment = () => step(0, () => notify("moment", job)), shown = () => step(0, () => notify("told", job), () => !watched());
  const home = () => step(.1, () => { free(); robot.goTo("home"); }, there);
  const act = (animation, seconds) => {
    const [hold, once, lasts] = REACT[animation] ?? REACT.idle;
    return [step(seconds ?? lasts, () => { robot.hold(hold); if (once) robot.once(once); }), step(.3, () => robot.hold("stand"))];
  };

  function guessSteps({ symbol, draw, mood: feels }) {
    const chart = chartOf(symbol);
    if (!chart) return [step(0, draw)];
    const far = chart === STAGE.far, back = far && robot.place !== "home";
    return [step(.2, mood(feels)), ...(back ? [step(.1, () => robot.goTo("home"), there)] : []), face(chart), step(STAGE.think, () => { robot.mood("weighing"); robot.hold("think"); }),
      step(.3, () => { robot.mood(feels); robot.hold("stand"); robot.lookAt(chart); }),
      ...(far ? [moment(), step(STAGE.show, () => {}), step(STAGE.point[2], draw)] : [closer(chart), ...point(chart, STAGE.point[2], draw)]), us(), shown(), home()];
  }
  function verdictSteps({ symbol, told, reveal, stamp, mood: feels, animation }) {
    const chart = chartOf(symbol), right = told.tone === "good";
    return [step(.2, () => robot.mood(told.mood)), ...(chart ? [step(STAGE.see, () => { robot.turnTo(chart); robot.lookAt(chart); }, there)] : []),
      moment(), step(STAGE.reveal, reveal), step(STAGE.after, () => { stamp(); trader.glance(); }),
      step(.3, () => { robot.mood(feels); robot.turnTo(null); robot.lookAt("us"); }, there),
      ...act(animation, STAGE.react),
      ...(right ? [step(1, () => robot.once("nod"))] : [step(STAGE.pity, () => { robot.hold("low"); robot.lookAt("trader"); }), step(1.6, () => robot.once("shake"))]),
      shown(), home()];
  }
  function eventSteps({ tier, symbol, animation, mood: feels }) {
    const chart = symbol && chartOf(symbol), first = [step(.2, mood(feels))];
    if (chart && tier === 0) return [...first, step(STAGE.look, () => robot.lookAt(chart)), home()];
    const steps = [...first, ...act(animation)];
    if (chart) steps.push(...(tier >= 2 ? [closer(chart), ...point(chart, STAGE.point[tier]), us()] : [face(chart), step(STAGE.look, () => {}), us()]));
    return [...steps, shown(), home()];
  }
  const idleSteps = {
    rack: () => [step(.1, () => { robot.goTo("rack"); robot.lookAt("rack"); }, there), step(.4, () => { robot.turnTo("rack"); }, there), step(2, () => robot.hold("reach")),
      step(1.6, () => robot.once("tap")), step(1.2, () => robot.hold("stand")), home()],
    window: () => [step(.1, () => { robot.turnTo("window"); robot.lookAt("window"); }, there), step(7, () => {}), home()],
    hand: () => [step(3.4, () => robot.hold("hand")), home()],
    trader: () => [step(3, () => { robot.turnTo("trader"); robot.lookAt("trader"); }, there), home()],
    desk: () => [step(.1, () => robot.goTo("desk"), there), step(6, () => { robot.turnTo("window"); robot.lookAt("window"); }, there), home()],
  };

  function begin(next) {
    free();
    job = Object.assign(next, { t: 0, at: 0, stepT: 0, entered: false,
      steps: next.idle ? idleSteps[next.idle]() : (next.story === "guess" ? guessSteps : next.story === "verdict" ? verdictSteps : eventSteps)(next) });
    notify("start", job);
  }
  const patience = (one) => (one.tier >= 3 ? STAGE.waitBig : STAGE.waitMax);
  function finish(how, old = false) {
    const done = job;
    job = null; quiet = 0; looked = now;
    free();
    if (done.told?.tone === "bad" && !old) sober = now + STAGE.sober;
    calm();
    notify(how, done);
    done.late?.(old);                  // whatever of it was not told
    if (stories.length) return begin(stories.shift());
    const next = waiting;
    waiting = null;
    if (next && now - next.queued <= patience(next)) begin(next);
    else if (robot.place !== "home") robot.goTo("home");
  }

  /** A guess to make or a verdict to tell: {story, symbol, mood, tier, late(old), ...}. `late`:
   *  it ends untold; `old`: and is no news any more. */
  function story(next) {
    next.queued = now; next.came = wall();
    if (!job || job.idle) begin(next);
    else {
      const i = next.story === "verdict" ? stories.findIndex((one) => one.story !== "verdict") : -1;
      if (i < 0) stories.push(next); else stories.splice(i, 0, next);
    }
    return true;
  }
  /** An event arrives. -> "start", "wait", "drop", "stale" or "said" (a line, for speech.js). */
  function react(event) {
    if (event.event_type === "commentary_spoken") return "said";
    if (ageOf(event, wall()) > STAGE.stale) return "stale";
    const told = event.event_type === "signal_resolved" && event.symbol ? event.room?.verdict : null, hooks = told && judged(event.symbol, told);
    if (hooks) {
      const waits = job && !job.idle;
      story({ story: "verdict", ...describe(event), event, told, ...hooks });
      return waits ? "wait" : "start";
    }
    const next = { ...describe(event), queued: now, came: wall(), about: event.event_type, event };
    // What the trader does is his own affair; the robot looks over.
    if (String(event.event_type).startsWith("trader_")) {
      if (job || next.tier < 2) return "drop";
      begin({ ...next, tier: 0, idle: "trader" });
      return "start";
    }
    const what = admit(job, waiting, next);
    if (what === "wait") waiting = next;
    if (what === "start") {
      const lost = job;
      if (lost) { notify("cut", lost); lost.late?.(); }
      if (waiting && waiting.tier < next.tier) waiting = null;
      begin(next);
    }
    return what;
  }

  /** Pictures are drawn again after a gap: what came before `since` (ms, wall clock) is over,
   *  untold. -> whether the scene that was on is. */
  function back(since) {
    const old = (one) => Boolean(one) && one.came < since;
    for (const one of stories.filter(old)) { stories.splice(stories.indexOf(one), 1); notify("stale", one); one.late?.(true); }
    if (old(waiting)) { notify("stale", waiting); waiting = null; }
    if (!old(job) || job.idle) return false;
    finish("cut", true);
    return true;
  }

  // Nothing to do: a look at the chart where a guess is open; now and then something of its own.
  function rest(dt) {
    quiet += dt;
    const close = soon().map(chartOf).filter(Boolean), late = close.length > 0, charts = late ? close : open().map(chartOf).filter(Boolean);
    const every = (late ? STAGE.peek : STAGE.check)[looks % 3];
    if (charts.length && now - looked > every) {
      const chart = charts[looks++ % charts.length];
      begin({ tier: 0, idle: "peek", steps: [] });
      job.steps = [step(late ? 2.4 : 1.8, () => robot.lookAt(chart)), step(.2, () => robot.lookAt(null))];
      return;
    }
    if (quiet > STAGE.idle[idles % STAGE.idle.length] && !late) begin({ tier: 0, idle: IDLE[idles++ % IDLE.length] });
  }
  idleSteps.peek = () => [];

  function tick(dt) {
    now += dt;
    for (let i = stories.length - 1; i >= 0; i--) if (now - stories[i].queued > STAGE.stories) { const [old] = stories.splice(i, 1); notify("stale", old); old.late?.(); }
    if (waiting && now - waiting.queued > patience(waiting)) { notify("stale", waiting); waiting = null; }
    if (!job && sober > -Infinity && now >= sober) { sober = -Infinity; calm(); }
    if (!job) { if (robot.there && !watched()) rest(dt); return; }
    job.t += dt;
    if (job.t > STAGE.maxJob) { finish("timeout"); return; }
    const s = job.steps[job.at];
    if (!s) { finish("end"); return; }
    if (!job.entered) { job.entered = true; job.stepT = 0; s.enter(); return; }
    job.stepT += dt;
    s.during();
    if (job.stepT >= s.least && s.done()) { job.at++; job.entered = false; }
  }

  // Where it will show its chart from, for the camera: it may be about to walk there.
  const stand = ({ symbol, story: kind }) => { const chart = symbol && chartOf(symbol); return !chart ? null : kind === "guess" && chart === STAGE.far ? "home" : kind === "verdict" || !near(chart) ? robot.place : chart; };
  return {
    react, story, tick, back, stories, stand,
    /** Python's `room.cast.robot`: how it feels between events, for as long as that lasts. */
    feel(name) { base = name ?? "calm"; robot.carry(base === "dejected" ? "low" : "stand"); if (!job) calm(); },
    get job() { return job; }, get waiting() { return waiting; }, get now() { return now; }, get lastWalk() { return lastWalk; },
    get free() { return !job; },
    /** It stands and shows nobody its back: a good moment to speak. */
    get still() { return robot.there; },
  };
}
