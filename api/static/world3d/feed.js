// /world in three.js: what is true, for the screens that can show it. Python's facts and the
// stored one-minute bars become the `data` screens.js draws: the line for newcomers, the
// coins' two charts, and the seven smaller screens, which Python words ready to be drawn
// (`facts.panels`, world/screens.py). A screen without data is off.
import { askData } from "./ask.js";
import { SCREENS, money } from "./screens.js";

export const BARS_POLL_MS = 20000;
export const CHARTS = ["chart1", "chart2"];
const PANELS = SCREENS.filter((name) => name !== "sign" && !CHARTS.includes(name));
const MINUTE = 60000, CANDLE = 5 * MINUTE;
const AHEAD = 20;                      // pixels free for a guess: a quarter of an hour, and a little
const LATE = 5 * MINUTE;               // newest bar older than this: the chart is history

// A price is a number above 0. A bar with anything else is a fault in the data, not a crash.
const sound = ({ open, high, low, close }) => [open, high, low, close].every((price) => Number.isFinite(price) && price > 0);

/** One-minute bars -> five-minute candles by the clock, a hole left a hole. */
export function candlesOf(bars) {
  const by = new Map();
  for (const { timestamp, open, high, low, close, volume } of bars.filter(sound)) {
    const slot = Math.floor(Date.parse(timestamp) / CANDLE);
    if (!Number.isFinite(slot)) continue;
    const c = by.get(slot);
    if (!c) by.set(slot, { slot, o: open, h: high, l: low, c: close, v: volume || 0 });
    else Object.assign(c, { h: Math.max(c.h, high), l: Math.min(c.l, low), c: close, v: c.v + (volume || 0) });
  }
  const all = [...by.values()].sort((a, b) => a.slot - b.slot), most = Math.max(...all.map((c) => c.v)) || 1;
  return all.map((c) => ({ ...c, v: c.v / most }));
}

/** The robot's open guess on the candles' own scale. `at` is null when no bar tells the price it was made at. */
export function guessOf(call, bars) {
  const from = Date.parse(call?.made_at), to = Date.parse(call?.judge_at);
  if (!["up", "down"].includes(call?.direction) || !(to > from)) return null;
  const made = bars.findLast((bar) => Date.parse(bar.timestamp) <= from);
  const near = made && from - Date.parse(made.timestamp) < CANDLE;
  return { up: call.direction === "up", at: near ? made.close : null, from: from / CANDLE, to: to / CANDLE };
}

const nameOf = (title) => title && title[0] + title.slice(1).toLowerCase();
// The ways to say a line under a chart, best first: [what stands out, the rest].
const words = ({ value, mid, short, detail, brief }) => [[value, detail], [mid, detail], [value, brief], [mid, brief], [short, detail], [short, brief], [null, value], [null, short]]
  .filter(([lead, rest]) => (lead === null ? rest : rest && lead));

/** `facts` as they may be shown now, the coin's `mark` (guesses.js), its bars and its `headline` (news.js), if there is one -> a chart's data. */
export function chartData(symbol, facts, mark, stored, now, headline = null) {
  const bars = stored.filter(sound);
  const { screens, tubes, calls, call_lines: lines } = facts ?? {}, price = screens?.[symbol];
  const candles = candlesOf(bars), last = bars.at(-1), late = !last || now - Date.parse(last.timestamp) > LATE;
  const told = mark?.stamped ? mark.told : null, call = told ? null : calls?.[symbol], old = Boolean(price?.old) || (candles.length > 0 && late);
  // A verdict comes first, then the words of a top alert, an open guess, and that the price is old.
  const line = told ?? (!call && price?.old ? price.old : lines?.[symbol]);
  const newest = candles.at(-1)?.slot;
  // Under an old chart stands what Python says about its last price, and no time of ours.
  const times = !candles.length ? [] : old ? [[newest, price?.old?.detail]].filter(([, when]) => when)
    : [[newest - 6, "30 min ago"], [newest - 18, "90 min ago"]];
  return {
    pair: symbol.replace(/USDT?$/, "") + "/USD", title: nameOf(price?.title ?? tubes?.[symbol]?.title), note: candles.length ? "1 bar = 5 min" : null,
    // The last candle's own price, so the glass never shows two; without one, Python's.
    price: candles.length ? money(last.close) : price?.value ?? null,
    candles, ahead: AHEAD, old, guess: call && candles.length && !old ? guessOf(call, bars) : null,
    times,
    // How the last guess came out: its place on the chart in the verdict's colour.
    judged: told && candles.length && !old ? guessOf(mark.call, bars) : null,
    verdict: told && { good: told.tone === "good", word: told.mark, stamp: mark.stamp },
    alert: Boolean(headline) && !told,
    said: !told && headline ? [[headline.text, null], [null, headline.text]] : line ? words(line) : null, tone: told?.tone ?? headline?.tone ?? null };
}

/** `changed(name)`: this screen has something else to say. */
export function makeFeed({ symbols, sign, changed, now = () => Date.now() }) {
  const shown = symbols.slice(0, CHARTS.length), bars = new Map(shown.map((symbol) => [symbol, []]));
  const data = Object.fromEntries(SCREENS.map((name) => [name, null])), was = {};
  let facts = null, marks = {}, news = {};
  if (symbols.length > shown.length) console.warn("room: no screen for", symbols.slice(shown.length).join(", "));
  const put = (name, value) => {
    const text = JSON.stringify(value);
    if (text === was[name]) return;
    was[name] = text;
    data[name] = value;
    changed(name);
  };
  const charts = () => shown.forEach((symbol, i) => put(CHARTS[i], chartData(symbol, facts, marks[symbol], bars.get(symbol), now(), news[symbol])));
  put("sign", sign);
  charts();
  return {
    data,
    // Every screen's data at once, for the lab's still.
    all(given) { for (const name of SCREENS) put(name, given[name] ?? null); },
    tell(told, marked = {}, headlines = {}) {
      facts = told; marks = marked; news = headlines; charts();
      for (const name of PANELS) put(name, facts?.panels?.[name] ?? null);
    },
    // One short fetch per chart, never a second EventSource (KI-013). A reply is read to
    // the end on every path (KI-118). A bad one leaves the candles that are there: they
    // carry their own times, and turn grey when the newest is LATE.
    async poll() {
      for (const symbol of shown) {
        let got = null;
        try {
          const data = await askData(`/bars/${symbol}?interval=1m&limit=120`);
          got = data && (data.bars ?? []);
        } catch (e) { /* the candles' own age says it */ }
        if (got) bars.set(symbol, got);
        charts();
      }
    },
  };
}
