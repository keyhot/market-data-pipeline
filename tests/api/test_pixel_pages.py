# ruff: noqa: E501  (page code for node, a line a thought)
"""`/charts` and `/overlay/events` in the look of the 3D room (static/pixel).

The shipped modules run in node on a faked page (tests/room3d_node.py). The plain pages
are the default and the way back, so they are held to what they were."""

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.templating import _render_template
from core.watchlist import TickerJobSpec, Watchlist
from tests.room3d_node import run_room3d

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "api" / "static"

# A page of W by H for the modules, `S` the last picture drawn, and an answer for each path.
PAGE = """
const P = (name) => import(ROOT + "pixel/" + name);
Object.assign(globalThis, { innerWidth: 1440, innerHeight: 960, addEventListener() {} });
Date.now = () => T0 + clock.now;
const T0 = Date.parse("2026-12-28T12:00:30Z"), MIN = 60000, iso = (t) => new Date(t).toISOString();
let S = null, pictures = 0;
globalThis.ImageData = class { constructor(data, width, height) { Object.assign(this, { data, width, height }); } };
const paper = { style: {}, getContext: () => ({ putImageData: (d) => { S = d; pictures++; } }) };
const { PAL } = await R("colours.js");
const inks = () => { const by = Object.fromEntries(Object.entries(PAL).map(([k, v]) => [parseInt(v.slice(1), 16), k])), n = {};
  for (let i = 0; i < S.data.length; i += 4) { const k = by[S.data[i] << 16 | S.data[i + 1] << 8 | S.data[i + 2]] ?? "none"; n[k] = (n[k] ?? 0) + 1; } return n; };
// `n` one-minute bars that end with the minute before now.
const barsTo = (n, end = T0 + clock.now) => Array.from({ length: n }, (_, i) => { const at = Math.floor(end / MIN) * MIN - (n - i) * MIN, p = 48000 + 300 * Math.sin(at / MIN / 40);
  return { timestamp: iso(at), open: p, high: p + 20, low: p - 25, close: p + 5, volume: 10 + (at / MIN) % 7 }; });
"""
WATCHED = Watchlist(
    interval_seconds=300,
    tickers=tuple(TickerJobSpec(s, "1d", market="crypto", predict=True)
                  for s in ("BTCUSDT", "ETHUSDT")),
    events=(),
)


@pytest.fixture
def watched(monkeypatch):
    monkeypatch.delenv("PAGES_LOOK", raising=False)
    with patch("api.routers.charts.load_watchlist", return_value=WATCHED):
        yield monkeypatch


def config_of(page: str) -> dict:
    return json.loads(re.search(r'id="page-config">(.*?)</script>', page, re.S).group(1))


# --- the switch ---------------------------------------------------------------


def test_the_plain_pages_are_the_default_and_did_not_change(watched):
    assert client.get("/overlay/events").text == _render_template("overlay_events.html", {})
    assert client.get("/charts?interval=1m").text == _render_template("charts.html", {
        "__SYMBOLS__": '["BTCUSDT", "ETHUSDT"]', "__INTERVAL__": "1m"})


@pytest.mark.parametrize("env,query,pixel", [
    ("pixel", "", True), ("", "look=pixel", True), ("classic", "look=pixel", True),
    ("pixel", "look=classic", False), ("piksel", "", False), ("pixel", "look=nice", False),
])
@pytest.mark.parametrize("path", ["/charts?interval=1m&", "/overlay/events?"])
def test_the_url_wins_over_the_setting_and_a_typo_means_plain(watched, path, env, query, pixel):
    watched.setenv("PAGES_LOOK", env)
    assert ('id="page-config"' in client.get(path + query).text) is pixel


def test_the_page_gets_the_coins_that_were_asked_for(watched):
    page = client.get("/charts?interval=1m&look=pixel").text
    assert config_of(page) == {"symbols": ["BTCUSDT", "ETHUSDT"]}
    assert "/static/pixel/charts.js" in page and "__" not in re.sub(r"__pixel\w+", "", page)
    page = client.get("/charts?interval=1m&look=pixel&symbols=ETHUSDT").text
    assert config_of(page) == {"symbols": ["ETHUSDT"]}
    assert client.get("/charts?interval=1m&look=pixel&symbols=DOGE").status_code == 400


def test_daily_charts_stay_plain(watched):
    assert 'id="page-config"' not in client.get("/charts?interval=1d&look=pixel").text


def test_the_flat_pages_never_load_the_3d_library():
    seen, todo = set(), [STATIC / "pixel" / "charts.js", STATIC / "pixel" / "events.js"]
    while todo:
        path = todo.pop().resolve()
        if path in seen:
            continue
        seen.add(path)
        for name in re.findall(r'^(?:import|export)[^;]*? from "([^"]+)"', path.read_text(), re.M):
            assert name.startswith("."), f"{path.name} imports {name}"
            todo.append(path.parent / name)
    assert {p.name for p in seen} >= {"screens.js", "sheet.js", "feed.js", "macd.js"}


@pytest.mark.parametrize("name", ["charts.js", "events.js", "wall.js", "macd.js"])
def test_a_browser_asks_again_for_the_modules_after_a_deploy(name):
    assert client.get(f"/static/pixel/{name}").headers["cache-control"] == "no-cache"


# --- the way back -------------------------------------------------------------


def _guard(body: str):
    page = client.get("/overlay/events?look=pixel").text
    script = re.search(r'<script id="pixel-fallback">(.*?)</script>', page, re.S).group(1)
    return run_room3d(PAGE + f"(0, eval)({json.dumps(script)});" + body)


def test_a_page_that_draws_nothing_becomes_the_plain_one_once_the_server_answers():
    got = _guard("""let up = false; net[location.href.split("?")[0]] = () => { if (!up) throw new Error("down"); return ok({}); };
      await clock.advance(9000); const early = [...nav]; await clock.advance(20000); const down = [...nav];
      up = true; await clock.advance(6000); out([early, down, nav]);""")
    assert got[:2] == [[], []]
    assert len(got[2]) == 1 and "look=classic" in got[2][0]


def test_a_page_that_draws_stays():
    assert _guard("window.__pixelDrawn = true; await clock.advance(60000); out(nav);") == []


def test_three_failed_pictures_running_call_for_the_plain_page():
    got = run_room3d(PAGE + """const why = [], { run } = await P("wall.js"); window.__pixelFail = (r) => why.push(r);
      let n = 0; const bad = new Set([1, 2, 4, 5, 6]);
      run(async () => { if (bad.has(++n)) throw new Error("x"); }, 1000);
      await clock.advance(3500); const four = [n, why.length]; await clock.advance(2000); out([four, why]);""")
    assert got == [[4, 0], ["draw"]]


# --- the charts ---------------------------------------------------------------


def test_macd_is_the_textbook_one():
    """Against a second way to count it: each average is a weighted sum of all closes."""
    got = run_room3d(PAGE + """const { macdOf, WARM_UP } = await P("macd.js");
      const candles = Array.from({ length: 200 }, (_, i) => ({ slot: 1000 + i, c: 100 + 9 * Math.sin(i / 9) + i / 20 }));
      out({ macd: macdOf(candles), warm: WARM_UP, closes: candles.map(({ c }) => c),
            few: macdOf(candles.slice(0, WARM_UP)), flat: macdOf(candles.map((c) => ({ ...c, c: 7 }))).every((m) => m.line === 0 && m.gap === 0) });""")

    def average(values, n):
        k = 2 / (n + 1)
        return [sum(k * (1 - k) ** (i - j) * values[j] for j in range(1, i + 1))
                + (1 - k) ** i * values[0] for i in range(len(values))]

    line = [a - b for a, b in zip(average(got["closes"], 12), average(got["closes"], 26))]
    signal = average(line, 9)
    assert got["few"] is None and got["flat"] is True
    assert [m["slot"] for m in got["macd"]] == list(range(1000 + got["warm"], 1200))
    for m, a, b in zip(got["macd"], line[got["warm"]:], signal[got["warm"]:]):
        assert m["line"] == pytest.approx(a) and m["signal"] == pytest.approx(b)
        assert m["gap"] == pytest.approx(a - b)


def test_new_bars_join_the_old_ones_and_a_hole_is_noticed():
    got = run_room3d(PAGE + """const { joined } = await P("charts.js"), all = barsTo(50), at = (bars) => bars && bars.map((b) => b.timestamp);
      const changed = all.slice(-3).map((b) => ({ ...b, close: 1 }));
      out([at(joined(all.slice(0, 40), all.slice(35))).join() === at(all).join(), joined(all, changed).slice(-4).map((b) => b.close === 1),
           joined(all.slice(0, 40), all.slice(41)), at(joined(all.slice(0, 40), all.slice(40))).length, joined([], all).length, joined(all, []).length,
           joined(barsTo(1000), barsTo(30, T0 + 9 * MIN)).length]);""")
    assert got == [True, [False, True, True, True], None, 50, 50, 50, 1000]


@pytest.mark.parametrize("size", [(480, 320), (427, 320)])
@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_every_screen_hangs_on_the_wall_and_none_on_another(n, size):
    boxes = run_room3d(PAGE + f"out((await P('charts.js')).places({n}, {size[0]}, {size[1]}));")
    assert len(boxes) == n
    for i, (x, y, w, h) in enumerate(boxes):
        assert x >= 0 and y >= 0 and x + w <= size[0] and y + h <= size[1] and w > 150
        for a, b, c, d in boxes[:i]:
            assert x >= a + c or a >= x + w or y >= b + d or b >= y + h


def test_what_a_chart_says_comes_from_its_own_answers():
    got = run_room3d(PAGE + """const { wideData } = await P("charts.js"), bars = barsTo(1000);
      bars[3].volume = 1e9;                                  // long out of view
      const signal = (min, direction, outcome) => ({ signal_timestamp: iso(T0 - min * MIN), direction, outcome });
      const record = { signals: [signal(3, "up", null), signal(60, "up", "win"), signal(90, "down", "loss")], accuracy: { wins: 26, resolved: 50 } };
      const d = wideData("BTCUSDT", null, bars, record, T0, 65), none = wideData("BTCUSDT", null, bars, { signals: [], accuracy: { wins: 0, resolved: 0 } }, T0, 65);
      const late = wideData("BTCUSDT", null, bars, record, T0 + 60 * MIN, 65), empty = wideData("BTCUSDT", null, [], undefined, T0, 65);
      out({ past: d.past.map(({ up, good }) => [up, good]), tally: d.tally, most: Math.max(...d.candles.map((c) => c.v)), times: d.times.map(([, w]) => w),
            shown: d.candles.length, macd: d.macd.at(-1).slot === d.candles.at(-1).slot, guess: d.guess, none: none.tally, late: [late.old, late.times], empty: [empty.candles.length, empty.macd, empty.price] });""")
    assert got["past"] == [[True, True], [False, False]]
    assert got["tally"] == [26, 50] and got["none"] is None
    assert got["most"] == 1 and got["shown"] == 66 and got["macd"] is True
    assert got["times"] == ["1 h ago", "2 h ago", "3 h ago", "4 h ago", "5 h ago"]
    assert got["guess"] is None
    assert got["late"] == [True, []], "an old chart gives no times of ours"
    assert got["empty"] == [0, None, None]


BOOT = PAGE + """
const facts = { screens: { BTCUSDT: { title: "BITCOIN", value: "48,000" } }, call_lines: {}, calls: {
  BTCUSDT: { direction: "up", made_at: iso(T0 - 4 * MIN), judge_at: iso(T0 + 11 * MIN) } } };
let up = true;
const when = (answer) => () => { if (!up) throw new Error("down"); return ok(answer()); };
net["/world/state"] = when(() => ({ room: { facts } }));
for (const s of ["BTCUSDT", "ETHUSDT"]) {
  net["/bars/" + s] = when(() => ({ bars: barsTo(1000) }));
  net["/signals/" + s] = when(() => ({ signals: [], accuracy: { wins: 1, resolved: 2 } }));
}
(await P("charts.js")).boot({ symbols: ["BTCUSDT", "ETHUSDT"] }, paper);
"""


def test_the_charts_page_draws_and_keeps_asking_without_an_open_line():
    got = run_room3d(BOOT + """await flush(); await clock.advance(16000);
      out({ size: [S.width, S.height, paper.style.width], drawn: window.__pixelDrawn, sources: sources.length, nav,
            stray: inks().none ?? 0, asked: calls.map((c) => c.url).filter((u) => u.startsWith("/bars/BTC")) });""")
    assert got["size"] == [480, 320, "1440px"] and got["drawn"] is True
    assert got["sources"] == 0, "OBS gives all its pages six connections (KI-013)"
    assert got["stray"] == 0, "a colour that is not the room's"
    assert got["nav"] == []
    assert got["asked"] == ["/bars/BTCUSDT?interval=1m&limit=1000", "/bars/BTCUSDT?interval=1m&limit=30"]


def test_when_nobody_answers_the_guess_goes_and_then_the_colour():
    """The guess's arrow is the only w8 on the page; candles turn grey when they are old."""
    got = run_room3d(BOOT + """await flush(); await clock.advance(1000); const live = inks();
      up = false; await clock.advance(140000); const soon = inks(); await clock.advance(30000); const later = inks();
      await clock.advance(5 * MIN); out([live, soon, later, inks()].map((n) => [n.w8 ?? 0, n.t6 > 1500, n.k6 > 1500]));""", timeout=120)
    arrow = [row[0] > 0 for row in got]
    assert arrow == [True, True, False, False]
    assert got[0][1] and not got[3][1] and got[3][2], "old candles kept their colour"


def test_a_page_opened_while_nobody_answers_says_so_and_recovers():
    """Empty glass looks the same whether the market is quiet or the feed is broken."""
    got = run_room3d(BOOT.replace("let up = true", "let up = false") + """const said = [], { Sheet } = await R("sheet.js"), text = Sheet.prototype.text;
      Sheet.prototype.text = function (x, y, words, ...more) { said.push(words); return text.call(this, x, y, words, ...more); };
      await flush(); await clock.advance(15500); const down = said.filter((w) => /prices/.test(w)).length, last = said.findLast((w) => /prices/.test(w));
      up = true; await clock.advance(15000); said.length = 0; await clock.advance(15000);
      out([down > 0, last, said.some((w) => /prices/.test(w)), window.__pixelDrawn, inks().t6 > 1500]);""")
    assert got == [True, "no prices right now, trying again", False, True, True]


# --- the log ------------------------------------------------------------------

LOG = PAGE + """const { paintLog, plain, wrapped } = await P("events.js"), { Surface, Sheet } = await R("sheet.js");
const glass = (w, h) => ({ tl: [0, 0], tr: [w, 0], bl: [0, h], br: [w, h] });
const line = (i, text = "Robot's Ethereum down guess was wrong", tone = "bad") => ({ key: "k" + i, when: i + " min ago", text, tone });
"""


def test_a_line_is_wrapped_never_cut_in_silence():
    got = run_room3d(LOG + """const s = new Sheet(new Surface(200, 300), glass(140, 300));
      const words = "Ethereum just moved seven times its usual step and then some more of it".split(" "), fine = [];
      for (let room = 30; room < 200; room += 7) for (const font of ["small", "body"]) {
        const all = wrapped(s, words.join(" "), font, room, 99), three = wrapped(s, words.join(" "), font, room);
        fine.push(all.every((l) => s.fits(l, font, room)) && all.join("").replaceAll(" ", "") === words.join("")
          && three.length <= 3 && three.every((l) => s.fits(l, font, room)) && (all.length <= 3 || three.at(-1).endsWith("...")));
      }
      out([fine.every(Boolean), fine.length, plain("It\\u2019s \\u201cbig\\u201d \\u2014 7\\u00d7 \\ud83d\\ude80 up\\u2026")]);""")
    assert got == [True, 50, "It's \"big\" - 7x up..."]


def test_only_whole_entries_are_shown():
    got = run_room3d(LOG + """const shown = [], over = [];
      for (let h = 60; h <= 306; h += 3) {
        const surface = new Surface(154, 330), n = paintLog(surface, { title: "T", lines: Array.from({ length: 20 }, (_, i) => line(i)) }, glass(142, h));
        shown.push(n);
        // Nothing of an entry below the glass; its own dark margin may lie there.
        const ink = [PAL.r5, PAL.k7, PAL.c1, PAL.c2].map((c) => parseInt(c.slice(1), 16));
        for (let y = h; y < 330; y++) for (let x = 0; x < 142; x++) { const i = (y * 154 + x) * 4, d = surface.data; if (ink.includes(d[i] << 16 | d[i + 1] << 8 | d[i + 2])) over.push(h); }
      }
      out([shown, over.length]);""")
    shown, over = got
    assert over == 0
    assert shown == sorted(shown) and shown[0] >= 1 and shown[-1] >= 8


BOOT_LOG = LOG + """let up = true, lines = [line(1), line(2)], quiet = null;
net["/world/log"] = () => { if (!up) throw new Error("down"); return ok(quiet ? { title: "LATEST EVENTS", quiet } : { title: "LATEST EVENTS", lines }); };
Object.assign(globalThis, { innerWidth: 480 });
(await P("events.js")).boot({ title: "LATEST EVENTS" }, paper);
"""


def test_a_new_entry_is_lit_for_a_moment_and_the_first_ones_are_not():
    """h2 is only ever the ground of a new entry with bad news."""
    got = run_room3d(BOOT_LOG + """await flush(); const first = inks().h2 ?? 0; lines = [line(0), ...lines]; await clock.advance(5500); const lit = inks().h2 ?? 0;
      await clock.advance(10000); out([first, lit, inks().h2 ?? 0, inks().none ?? 0, [S.width, S.height], sources.length]);""")
    assert got[0] == 0 and got[1] > 500 and got[2] == 0
    assert got[3:] == [0, [160, 320], 0]


def test_ages_go_when_nobody_answers_and_what_happened_stays():
    """An age that nobody refreshes is a lie within a minute (KI-022). r5 marks the entries."""
    got = run_room3d(BOOT_LOG + """await flush(); const before = inks(); up = false; await clock.advance(80000); const soon = inks(); await clock.advance(20000); const later = inks();
      up = true; await clock.advance(6000); const back = inks(); quiet = "nothing has happened yet"; await clock.advance(6000);
      out([before, soon, later, back, inks()].map((n) => [n.k7, n.r5 ?? 0]));""")
    before, soon, later, back, nothing = got
    assert soon == before == back
    assert later[0] < before[0] and later[1] > 0
    assert nothing[1] < later[1]


def test_a_log_that_nobody_answers_says_so():
    got = run_room3d(BOOT_LOG.replace("let up = true", "let up = false") + """const said = [], { Sheet: Real } = await R("sheet.js"), text = Real.prototype.text;
      Real.prototype.text = function (x, y, words, ...more) { said.push(words); return text.call(this, x, y, words, ...more); };
      const heard = async (ms) => { await clock.advance(ms); said.length = 0; await clock.advance(5500); return said.join(" "); };
      await flush(); const first = await heard(0); up = true; const fine = await heard(6000); up = false; out([first, fine, await heard(100000)]);""")
    first, fine, stopped = got
    assert "cannot reach the world" in first and "trying again" in first
    assert "guess" in fine and "not updating" not in fine and "cannot" not in fine
    assert "guess" in stopped and "not updating" in stopped and "ago" not in stopped
