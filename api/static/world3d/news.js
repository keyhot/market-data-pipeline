// /world in three.js: a top alert in words, and when to ask Python for its log. Time and
// events go in; nothing here knows a clock or invents a sentence.
//
//   `event.room.headline` ("Bitcoin dropped 5.0%"), which Python sends with an event of the
//   highest tier, stands in the foot line of that coin's chart for a while, in place of the
//   guess's words. While a verdict stands there the headline waits; a verdict that comes
//   later takes the line. A judged guess is no headline: what came out is its verdict's
//   affair (guesses.js).
export const NEWS = {
  shown: 20,           // s a headline stays
  wait: 30,            // s it waits for a verdict to be read; then it is no news any more
  ask: 5,              // s between two questions for the facts because of an event
};

/** {text, tone: "good", "bad" or null} of an event, or null: which way it went is in its own numbers. */
export function headlineOf(event) {
  const text = event?.room?.headline, { return: moved, direction } = event?.payload ?? {};
  if (!text || !event.symbol || event.event_type === "signal_resolved") return null;
  const way = Number(moved) || { up: 1, down: -1 }[direction] || 0;
  return { text, tone: way > 0 ? "good" : way < 0 ? "bad" : null };
}

/** `ask()`: get the facts now. `taken(symbol)`: a verdict stands on that coin's chart. */
export function makeNews({ ask = () => {}, taken = () => false, wall = () => Date.now() } = {}) {
  const coins = new Map();             // symbol -> {headline, t, on}
  let since = Infinity, wanted = false;
  return {
    /** The facts have been asked for, by whomever. */
    asked() { since = 0; wanted = false; },
    /** Something has happened that the log will have: ask at once, or as soon as that is allowed. */
    want() { wanted = true; },
    /** A live event. -> whether it brought a headline. */
    tell(event) {
      const headline = headlineOf(event);
      if (headline) coins.set(event.symbol, { headline, t: 0, on: false, came: wall() });
      return Boolean(headline);
    },
    /** Pictures are drawn again after a gap: a headline from before `since` (ms, wall clock) is no news. */
    back(since) { for (const [symbol, one] of coins) if (one.came < since) coins.delete(symbol); },
    /** -> whether a foot line has something else to say. */
    tick(dt) {
      since += dt;
      if (wanted && since >= NEWS.ask) { this.asked(); ask(); }
      let changed = false;
      for (const [symbol, one] of coins) {
        const busy = taken(symbol), was = one.on;
        one.t += dt;
        if (busy && one.on || one.t > (one.on ? NEWS.shown : NEWS.wait)) coins.delete(symbol);
        else if (!busy && !one.on) Object.assign(one, { on: true, t: 0 });
        changed ||= was !== (coins.has(symbol) && one.on);
      }
      return changed;
    },
    /** {symbol: headline} of those that are to be seen now. */
    get now() { return Object.fromEntries([...coins].filter(([, one]) => one.on).map(([symbol, one]) => [symbol, one.headline])); },
  };
}
