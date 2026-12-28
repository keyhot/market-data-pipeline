// /charts for the stream in the look of the 3D room. The candles, the guess and every word of
// it are drawn by the room's own code; here is only what a page of its own needs on top.
import { askData } from "../world3d/ask.js";
import { candlesOf, chartData } from "../world3d/feed.js";
import { paintWide } from "../world3d/screens.js";
import { WARM_UP, macdOf } from "./macd.js";
import { cord, hub, makePage, monitor, run, wall } from "./wall.js";

const POLL_MS = 15000;
const MINUTE = 60000, CANDLE = 5 * MINUTE;
const HISTORY = 1000, NEWEST = 30;         // bars asked for: at first and after a hole, and later
const FACTS_KEEP_MS = 150000;              // as in the room: older words than this are taken off
const HOUR = 12;                           // candles

const EDGE = 3, GAP = 16;

/** Where `n` screens hang on a wall of W by H: under each other, from three on in two columns. */
export function places(n, W, H) {
  const columns = n > 2 ? 2 : 1, rows = Math.ceil(n / columns), side = columns > 1 ? 4 : 10;
  const w = Math.floor((W - side * 2 - GAP * (columns - 1)) / columns), h = Math.floor((H - EDGE * 2 - GAP * (rows - 1)) / rows);
  return Array.from({ length: n }, (_, i) => [side + (i % columns) * (w + GAP), EDGE + Math.floor(i / columns) * (h + GAP), w, h]);
}

/** Stored bars and an answer's -> all of them by time, or null when bars are missing between the two. */
export function joined(stored, fresh) {
  if (!stored.length || !fresh.length) return stored.length ? stored : fresh;
  const from = Date.parse(fresh[0].timestamp);
  if (Date.parse(stored.at(-1).timestamp) < from - MINUTE) return null;
  return [...stored.filter((bar) => Date.parse(bar.timestamp) < from), ...fresh].slice(-HISTORY);
}

/** One coin's data for paintWide. `record`: the answer of /signals. */
export function wideData(symbol, facts, bars, record, now, room) {
  // Volumes are drawn against the largest one in view, so the older bars stay out of it.
  const all = candlesOf(bars), first = all.length ? all.at(-1).slot - room : 0;
  const data = chartData(symbol, facts, null, bars.filter((bar) => Date.parse(bar.timestamp) >= first * CANDLE), now);
  const newest = data.candles.at(-1)?.slot, { wins, resolved } = record?.accuracy ?? {};
  if (newest && !data.old) data.times = Array.from({ length: Math.floor(room / HOUR) }, (_, i) => [newest - (i + 1) * HOUR, `${i + 1} h ago`]);
  return { ...data, macd: macdOf(all), tally: resolved > 0 ? [wins, resolved] : null,
    past: (record?.signals ?? []).filter(({ outcome }) => outcome === "win" || outcome === "loss")
      .map(({ signal_timestamp: at, direction, outcome }) => ({ at: Date.parse(at) / CANDLE, up: direction === "up", good: outcome === "win" })) };
}

// The wall, and between two screens the cords and the box they run into.
function behind(s, n) {
  wall(s);
  const [a, b] = places(n, s.width, s.height), W = s.width, H = s.height;
  cord(s, [2, 0, 10, H * .28, -4, H * .62, 4, H], "k3", "t5");
  cord(s, [W - 4, 0, W - 10, H * .37, W + 2, H * .66, W - 6, H], "k3", "k6");
  if (n !== 2) return;
  const y = a[1] + a[3], mid = (y + b[1]) >> 1, x = Math.round(W * .41);
  cord(s, [30, y - 3, 24, mid + 9, x - 76, mid - 15, x, mid], "k3", "k6");
  cord(s, [70, y - 3, 90, mid + 15, x - 46, mid + 7, x + 2, mid + 2], "t3", "t5");
  cord(s, [x + 66, mid, x + 124, mid - 11, x + 134, mid + 15, x + 176, mid + 10], "k3", "k6");
  cord(s, [x + 66, mid + 2, x + 134, mid + 13, x + 204, mid - 11, x + 244, mid + 11], "w4", "w6");
  hub(s, x, mid - 7);
}

export function boot({ symbols }, canvas) {
  const bars = Object.fromEntries(symbols.map((s) => [s, []])), records = {};
  let facts = null, heard = -Infinity, none = "waiting for prices";
  const page = makePage(canvas, (s) => behind(s, symbols.length), (s) => {
    const now = Date.now(), known = now - heard < FACTS_KEEP_MS ? facts : null;
    places(symbols.length, s.width, s.height).forEach((box, i) => {
      const symbol = symbols[i], room = Math.floor(box[2] / 6) - 8;
      monitor(s, box, (panel) => paintWide(s, { ...wideData(symbol, known, bars[symbol], records[symbol], now, room), none }, panel), i === symbols.length - 1);
    });
  });
  // An answer that does not come leaves what is there: the candles carry their own times.
  const get = (url) => askData(url).catch(() => null);
  async function poll() {
    const world = await get("/world/state?room=1");
    if (world?.room?.facts) { facts = world.room.facts; heard = Date.now(); }
    for (const symbol of symbols) {
      const url = (limit) => `/bars/${symbol}?interval=1m&limit=${limit}`;
      const fresh = (await get(url(bars[symbol].length ? NEWEST : HISTORY)))?.bars ?? [];
      bars[symbol] = joined(bars[symbol], fresh) ?? (await get(url(HISTORY)))?.bars ?? bars[symbol];
      records[symbol] = (await get(`/signals/${symbol}?interval=1m&limit=200`)) ?? records[symbol];
    }
    none = "no prices right now, trying again";      // only read where there is no candle
    page.draw();
  }
  page.draw();
  window.addEventListener("resize", () => page.draw());
  return run(poll, POLL_MS);
}
