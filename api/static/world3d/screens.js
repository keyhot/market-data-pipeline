// /world in three.js: what each screen looks like, given what it has to say. Here is only
// drawing: a number that is not in `data` is not on the screen, a screen without data is
// off, and one with `quiet` words has a title and those. What is true right now is feed.js's
// affair, and the words of the seven smaller screens are Python's (world/screens.py).
//
// The two charts lead, then the robot's record and the trader; the rest is quieter. The
// smallest letters ("tiny") are for axes, times and side notes, or a word too long for others.
//
// To add a screen: hang its frame (panels.js), draw it in DRAW here, give it data in feed.js.
import { Sheet } from "./sheet.js";
import { panels } from "./glasses.js";

// Digits behind the point: a price above 0 never reads as 0, however cheap the coin.
const digitsOf = (n) => (n >= 10000 ? 0 : n >= 1000 ? 1 : n >= 1 ? 2 : n > 0 ? Math.min(100, Math.max(4, 2 - Math.floor(Math.log10(n)))) : 4);
/** 97412 -> "97,412"; cheaper things keep some digits behind the point. */
export function money(n, digits = digitsOf(n)) {
  const [whole, rest] = n.toFixed(digits).split(".");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (rest ? "." + rest : "");
}

const SLOT = 6;                      // pixels a candle takes, its gap included

// 1, 2 or 5 times a power of ten: about six lines for this span.
export function niceStep(span) {
  const rough = span / 6, power = 10 ** Math.floor(Math.log10(rough));
  return [1, 2, 5, 10].find((k) => k * power >= rough) * power;
}

/**
 * Candles with their prices, volumes and times, and the robot's guess ahead of them.
 * `candles`: [{slot, o, h, l, c, v (0 to 1)}], slots counted from any start. `ahead`:
 * pixels kept free for the guess. `times`: [[slot, words]]. `guess`: {up, at (price, or null), from, to (slots)};
 * `judged`: the same, once it is known how it came out, and `verdict`: {good, word, stamp}.
 * `old`: nobody knows whether it still stands so; everything loses its colour.
 * Only on the wide charts (static/pixel): `past`: [{at (slot), up, good}], the judged guesses;
 * `macd`: [{slot, line, signal, gap}], a pane of its own under the volumes.
 */
function chart(s, { candles, ahead, step, times = [], guess = null, judged = null, verdict = null, old = false, past = [], macd = null }, foot = 14) {
  if (!candles.length) return;
  const pane = macd ? Math.max(18, Math.round(s.h * .15)) : 0, below = pane ? pane + 4 : 0;
  const top = 20, under = 7, high = Math.round(s.h * .11), bottom = s.h - foot - under - high - 4 - below, base = bottom + high + below;
  const prices = candles.flatMap((c) => [c.h, c.l]), lo0 = Math.min(...prices), hi0 = Math.max(...prices);
  const pad = (hi0 - lo0 || hi0 * .001) * .04, lo = lo0 - pad, hi = hi0 + pad * (guess ? 1.5 : 1);
  const by = step ?? niceStep(hi - lo), digits = Math.max(0, -Math.floor(Math.log10(by) + 1e-9));
  const last = candles.at(-1).c, label = (p) => money(p, digits), axis = Math.max(label(hi).length, label(last).length) * s.width("0", "tiny") + 5;
  const left = 5, wide = s.w - axis - left - 2, tall = bottom - top;
  // The newest that fit; the slot of the first one stands at the left.
  const slots = Math.floor((wide - 2 - ahead) / SLOT), first = Math.max(candles[0].slot, candles.at(-1).slot + 1 - slots);
  const shown = candles.filter((c) => c.slot >= first);
  const X = (slot) => left + 1 + Math.round((slot - first) * SLOT), Y = (p) => Math.round((top + (hi - p) / (hi - lo) * tall) * s.k) / s.k;
  const inside = (x) => x > left && x < left + wide;
  let lastLabel = -99;
  for (let p = Math.ceil(lo / by) * by; p < hi; p += by) {
    const y = Y(p);
    s.line(left, y, wide, "k3");
    if (Math.abs(y - Y(last)) > 7 && Math.abs(y - lastLabel) > 7) {
      lastLabel = y;
      s.text(s.w - 3, y + 2, label(p), "tiny", "c1", "r");
    }
  }
  s.upright(left + wide + 1, top - 3, base + 6 - top, "k4");
  s.line(left, bottom + 2, wide, "k4");
  for (const [slot, words] of times) if (X(slot) + 3 - (s.width(words, "tiny") >> 1) >= 2) {
    s.upright(X(slot) + 2, top, base + 3 - top, "k3", 1);
    s.text(X(slot) + 3, base + 10, words, "tiny", "k7", "c");
  }
  for (const c of shown) {
    const up = c.c >= c.o, [body, wick, volume] = old ? ["k6", "k5", "k4"] : up ? ["t6", "t5", "t4"] : ["r5", "r3", "r3"];
    const x = X(c.slot);
    const from = Y(Math.max(c.o, c.c)), to = Y(Math.min(c.o, c.c)), a = Y(c.h), b = Y(c.l), v = Math.max(1, Math.round(c.v * high));
    s.bar(x + 2, a, 1, b - a, wick);
    s.bar(x, from, 5, to - from, body, 2);
    s.bar(x, -v, 5, v, volume, 2, bottom + 3 + high);
  }
  s.line(left, Y(last), wide, old ? "k5" : "t5", 1);
  s.rect(s.w - axis, Y(last) - 4, axis - 1, 8, old ? "k6" : "t6");
  s.text(s.w - 3, Y(last) + 2, label(last), "tiny", "k0", "r");
  // Whether a box has no candle behind it, wicks included.
  const clear = (x0, y0, x1, y1) => shown.every((c) => X(c.slot) > x1 || X(c.slot) + 5 <= x0 || Y(c.l) < y0 || Y(c.h) > y1);
  const place = { X, Y, top, tall, inside, first, last, left, wide, clear, words: !verdict?.stamp };
  if (macd) drawMacd(s, macd.filter((m) => m.slot >= first), place, bottom + high + 4, pane, old);
  for (const one of past) drawPast(s, one, shown.find((c) => c.slot === Math.floor(one.at)), place);
  if (guess) drawGuess(s, guess, place, ["w6", "w7", "w8"]);
  if (judged) drawGuess(s, judged, place, verdict.good ? ["t5", "t6", "t7"] : ["r3", "r5", "r6"]);
  if (verdict?.stamp) drawStamp(s, verdict, left + (wide >> 1), top + (tall >> 1));
}

// A small arrow head at the candle a guess was made on: which way, and how it came out.
const ARROW = 4;
function arrowHead(s, x, y, way, ink) {
  for (let i = 0; i < ARROW; i++) s.bar(x - i, y + i * way, i * 2 + 1, 1, ink, i);
}
function drawPast(s, { up, good }, candle, { X, Y, top, tall }) {
  if (!candle) return;
  // Under the candle and pointing up, or over it and pointing down.
  const y = up ? Math.min(top + tall - ARROW, Y(candle.l) + 3) : Math.max(top + ARROW - 3, Y(candle.h) - 3);
  arrowHead(s, X(candle.slot) + 2, y, up ? 1 : -1, good ? "t7" : "r6");
}

// The two lines, and the gap between them as bars that stand on zero.
function drawMacd(s, macd, { X, left, wide }, y, high, old) {
  if (!macd.length) return;
  const all = macd.flatMap((m) => [m.line, m.signal, m.gap]), hi = Math.max(0, ...all), lo = Math.min(0, ...all);
  const at = (v) => y + Math.round((hi - v) / (hi - lo || 1) * (high - 1)), zero = at(0);
  s.line(left, y - 2, wide, "k4");
  for (const { slot, gap } of macd) {
    const a = Math.min(zero, at(gap)), b = Math.max(zero, at(gap));
    s.bar(X(slot), a, 5, Math.max(1, b - a), old ? "k4" : gap >= 0 ? "t4" : "r3", 2);
  }
  for (const [name, ink] of [["signal", old ? "k5" : "w6"], ["line", old ? "k6" : "c1"]]) {
    macd.slice(1).forEach((m, i) => s.stroke(X(macd[i].slot) + 2, at(macd[i][name]), X(m.slot) + 2, at(m[name]), ink));
  }
  s.text(s.w - 3, y + (high >> 1) + 2, "MACD", "tiny", "c1", "r");
}

// RIGHT or WRONG across the candles for a moment. What happened is said at the foot.
function drawStamp(s, { good, word }, x, y) {
  const ink = good ? "t7" : "r6", across = s.width(word, "huge") + 14, high = 23, a = x - Math.floor(across / 2), b = y - (high >> 1);
  const wide = Math.round(across * s.k), tall = s.px(high);
  for (let i = -1; i <= wide; i++) {
    const X = s.at(a) + i, Y = s.row(X, b), rim = i < 0 || i === wide, side = i === 0 || i === wide - 1;
    s.put(X, Y - 1, 1, tall + 2, "k0");
    if (!rim) { s.put(X, Y, 1, tall, ink); if (!side) s.put(X, Y + 1, 1, tall - 2, "k1"); }
  }
  s.text(x + 1, b + (high + s.font("huge").cap / s.k) / 2, word, "huge", ink, "c");
}

// From when it was made to when it is judged, the price it started at, and which way.
function drawGuess(s, { up, at, from, to }, { X, Y, top, tall, inside, first, last, left, wide, clear, words }, [side, edge, arrow]) {
  const a = X(Math.max(from, first)), b = X(to);
  for (const x of [a, b]) if (inside(x)) s.upright(x, top - 1, tall + 2, side, 1);
  const start = Math.max(a, left + 1), stop = Math.min(b, left + wide - 1);
  if (stop >= start) s.line(start, top - 2, stop - start + 1, edge);
  if (at !== null) for (let x = a; x < b; x += 3) if (inside(x)) s.line(x, Y(at), x + 1 < b && inside(x + 1) ? 2 : 1, edge);
  // The price it is measured from, by name: beside its line where no candle stands.
  if (at !== null && words) {
    const across = s.width("start", "tiny"), y = Y(at), free = (x, foot) => x > left + 1 && x + across - 1 <= left + wide && foot - 6 > top && foot < top + tall && clear(x, foot - 5, x + across, foot);
    const spots = [[b + 2, y + 3], [a - across - 1, y + 3], [a - across - 1, y + 8], [a - across - 1, y - 2]], spot = spots.find(([x, foot]) => free(x, foot));
    if (spot) s.text(...spot, "start", "tiny", edge);
  }
  // The arrow stands where the candles are not.
  const middle = (a + b) >> 1, X0 = s.at(middle), high = Y(last) < top + tall / 2 ? top + tall - 11 : top + 2, y = s.row(X0, up ? high : high + 8), way = up ? 1 : -1, n = s.px(5), one = Math.round(s.k), stem = s.px(4);
  for (let i = 0; i < n; i++) s.put(X0 - i, y + i * way, i * 2 + 1, 1, arrow);
  s.put(X0 - one, up ? y + n : y - n - stem + 1, one * 2 + 1, stem, arrow);
}

// Head and foot of a chart; `at` is where things sit on this size of screen.
function coin(s, data, { big, name, note, foot }) {
  const { pair, title, price, said, tone } = data, old = data.old ? "k7" : null;
  s.back("k1");
  const end = s.text(big.x, big.y, pair, big.font, "c2"), x = Math.max(end + 3, name.x);
  if (price) s.text(s.w - 4, big.y, price, big.font, old ?? "t7", "r");
  const room = s.w - 6 - (price ? s.width(price, big.font) : 0) - x;
  s.say(x, name.y, title, ["small", "tiny"], name.ink, room);
  if (note) s.say(x, note.y, data.note, "tiny", "k7", room);
  chart(s, data, foot.under);
  const y = s.h - foot.high, open = Boolean(data.guess) && !data.alert;
  if (data.alert) {
    const [back, line] = { good: ["t2", "t4"], bad: ["h2", "r3"] }[tone] ?? ["w2", "w4"];
    s.rect(0, y, s.w, foot.high + 1, back); s.line(0, y, s.w, line);
  } else if (open) { s.rect(0, y, s.w, foot.high + 1, "w2"); s.line(0, y, s.w, "w4"); } else s.line(0, y, s.w, "k4");
  if (!said) return;
  const ink = { good: "t7", bad: "r6" }[tone];
  // The first way of saying it that fits: [what stands out, the rest].
  const [lead, rest] = said.find(([one, two]) => s.width(one ?? "", foot.lead) + s.width(two ?? "", foot.font) + (one && two ? foot.gap : 0) - 1 <= s.w - foot.x - 2) ?? [];
  const from = lead ? s.text(foot.x, s.h - foot.up, lead, foot.lead, ink ?? "w7") + foot.gap : foot.x;
  if (rest) s.text(from, s.h - foot.up, rest, foot.font, ink ?? (open ? "w8" : "c1"));
}

/** One coin on a glass as wide as a page (static/pixel). `tally`: [right, of how many], the coin's own newest guesses; `none`: what to say when there is no candle. */
export function paintWide(surface, data, panel) {
  const s = new Sheet(surface, panel), name = { x: 74, y: 7, ink: "c1" };
  coin(s, data, { big: { x: 5, y: 13, font: "big" }, name, note: { y: 14 }, foot: { high: 15, under: 16, x: 5, up: 4, lead: "bold", font: "body", gap: 8 } });
  if (!data.candles.length) s.say(s.w >> 1, s.h >> 1, data.none, ["body", "small"], "c1", s.w - 12, "c");
  if (!data.tally || !data.price) return;
  // What the arrow heads are, and the honest count: between the name and the price, or not at all.
  const lead = "Robot's past guesses:", [right, wrong] = ["right", "wrong"], mark = ARROW * 2 + 3;
  const from = Math.max(name.x, s.width(data.pair, "big") + 8) + Math.max(s.width(data.title ?? "", "small"), s.width(data.note ?? "", "tiny")) + 14;
  const wide = s.width(lead + right + wrong, "small") + mark * 2 + 12, room = s.w - 10 - s.width(data.price, "big") - from;
  if (wide > room) return;
  let x = from + Math.min(10, room - wide);
  s.say(x, 14, `${data.tally[0]} of its last ${data.tally[1]} were right`, "tiny", "k7", wide);
  x = s.text(x, 7, lead, "small", "c1") + 5;
  arrowHead(s, x + 3, 3, 1, "t7");
  x = s.text(x + mark - 1, 7, right, "small", "t6") + 7;
  arrowHead(s, x + 3, 3, 1, "r6");
  s.text(x + mark - 1, 7, wrong, "small", "r5");
}

const TONES = { good: "t6", bad: "r5", neutral: "c1", trader: "b6" };
const HIGH = { good: "t7", bad: "r6", neutral: "c2" };

const DRAW = {
  // The line for whoever has just arrived.
  sign(s, { lead, rest }) {
    s.back("k0");
    const end = s.say(6, 11, lead, ["bold", "small"], "w7", s.w - 10);
    s.say(end + 5, 11, rest, ["body", "small"], "c2", s.w - end - 8);
  },
  chart1: (s, data) => coin(s, data, { big: { x: 5, y: 13, font: "big" }, name: { x: 74, y: 7, ink: "c1" }, note: { y: 14 },
    foot: { high: 13, x: 5, up: 4, lead: "bold", font: "body", gap: 8 } }),
  chart2: (s, data) => coin(s, data, { big: { x: 4, y: 12, font: "head" }, name: { x: 56, y: 12, ink: "c1" },
    foot: { high: 12, x: 4, up: 3, lead: "small", font: "small", gap: 3 } }),
  // {marks: [1 or 0, oldest first], of, right, wrong, words, note}. The newest is brighter.
  record(s, { title, marks, of, right, wrong, words, note }) {
    s.back("k1");
    s.say(3, 8, title, ["small", "tiny"], "c2", s.w - 4);
    for (let i = 0; i < of; i++) {
      const v = marks[i], ink = v === undefined ? "k3" : i === marks.length - 1 ? (v ? "t7" : "r6") : v ? "t6" : "r3";
      s.block(4 + (i % 20) * 3 + (i % 20 >= 10 ? 1 : 0), 12 + Math.floor(i / 20) * 4, 2, 3, ink);
    }
    s.text(s.text(4, 43, String(right), "head", "t7") + 2, 43, words[0], "small", "t6");
    const end = s.text(4, 53, wrong + " " + words[1], "small", "r5");
    note.forEach((line, i) => s.say(s.w - 3, 45 + i * 7, line, "tiny", "c1", s.w - end - 5, "r"));
  },
  // {rows: [{name, change, tone, low, high, at (0 to 1, or null)} or {name, quiet}]}
  day(s, { title, rows }) {
    s.back("k1");
    s.say(4, 8, title, "small", "c1", s.w - 7);
    rows.forEach(({ name, quiet, change, tone, low, high, at }, i) => {
      const y = 19 + i * 22, end = s.say(4, y, name, "small", quiet ? "k7" : "c2", quiet ? s.w - 7 : s.w - 10 - s.width(change, "small"));
      if (quiet) { s.say(4, y + 9, quiet, "small", "k7", s.w - 7); return; }
      s.text(s.w - 3, y, change, "small", HIGH[tone], "r");
      if (at === null || end > s.w) return;
      // The lowest, where it is now, the highest: the numbers at the ends of the bar say which is which.
      const foot = y + 9, from = s.text(4, foot, low, "tiny", "c1") + 2, wide = s.w - 3 - s.width(high, "tiny") - 3 - from;
      s.text(s.w - 3, foot, high, "tiny", "c1", "r");
      if (wide < 8) return;
      s.rect(from, foot - 4, wide, 2, "k5");
      s.block(from + Math.round(at * (wide - 2)), foot - 5, 2, 4, "c2");
    });
  },
  // {rows: [{name, word, share: 0 to 1, a usual day in the middle} or {name, quiet}]}
  swing(s, { title, rows }) {
    s.back("k1");
    s.say(4, 7, title, "small", "c1", s.w - 7);
    rows.forEach(({ name, word, quiet, share }, i) => {
      const y = 16 + i * 8, from = s.text(4, y, name.at(-1), "small", quiet ? "k7" : "c2") + 4;
      if (quiet) { s.say(s.w - 3, y, quiet, "small", "k7", s.w - 3 - from, "r"); return; }
      const wide = s.w - 3 - 5 * 5 - 4 - from;
      s.rect(from, y - 5, wide, 4, "k3");
      s.rect(from, y - 5, Math.max(1, Math.round(share * wide)), 4, "b5");
      s.block(from + (wide >> 1), y - 6, 1, 6, "w7");
      s.text(s.w - 3, y, word, "small", "c2", "r");
    });
  },
  // {sum, lost, side, bars: [0 to 1, oldest first] or null}
  bets(s, { title, sum, lost, side, bars }) {
    s.back("k1");
    s.say(4, 7, title, "small", "c1", s.w - 7);
    const end = s.text(4, 18, sum, "bold", "w7"), from = s.w - 3 - 36;
    if (bars && end + 2 <= from) bars.forEach((v, i) => { const h = Math.max(1, Math.round(v * 10)); s.block(from + i * 3, 18 - h, 2, h, v === 1 ? "w7" : "w5"); });
    s.say(4, 27, lost, "small", "c1", s.w - 7);
    s.say(4, 35, side, "small", "c2", s.w - 7);
  },
  // {lines: [{when, said, tone}], newest first}
  log(s, { title, lines }) {
    s.back("k1");
    s.say(5, 9, title, "small", "w7", s.w - 8);
    s.line(4, 12, s.w - 8, "k4");
    lines.forEach(({ when, said, tone }, i) => {
      const y = 21 + i * 9;
      if (y > s.h - 1) return;
      if (when) {
        // Half a space before the unit: "14 min" has to stay clear of the frame.
        const [count, unit = ""] = when.split(" ");
        s.text(28 - (unit && s.width(unit, "tiny") + 2), y, count, "tiny", "k7", "r");
        s.text(28, y, unit, "tiny", "k7", "r");
      }
      s.block(30, y - 6, 2, 6, TONES[tone]);
      s.say(34, y, said, ["small", "tiny"], i < 4 ? "c2" : "c1", s.w - 35);
    });
  },
  // {about, value (0 to 100), word: [lines], ends: [at 0, at 100], before, source}
  fear(s, { title, about, value, word, ends, before, source }) {
    s.back("k1");
    s.text(6, 11, title, "bold", "c1");
    s.say(6, 20, about, ["small", "tiny"], "k7", s.w - 9);
    const cx = 35, cy = s.h - 12, r = 27, ink = (t) => (t < 25 ? "r5" : t < 45 ? "w6" : t < 55 ? "w7" : t < 75 ? "t5" : "t6");
    const way = (v) => { const a = Math.PI * (1 - v / 100); return [Math.cos(a), -Math.sin(a)]; };
    for (let v = 0; v <= 100; v += .5) {
      const [x, y] = way(v);
      if (Math.abs(v % 25) < 1.6 && v > 2 && v < 98) continue;       // the marks between the quarters
      for (let q = 0; q < 5; q++) s.dot(cx + x * (r - q), cy + y * (r - q), v <= value ? ink(v) : "k4");
    }
    const [x, y] = way(value);
    s.stroke(cx, cy, cx + x * 19, cy + y * 19, "w8");
    s.stroke(cx + 1, cy, cx + 1 + x * 18, cy + y * 18, "w8");
    s.block(cx - 1, cy - 1, 4, 3, "c2");
    s.text(cx - r, cy + 8, ends[0], "tiny", "c1");
    s.text(cx + r + 2, cy + 8, ends[1], "tiny", "c1", "r");
    s.text(74, 38, String(value), "huge", value < 25 ? "r6" : value < 55 ? "w7" : "t7");
    word.forEach((part, i) => s.say(74, 47 + i * 8, part, "small", ink(value), s.w - 77));
    s.say(74, 47 + word.length * 8, before, "tiny", "c1", s.w - 77);
    s.text(s.w - 4, s.h - 4, source, "tiny", "c1", "r");
  },
  // {note, open: [{name, result, tone}], more, none, total: {label, value, tone, note} or null}
  trades(s, { title, note, open, more, none, total }) {
    s.back("k1");
    practice(s, title, note);
    const mid = total ? s.w - 56 : s.w;
    if (none) s.say(4, 21, none, "small", "c1", mid - 6);
    open.forEach(({ name, result, tone }, i) => {
      const end = s.text(4, 19 + i * 8, name, "small", "c2") + 4;
      s.say(end, 19 + i * 8, result, ["small", "tiny"], HIGH[tone], mid - 2 - end);
    });
    s.say(4, 34, more, "tiny", "c1", mid - 6);
    if (!total) return;
    s.upright(mid, 11, s.h - 13, "k4");
    s.text(s.w - 3, 16, total.label, "tiny", "c1", "r");
    s.say(s.w - 3, 27, total.value, ["head", "small"], HIGH[total.tone], s.w - mid - 5, "r");
    s.text(s.w - 3, 33, total.note, "tiny", "k7", "r");
  },
};
// The trader's name, and that it is no real money: on every state of his screen.
function practice(s, title, note) {
  s.say(s.text(4, 8, title, "small", "c2") + 6, 8, note, "small", "w7", s.w - 45);
}
// On, with nothing to tell: what it would show, and in a few words why it does not.
function hush(s, { title, quiet, note }) {
  s.back("k0");
  if (note) practice(s, title, note); else s.say(4, 9, title, ["small", "tiny"], "c1", s.w - 7);
  s.say(4, Math.min(s.h - 4, 22), quiet, ["small", "tiny"], "c1", s.w - 7);
}
export const SCREENS = Object.keys(DRAW);

// Switched off, and to be seen as such: dead glass with the room's light lying across it.
function off(s) {
  s.back("k0");
  const wide = Math.max(6, Math.round(s.w * .12));
  for (let y = 0; y < s.h; y++) {
    const x = Math.round(s.w * .72 - y * .6);
    for (let i = 0; i < wide; i++) if (x + i >= 0 && x + i < s.w) s.dot(x + i, y, "k1");
  }
}

/** Draw screen `name`, off without `data`, on `panel`: where it is in this view. -> the box it touched, [x, y, w, h], frame included. */
export function paintScreen(surface, name, data, panel = panels.get(name)) {
  const sheet = new Sheet(surface, panel), { tl, tr, bl, br } = panel;
  if (data?.quiet) hush(sheet, data); else if (data) DRAW[name](sheet, data); else off(sheet);
  const more = Math.round(12 * sheet.k);                   // letters may run a little over the edge; the frame hides them
  const x = Math.max(0, Math.floor(Math.min(tl[0], bl[0])) - more), y = Math.max(0, Math.floor(Math.min(tl[1], tr[1])) - more);
  return [x, y, Math.min(surface.width, Math.ceil(Math.max(tr[0], br[0])) + more) - x,
          Math.min(surface.height, Math.ceil(Math.max(bl[1], br[1])) + more) - y];
}
