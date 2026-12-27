// /world in three.js: the robot's guesses, one per coin, from the moment one is made
// until everybody has seen how it came out (S24 T33). This decides what is on a coin's
// glass and when a scene is due; live.js plays the scene, screens.js paints.
//
//   a guess reaches the page in `facts.calls` (/world/state, once a minute). One that is
//   there when the page first learns of it is simply there. One that was not there a
//   moment ago, and that Python calls `fresh`, waits for the robot to make it: until its
//   hand begins, the chart says Python's `before` ("Robot is thinking").
//   a verdict reaches it as `event.room.verdict` on the live stream, and nowhere else.
//   Without one nothing is said to be right or wrong; a judged guess then just goes.
//
// The two roads are not in step, so a guess that is due and gone from the facts is kept
// on the glass a while: its verdict is on the way. The robot's record, the screen with the
// last guess and the room's log wait for the same moment, or they would tell the end first.
//
// Time here is drawn time (`tick`). After a while in which nothing was drawn, `back` brings
// every glass up to what Python says now; `came`, by the wall clock, tells what is old then.
// The entries a verdict brings for the log go by that clock too, as Python's answers do.

export const TELL = {
  draw: 1.5,           // s to draw the arrow and the word
  steps: 8,            // pictures that takes
  real: 0.8,           // s to draw where the price really went
  boil: 1.4,           // s between two trembles of the finished drawing
  shown: 24,           // s a verdict stays on the chart
  stamp: 5,            // s of that with the stamp over the candles; then they are back
  least: 14,           // s of that before the next guess may take its place
  entry: 120,          // s a verdict's own entry leads the log; by then an answer has it
  hold: 25,            // s a judged guess waits for its verdict
  patience: 45,        // s a new guess waits for the robot; then it is just drawn
};

const same = (a, b) => Boolean(a && b) && a.made_at === b.made_at;
const at = (when) => Date.parse(when);
const step = (share) => Math.round(share * TELL.steps) / TELL.steps;

// `stage(job)`: asks live.js for a scene. `last`: the item for the last-guess screen.
export function makeGuesses({ symbols, stage = () => false, wall = () => Date.now() }) {
  const fresh = () => ({ seen: undefined, call: null, line: null, latest: null, drawn: 1, drawing: false,
    next: null, asked: false, waited: 0, gone: null, told: null, coming: null, real: 0, telling: false, stamped: false, t: 0, boil: 0, heard: 0, came: 0 });
  const coins = new Map(symbols.map((symbol) => [symbol, fresh()]));
  const stray = new Set();             // verdicts on their way for coins without a chart
  let clock = 0, dirty = true, last = null, newest = null, log = null, newestLog = null, record = null, newestRecord = null, told = [], answered = -Infinity;

  const show = (c, { call, line }, drawn = 1) => { Object.assign(c, { call, line, drawn, drawing: false, gone: null }); dirty = true; };

  // Nothing holds this coin's glass any more: what Python says now goes on it.
  function settle(c) {
    const { call, line } = c.latest ?? { call: null, line: null }, first = c.seen === undefined;
    const due = same(c.next?.call, call);                 // the robot has still to make this one
    Object.assign(c, { told: null, coming: null, telling: false, stamped: false, real: 0, t: 0, next: null });
    if (call && !first && call.fresh && (due || call.made_at !== c.seen)) {
      c.next = c.latest; c.asked = false; c.waited = 0; c.came = c.heard;
      show(c, { call: null, line: call.before ?? null });
    } else show(c, { call, line });
    c.seen = call?.made_at ?? null;
  }

  // A new answer of /world/state.
  function update(facts) {
    answered = wall();
    for (const [symbol, c] of coins) {
      const known = facts?.calls && Object.hasOwn(facts.calls, symbol);
      const call = (known && facts.calls[symbol]) || null, line = facts?.call_lines?.[symbol] ?? null;
      if (!known) {                    // nobody could look: that says nothing about the guess
        if (!c.told && !c.coming && !c.next) show(c, { call: null, line });
        continue;
      }
      if (!same(c.latest?.call, call)) c.heard = answered;
      c.latest = { call, line };
      if (c.told || c.coming) continue;                     // after the verdict
      if (c.next) { if (same(c.next.call, call)) c.next = c.latest; else settle(c); continue; }
      if (same(c.call, call)) { c.line = line; c.call = call; c.gone = null; dirty = true; continue; }
      if (c.call && (c.call.soon || c.call.status === "due")) { if (c.gone === null) { c.gone = 0; c.came = answered; } }    // its verdict is on the way
      else settle(c);
    }
    newest = facts?.boards?.last_verdict ?? null; newestLog = facts?.panels?.log ?? null; newestRecord = facts?.panels?.record ?? null;
    if (!held()) catchUp();
    dirty = true;
  }
  const catchUp = () => { last = newest; log = newestLog; record = newestRecord; };

  const held = () => stray.size > 0 || [...coins.values()].some((c) => c.gone !== null || (c.coming && !c.stamped));

  // The end is out: the last-guess screen and the log say it with the stamp. The log takes
  // the entry that came with the verdict until an answer of Python's has the same one.
  function publish(verdict) {
    if (!held()) catchUp();
    last = verdict.board ?? last;
    if (verdict.log) told = [{ entry: verdict.log, at: wall() }, ...told];
    dirty = true;
  }
  const diary = () => {
    told = told.filter(({ at: since }) => wall() - since < TELL.entry * 1000);
    const more = told.map(({ entry }) => entry).filter(({ key }) => !log?.lines?.some((one) => one.key === key));
    return more.length && log ? { title: log.title, lines: [...more, ...(log.lines ?? [])] } : log;
  };

  // The robot's hand begins. Harmless when it is asked twice.
  function draw(c, next) {
    if (!next || c.next !== next && !same(c.next?.call, next.call)) return;
    show(c, c.next, 0);
    c.drawing = true; c.next = null;
  }

  // `event.room.verdict`. -> the scene's hooks, for live.js.
  function verdict(symbol, told) {
    const c = coins.get(symbol);
    if (!c) {
      stray.add(told);
      const stamp = () => { if (stray.delete(told)) publish(told); };   // it holds the log until then
      return { reveal() {}, stamp, late: stamp };
    }
    if (c.told) settle(c);
    c.coming = told; c.gone = null; c.came = wall();
    // What is on the glass may already be the guess after it, or nothing at all.
    if (!c.call || at(c.call.judge_at) !== at(told.judged_at)) c.call = { direction: told.direction, mark: null, judge_at: told.judged_at };
    c.line = told.line ?? c.line;                       // "verdict coming", till it is told
    c.drawn = 1; c.drawing = false; dirty = true;
    const reveal = () => { if (c.coming === told && !c.told) { c.told = told; c.telling = true; c.real = 0; dirty = true; } };
    const stamp = () => {
      if (c.coming !== told || c.stamped) return;
      reveal();
      Object.assign(c, { stamped: true, real: 1, telling: false, t: 0 });
      publish(told);
    };
    return { reveal, stamp, late: stamp };
  }

  // The judged guess may still stand in an answer that was asked for before.
  const judged = (c, by) => { const call = c.latest?.call; return Boolean(call) && at(call.judge_at) === at(by.judged_at); };

  // Something is drawn again after a gap. What came before `since` (ms, wall clock) is told
  // no more: its glass shows what Python says now, and so do the log and the record.
  function back(since) {
    const untold = [];                 // [when it came, the verdict]
    for (const c of coins.values()) {
      if (c.came >= since) continue;
      if (c.coming) {
        if (!c.stamped && c.came > answered) untold.push([c.came, c.coming]);     // no answer has it yet
        if (judged(c, c.coming)) c.latest = { call: null, line: null };
        settle(c);
      } else if (c.gone !== null) settle(c);
      if (c.next && c.came < since) { const { next } = c; c.next = null; show(c, next); }
      if (c.drawing) Object.assign(c, { drawn: 1, drawing: false });
    }
    if (!held()) catchUp();
    else if ([...coins.values()].every((c) => c.gone === null)) {
      // Somebody's end is still to be told: the log is right but for that.
      const secret = [...stray, ...[...coins.values()].filter((c) => c.coming && !c.stamped).map((c) => c.coming)].map((one) => one.log?.key);
      log = newestLog && { ...newestLog, lines: (newestLog.lines ?? []).filter(({ key }) => !key || !secret.includes(key)) };
    }
    for (const [, one] of untold.sort(([a], [b]) => a - b)) publish(one);
    dirty = true;
  }

  // -> whether something on a glass has changed.
  function tick(dt) {
    clock += dt;
    const beat = Math.floor(clock / TELL.boil) % 2;
    for (const [symbol, c] of coins) {
      if (c.call && c.boil !== beat) { c.boil = beat; dirty = true; }
      if (c.drawing) {
        const before = step(c.drawn);
        c.drawn = Math.min(1, c.drawn + dt / TELL.draw);
        if (c.drawn === 1) c.drawing = false;
        dirty ||= step(c.drawn) !== before;
      }
      if (c.telling && c.real < 1) {
        const before = step(c.real);
        c.real = Math.min(1, c.real + dt / TELL.real);
        dirty ||= step(c.real) !== before;
      }
      if (c.stamped) {
        const wore = c.t >= TELL.stamp;
        c.t += dt;
        dirty ||= wore !== c.t >= TELL.stamp;
        const { call } = c.latest ?? {}, old = judged(c, c.told);
        if (old ? c.t > TELL.shown * 5 : c.t > (call ? TELL.least : TELL.shown)) { if (old) c.latest = { call: null, line: null }; settle(c); }
      }
      if (c.gone !== null && (c.gone += dt) > TELL.hold) { settle(c); if (!held()) catchUp(); }
      if (c.next && !c.coming) {
        const { next } = c, begin = () => draw(c, next);
        c.waited += dt;
        if (!c.asked) c.asked = stage({ story: "guess", symbol, mood: next.call.mood, tier: 0, draw: begin, late: begin });
        if (c.waited > TELL.patience) begin();
      }
    }
    const changed = dirty;
    dirty = false;
    return changed;
  }

  // `facts` as the room may show them now. Once they are `over` (fresh.js) nothing told
  // before is put back into them: this memory is no newer than they are.
  function faced(facts) {
    if (!facts || facts.over) return facts;
    const calls = { ...facts.calls }, call_lines = { ...facts.call_lines };
    for (const [symbol, c] of coins) {
      if (facts.calls && symbol in facts.calls) calls[symbol] = c.call;
      else if (c.call) calls[symbol] = c.call;
      if (c.line) call_lines[symbol] = c.line;
    }
    return { ...facts, calls, call_lines, panels: facts.panels && { ...facts.panels, record, log: diary() }, boards: facts.boards && { ...facts.boards, last_verdict: last } };
  }
  // `asks`: the robot is about to make one, and the line under the chart says so.
  const marks = () => Object.fromEntries([...coins].filter(([, c]) => c.call || c.next).map(([symbol, c]) =>
    [symbol, !c.call ? { asks: true } : { drawn: step(c.drawn), boil: c.boil, call: c.call, told: c.told, real: step(c.real), stamped: c.stamped, stamp: c.stamped && c.t < TELL.stamp }]));

  return {
    update, verdict, tick, back, faced, marks, coins,
    /** A verdict stands on that coin's glass. */
    telling: (symbol) => Boolean(coins.get(symbol)?.stamped),
    // Coins with a guess on the glass that is still open.
    open: () => [...coins].filter(([, c]) => c.call && !c.told && !c.drawing).map(([symbol]) => symbol),
    // A coin whose guess is about to be judged, for the robot to keep an eye on.
    soon: () => [...coins].filter(([, c]) => c.call && !c.told && !c.drawing && (c.call.soon || c.call.status === "due")).map(([symbol]) => symbol),
  };
}
