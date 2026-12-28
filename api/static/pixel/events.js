// /overlay/events for the stream in the look of the 3D room: what happened, newest first.
// Python writes the words (`log_column`, world/screens.py); here they are only drawn.
import { askData } from "../world3d/ask.js";
import { Sheet } from "../world3d/sheet.js";
import { cord, makePage, monitor, run, wall } from "./wall.js";

const POLL_MS = 5000, KEEP_MS = 90000;     // without an answer for so long, no more "5 min ago"
const FRESH_MS = 8000;                     // how long a new line stays lit
const MOST_ROWS = 3;                       // lines of text one entry may take

const BLOCK = { good: "t6", bad: "r5", neutral: "c1", trader: "b6", said: "w6" };
const LIT = { good: "t3", bad: "h2", neutral: "k3", trader: "b2", said: "w3" };

// The letters are ASCII; what a spoken line may hold beside them is said with those.
const PLAIN = { "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u2212": "-", "\u00d7": "x", "\u00a0": " " };
export const plain = (text) => [...text].map((c) => PLAIN[c] ?? (c >= " " && c <= "~" ? c : "")).join("").replace(/ +/g, " ").trim();

/** `text` in lines no wider than `room`; what does not fit in `most` lines ends in "...". */
export function wrapped(sheet, text, font, room, most = MOST_ROWS) {
  const lines = [""];
  for (let word of plain(text).split(" ")) {
    const longer = lines.at(-1) ? lines.at(-1) + " " + word : word;
    if (sheet.fits(longer, font, room)) { lines[lines.length - 1] = longer; continue; }
    if (lines.at(-1)) lines.push("");
    while (!sheet.fits(word, font, room)) {             // a word wider than the glass
      let n = word.length - 1;
      while (n > 1 && !sheet.fits(word.slice(0, n), font, room)) n--;
      lines[lines.length - 1] = word.slice(0, n); lines.push(""); word = word.slice(n);
    }
    lines[lines.length - 1] = word;
  }
  if (lines.length <= most) return lines;
  let last = lines[most - 1];
  while (last && !sheet.fits(last + "...", font, room)) last = last.slice(0, -1).trimEnd();
  return [...lines.slice(0, most - 1), last + "..."];
}

/** `data`: {title, lines: [{key, when, text, tone}], late} or {title, quiet}; `lit`: the keys that are new; `late`: nobody answers any more. */
export function paintLog(surface, { title, lines = [], quiet = null, late = false }, panel, lit = new Set()) {
  const s = new Sheet(surface, panel);
  s.back("k1");
  const end = s.text(6, 13, title, "bold", "w7");
  if (late) s.say(s.w - 5, 12, ["not updating", "stopped"], "tiny", "c1", s.w - 9 - end, "r");
  s.line(4, 17, s.w - 8, "k4");
  if (quiet) { wrapped(s, quiet, "small", s.w - 14).forEach((line, i) => s.text(7, 30 + i * 9, line, "small", "c1")); return 0; }
  let y = 22, shown = 0;
  for (const { key, when, text, tone } of lines) {
    // The newest in the larger letters, if all of it can be said in them.
    const large = shown === 0 && wrapped(s, text, "body", s.w - 17, 99).length <= MOST_ROWS, font = large ? "body" : "small", step = large ? 11 : 9;
    const words = wrapped(s, text, font, s.w - 17), high = words.length * step + (when ? 9 : 2);
    if (y + high > s.h - 1) break;                      // whole entries only
    if (lit.has(key)) s.rect(4, y - 1, s.w - 8, high + 1, LIT[tone] ?? LIT.neutral);
    s.rect(6, y + 1, 2, high - 3, BLOCK[tone] ?? BLOCK.neutral);
    words.forEach((line, i) => s.text(12, y + (i + 1) * step - 1, line, font, tone === "said" ? (shown < 4 ? "w8" : "w6") : shown < 4 ? "c2" : "c1"));
    if (when) s.text(12, y + words.length * step + 6, when, "tiny", "k7");
    y += high + 5;
    shown++;
  }
  return shown;
}

export function boot({ title }, canvas) {
  let data = { title, quiet: "waiting for the first news" }, heard = Date.now(), seen = null;
  const lit = new Map();
  const page = makePage(canvas, (s) => {
    wall(s);
    cord(s, [s.width - 3, 0, s.width + 3, s.height * .4, s.width - 8, s.height * .6, s.width - 2, s.height], "k3", "k6");
  }, (s) => {
    const now = Date.now(), late = now - heard > KEEP_MS;
    for (const [key, until] of lit) if (until <= now) lit.delete(key);
    const told = late && data.lines ? { ...data, late, lines: data.lines.map((line) => ({ ...line, when: null })) } : data;
    monitor(s, [3, 3, s.width - 7, s.height - 6], (panel) => paintLog(s, told, panel, new Set(lit.keys())), true);
  });
  async function poll() {
    const told = await askData("/world/log").catch(() => null);
    if (told) {
      data = told; heard = Date.now();
      const keys = (told.lines ?? []).map(({ key }) => key);
      // What is there when the page opens is not news.
      if (seen) for (const key of keys) if (!seen.has(key)) lit.set(key, Date.now() + FRESH_MS);
      seen = new Set(keys);
    } else if (!seen) data = { title, quiet: "cannot reach the world, trying again" };
    page.draw();
  }
  page.draw();
  window.addEventListener("resize", () => page.draw());
  return run(poll, POLL_MS);
}
