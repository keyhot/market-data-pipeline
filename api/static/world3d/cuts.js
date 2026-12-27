// /world in three.js: which camera is on the screen. What happens and time go in, the name of
// a view comes out (cameras.js); nothing here knows a clock, chance or a pixel.
//
//   a verdict            cut when the price is drawn on, so the stamp and what the robot makes
//                        of it are seen close by
//   an event, tier 2, 3  cut when its arm is up
//   a new guess          the same, but only now and then
//   nothing, for long    a calm look at the trader, rarely
//
// Always hard cuts, and the whole room is home: a close-up lasts 5 to 9 seconds, ends when the
// story has been told, and between two of them are 90 seconds, or 4 before one of tier 3. The
// whole room keeps at least 85 % of any hour. A cut waits a moment for its camera, for a
// bubble that could not be read there, for a robot that walks; then the moment has passed.

export const CUT = {
  least: 5, most: 9, calmFor: 7,       // s a close-up lasts; a look at the trader
  gap: 90, bigGap: 4,                  // s of the whole room before the next; the same for tier 3
  first: 20,                           // s after the page has opened
  wait: 1.5, bigWait: 3,               // s a cut may come late
  guess: 600, calm: 1500,              // s between two guesses shown; of nothing shown before a calm look
  hour: 3600, share: .14,              // of any hour, at the most
};
// By chart and where the robot stands: from elsewhere it would be in the way, or not there.
// Its place before Ethereum's chart is so near that nothing but its back would be seen.
const VIEWS = { chart1: { home: "btc", chart1: "btc" }, chart2: { home: "eth" } };
/** The view that shows `chart` with the robot at `place`, or null. */
export const viewFor = (chart, place) => VIEWS[chart]?.[place] ?? null;

export function makeCuts({ on = true } = {}) {
  let now = 0, view = "wide", since = 0, ended = -Infinity, until = 0, told = false, shown = 0, wanted = null, next = null, lastGuess = -Infinity, spans = [];

  // How much of the hour that ends when this one would has been close-ups.
  function spent() {
    const from = now + CUT.most - CUT.hour;
    spans = spans.filter(([, b]) => b > from);
    return spans.reduce((sum, [a, b]) => sum + b - Math.max(a, from), 0);
  }
  const big = ({ kind, tier }) => kind === "event" && tier >= 3;
  const worth = ({ kind, tier }) => kind === "verdict" || kind === "calm" || (kind === "event" ? tier >= 2 : kind === "guess" && now - lastGuess >= CUT.guess);
  const allowed = (what) => on && now >= CUT.first && worth(what) && now - ended >= (big(what) ? CUT.bigGap : CUT.gap) && spent() + CUT.most <= CUT.share * CUT.hour;

  function start({ kind, name }) {
    shown++;
    view = name; since = now; told = false; wanted = next = null;
    until = kind === "calm" ? CUT.calmFor : CUT.most;
    if (kind === "guess") lastGuess = now;
  }
  function leave() {
    spans.push([since, now]);
    view = "wide"; ended = now; wanted = next = null;
  }

  return {
    /** A story begins that will have its moment: {kind, tier, chart, place: where the robot will stand}. */
    coming(what) { if (view === "wide" && allowed(what)) next = viewFor(what.chart, what.place); },
    /** This is it. */
    moment(what) {
      const name = viewFor(what.chart, what.place);
      if (view !== "wide" || !name || !worth(what)) return;
      wanted = { ...what, name, by: now + (big(what) ? CUT.bigWait : CUT.wait) };
      next = name;
    },
    /** The story has been told, or has been cut short. */
    over() { told = true; wanted = null; if (view === "wide") next = null; },
    /** Every camera but the whole room's is gone. */
    lost() { if (view !== "wide") leave(); wanted = next = null; },
    /**
     * `ready(name)`: that view can be drawn now; `clear(name)`: whoever speaks can be read in
     * it; `still`: the robot does not walk; `quiet`: nothing goes on. -> the view to show
     */
    tick(dt, { ready, clear, still, quiet }) {
      now += dt;
      const free = (name) => still && ready(name) && clear(name);
      if (view !== "wide") {
        const t = now - since;
        if (t >= CUT.most || (t >= CUT.least && (told || t >= until) && free("wide"))) leave();
        return view;
      }
      if (!wanted && quiet && now - Math.max(ended, 0) >= CUT.calm && allowed({ kind: "calm" })) {
        wanted = { kind: "calm", name: next = "trader", by: now + CUT.bigWait };
      }
      if (wanted && now > wanted.by) wanted = next = null;
      if (wanted && allowed(wanted) && free(wanted.name)) start(wanted);
      return view;
    },
    get view() { return view; },
    /** How many there have been. */
    get shown() { return shown; },
    /** The view that may be needed soon: time to write its screens. */
    get next() { return next; },
  };
}
