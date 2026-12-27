# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""The seven smaller screens and the charts, drawn by the page's own code on glass of the
real size (S24 R2): with the longest and the shortest words Python can send, every letter is
on the glass, no text touches another, and nothing had to be left out."""

import json
import random
from datetime import timedelta

import pytest

from tests.api.room3d.test_room3d_guesses import BTC, ETH, STATES, event, judged, story
from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from tools import room_lab
from world.market_facts import market_facts
from world.screens import later_screens, room_screens

pytestmark = needs_node

NOW = room_lab.FIXED_NOW
SMALL = ("fear", "log", "record", "day", "swing", "bets", "trades")
# `drawn(name, data)`: the boxes of the letters, and the words there was no room for.
DRAWN = """
const { Sheet, Surface } = await R("sheet.js"), { paintScreen } = await R("screens.js"), { panels } = await R("panels.js"), { FONTS } = await R("font.js");
if (!panels.size) { await load(); }
const surface = new Surface(960, 480); let boxes = [], left = [];
const text = Sheet.prototype.text, say = Sheet.prototype.say;
Sheet.prototype.text = function (x, y, words, font, ink, align) {
  const wide = this.width(words, font), from = align === "r" ? x - wide : align === "c" ? x - (wide >> 1) : x;
  if (words) boxes.push([words, from, y - FONTS[font].cap, from + wide - 2, y - 1]);
  return text.call(this, x, y, words, font, ink, align); };
Sheet.prototype.say = function (x, y, tries, ...rest) {
  const n = boxes.length, end = say.call(this, x, y, tries, ...rest);
  if ([tries].flat().some(Boolean) && boxes.length === n) left.push([tries].flat().at(-1)); return end; };
const drawn = (name, data) => {
  boxes = []; left = []; paintScreen(surface, name, data);
  const { w, h } = new Sheet(surface, panels.get(name)), wrong = left.map((t) => "no room: " + t);
  boxes.forEach(([t, x0, y0, x1, y1], i) => {
    if (x0 < 2 || y0 < 0 || x1 > w - 1 || y1 > h) wrong.push(`off the glass: ${t} ${[x0, y0, x1, y1]} of ${[w, h]}`);
    for (const [u, a0, b0, a1, b1] of boxes.slice(i + 1)) if (x0 <= a1 + 1 && a0 <= x1 + 1 && y0 <= b1 + 1 && b0 <= y1 + 1) wrong.push(`${t} lies on ${u}`);
  });
  return wrong; };
"""


def _panels(symbols=(BTC, ETH), *, price=97412.0, ratio=1.0, change=0.01, fear=None, wipe=(1.6e6, 2.6e6),
            events=(), marks=100, trades=None, old=(), have=None):
    """All seven, by the real Python, from raw numbers."""
    first = price / (1 + change)
    spare = max(0.0, first * 0.02 * ratio - abs(price - first))
    day = {"high": max(price, first) + spare / 2, "low": max(1e-4, min(price, first) - spare / 2), "count": 1440,
           "first_open": first, "last_close": price, "first_ts": NOW - timedelta(hours=24), "last_ts": NOW}
    have = symbols if have is None else have
    stats = {"bars": {s: day for s in have}, "daily": {s: [{"open": 100.0, "high": 102.0, "low": 100.0}] * 31 for s in have}}
    venue = {"covered": 60, "missing": 0, "up_lost": wipe[0], "down_lost": wipe[1], "steps": [sum(wipe) / 12] * 12}
    state = {"prices": {s: price for s in symbols}, "recent": list(events)}
    market = market_facts(state, now=NOW, day_stats=stats, wipeout={"minutes": 60, "venues": {"okx": venue}},
                          fear=fear and {"number": fear[0], "classification": fear[1], "before": fear[2], "as_of": NOW, "fetched_at": NOW})
    calls = [{"symbol": BTC, "interval": "1m", "horizon_bars": 15, "outcome": ("win", "loss")[i % 2],
              "signal_timestamp": NOW - timedelta(minutes=20 + i)} for i in range(marks)]
    return room_screens(state, market, coins=list(symbols), now=NOW, old=old, judged=calls, trades=trades)


def _events(symbol, rng):
    """Every kind there is, with its longest numbers."""
    kinds = {"signal_resolved": {"direction": "down", "outcome": rng.choice(["win", "loss"])},
             "big_move": {"return": rng.choice([-.1234, .1234, .00001, -.002, .5])}, "streak": {"direction": "down", "bars": rng.choice([7, 88, 120])},
             "volatility_spike": {}, "volume_anomaly": {}, "gap_open": {}, "model_losing_streak": {"streak": rng.choice([3, 44])},
             "trader_opened": {"pair": symbol[:-4] + "/USDT", "baseline": rng.random() < .5}, "trader_closed": {"pair": symbol[:-4] + "/USDT"},
             "trader_milestone": {"profit_pct": rng.choice([-55.55, 105.0])}}
    return [{"id": i, "event_type": kind, "payload": payload, "symbol": None if kind.startswith("trader") else symbol,
             "occurred_at": (NOW - timedelta(minutes=rng.choice([0, 7, 59, 23 * 60, 40 * 1440]))).isoformat()}
            for i, (kind, payload) in enumerate(rng.sample(sorted(kinds.items()), len(kinds)))]


def _book(count, profit, rate=None, minutes=23 * 60, pair="BTC/USDT"):
    return {"seen": True, "profit_pct": profit, "open": [
        {"pair": pair, "open_rate": rate, "baseline": False, "since": NOW - timedelta(minutes=minutes)} for _ in range(count)]}


def _extremes():
    rng = random.Random(5)
    yield "nothing known", _panels(have=(), wipe=(-1, 0), marks=0)
    yield "six digits", _panels(price=123456.0, change=-.1234, ratio=12, fear=(100, "Extreme Greed", 100), trades=_book(5, -55.55, 140000.0), wipe=(9.994e8, 1), marks=99)
    yield "seven digits", _panels(price=1234567.0, change=.1999, ratio=20, fear=(0, "Extreme Fear", 0), trades=_book(2, 123.45, 100000.0), wipe=(1.2e9, 0))
    yield "cheap", _panels(price=0.21, change=0.0, ratio=.3, fear=(50, "Neutral", None), trades=_book(1, 0.0, .21), wipe=(0, 0), marks=1)
    yield "one coin", _panels(have=(BTC,), trades=_book(0, 1.84), wipe=(3, 3), marks=9)
    yield "old", _panels(old=(BTC, ETH), trades=_book(2, None))
    yield "never traded", _panels(trades={"seen": False})
    yield "just closed", _panels(trades=_book(0, None))
    yield "long names", _panels(symbols=("ABCDEFGHUSDT", "WIFUSDT"), trades=_book(3, -5.5, pair="ABCDEFGH/USDT"))
    for i in range(12):
        yield f"log {i}", _panels(events=_events(rng.choice([BTC, "DOGEXUSDT"]), rng))
    for name in room_lab.SCENES:
        state = room_lab.scene_state(name)
        if state:
            yield name, state["room"]["facts"]["panels"]


def test_every_word_fits_its_glass_with_the_longest_and_the_shortest_that_can_come():
    cases = {}
    for name, panels in _extremes():
        assert set(panels) == set(SMALL)
        cases[name] = panels
        cases[name + ", nobody answers"] = {**panels, **later_screens(panels)}
        aged = {k: {**p, **{key: [r.get("later", r) for r in p[key]] for key in ("rows", "open") if p.get(key)}} for k, p in panels.items()}
        cases[name + ", price late"] = aged
    got = run_room3d(DRAWN + f"const cases = {json.dumps(cases)}, res = {{}};" + """
      for (const [name, all] of Object.entries(cases)) for (const [screen, data] of Object.entries(all)) { const wrong = drawn(screen, data); if (wrong.length) res[name + " / " + screen] = wrong; }
      out({ res, control: drawn("bets", { ...cases.guess.bets, sum: "$123,456,789,000" }) });""")
    assert got["res"] == {}
    assert got["control"]                                   # the ruler does find a fault


@pytest.mark.parametrize("price", [0.21, 3421.5, 97412.0, 123456.0, 1234567.0])
def test_a_charts_words_fit_with_and_without_a_guess_and_a_verdict(price):
    """In the longest wording a chart has. A side note may give way, a sentence may not."""
    bars = [{**bar, **{k: bar[k] / 97400 * price for k in ("open", "high", "low", "close")}} for bar in room_lab.scene_bars("calm", BTC)]
    marks = {}
    for outcome, move in (("win", -.1234), ("loss", .00001), ("loss", None)):
        told = judged(ETH, "down", outcome, move)["room"]["verdict"]
        marks[f"{outcome} {move}"] = {"told": told, "stamped": True, "stamp": True, "call": {"direction": "down", "made_at": (NOW - timedelta(minutes=16)).isoformat(), "judge_at": told["judged_at"]}}
    states = {**STATES, "down": room_lab.scene_state("calm", [{"at": 0, "calls": [[BTC, "down", .55, 2], [ETH, "down", .55, 2]]}], 0)}
    got = run_room3d(DRAWN + f"const STATES = {json.dumps(states, default=str)}, BARS = {json.dumps(bars)}, MARKS = {json.dumps(marks)};" + """
      const { chartData } = await R("feed.js"), res = {}, now = Date.parse(BARS.at(-1).timestamp) + 60000, foot = {};
      const look = (name, symbol, facts, mark) => { for (const screen of ["chart1", "chart2"]) {
        const data = chartData(symbol, facts, mark, BARS, now), wrong = drawn(screen, data).filter((t) => !t.startsWith("no room: 1 bar") && !(PRICE > 1e6 && t.startsWith("no room: ")));
        if (!data.said.some((way) => way.filter(Boolean).every((t) => boxes.some(([u]) => u === t)))) wrong.push("no words at the foot");
        if (mark && !boxes.some(([u]) => u === mark.told.mark)) wrong.push("no stamp");
        if (wrong.length) res[`${name} ${symbol} ${screen}`] = wrong; } };
      for (const symbol of ["BTCUSDT", "ETHUSDT"]) { for (const [name, state] of Object.entries(STATES)) look(name, symbol, state.room.facts); look("starting", symbol, CONFIG.waiting); for (const [name, mark] of Object.entries(MARKS)) look(name, symbol, STATES.none.room.facts, mark); }
      out(res);""".replace("PRICE", str(price)))
    # The scale's own numbers may meet under a price's label; everything else keeps apart.
    assert got == {}


def test_no_digit_of_the_smallest_letters_can_be_read_as_another():
    """A 9 that looks like a 3 is a wrong price. Three pixels of fifteen apart, at least."""
    got = run_room3d("""const { FONTS: { tiny } } = await R("font.js"), at = (c) => new Set(tiny.g[c][1].map(String)), off = (a, b) => [...at(a)].filter((p) => !at(b).has(p)).length + [...at(b)].filter((p) => !at(a).has(p)).length;
      const pairs = []; for (const a of "0123456789") for (const b of "0123456789") if (a < b) pairs.push([off(a, b), a + b]);
      out({ close: pairs.filter(([n]) => n < 3), mixed: ["39", "08", "mM", "wH", "mH", "wW"].map((p) => off(p[0], p[1])), wide: [..."mwMW"].map((c) => tiny.g[c][0]), digits: new Set([..."0123456789"].map((c) => tiny.g[c][0])).size });""")
    assert got["close"] == [] and min(got["mixed"]) >= 5
    assert min(got["wide"]) == 6 and got["digits"] == 1


def test_the_word_of_the_stamp_stands_in_the_middle_of_it_in_every_view():
    got = run_room3d(DRAWN + f"const BARS = {json.dumps(room_lab.scene_bars('calm', BTC))}, facts = {json.dumps(STATES['none']['room']['facts'], default=str)}, told = {json.dumps(judged(BTC, 'up', 'win', .0028)['room']['verdict'])};" + """
      const { chartData } = await R("feed.js"), { SHOTS, viewOf, panelsIn } = await R("cameras.js"), { PAL } = await R("palette.js"), now = Date.parse(BARS.at(-1).timestamp) + 60000, res = [];
      const data = chartData("BTCUSDT", facts, { told, stamped: true, stamp: true, call: null }, BARS, now), put = Sheet.prototype.put; let frame = null, letters = null, writing = false;
      const wrote = Sheet.prototype.text; Sheet.prototype.text = function (x, y, words, ...rest) { if (words === "RIGHT") { writing = true; letters = []; } const end = wrote.call(this, x, y, words, ...rest); if (words === "RIGHT") writing = false; return end; };
      Sheet.prototype.put = function (X, Y, w, h, ink) { if (writing) letters.push(Y); if (!letters && ink === "t7" && h > 20) frame = [Y, Y + h - 1]; return put.call(this, X, Y, w, h, ink); };
      for (const panel of [panels.get("chart1"), panelsIn(viewOf("btc", SHOTS.btc), panels).get("chart1")]) { frame = letters = null; paintScreen(surface, "chart1", data, panel); res.push([Math.min(...letters) - frame[0], frame[1] - Math.max(...letters)]); } out(res);""")
    assert all(abs(above - below) <= 5 for above, below in got), got      # the screens hang at a slant


def test_the_lowest_and_the_highest_stand_at_the_ends_of_one_bar():
    panels = {name: panel for name, panel in _extremes() if name in ("one coin", "six digits", "calm")}
    got = run_room3d(DRAWN + f"const cases = {json.dumps(panels)}, res = {{}};" + """
      for (const [name, all] of Object.entries(cases)) { drawn("day", all.day); res[name] = boxes.map(([t, x0, , , y1]) => [t, x0, y1]); } out(res);""")
    for name, boxes in got.items():
        assert not {"low", "high"} & {text for text, *_ in boxes}
        for row in (row for row in panels[name]["day"]["rows"] if "low" in row):
            (low, x0, y0), (high, x1, y1) = (next(b for b in boxes if b[0] == row[key]) for key in ("low", "high"))
            assert y0 == y1 and x1 > x0


def test_the_price_a_guess_is_measured_from_is_named_where_no_candle_stands():
    got = run_room3d(DRAWN + f"const BARS = {json.dumps(room_lab.scene_bars('calm', BTC))}, facts = {json.dumps(STATES['none']['room']['facts'], default=str)};" + """
      const { chartData } = await R("feed.js"), { SHOTS, viewOf, panelsIn } = await R("cameras.js"), { PAL } = await R("palette.js"), now = Date.parse(BARS.at(-1).timestamp) + 60000;
      const bytes = (hex) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16)).join(), body = new Set(["t6", "r5"].map((n) => bytes(PAL[n])));
      const under = [], write = Sheet.prototype.text; let ago = 0;
      Sheet.prototype.text = function (x, y, words, font, ...rest) { if (words === "start") { let hit = 0; const X = this.at(x), wide = this.px(this.width(words, font));
        for (let i = 0; i < wide; i++) for (let j = 1; j <= 5 * this.k; j++) { const o = ((this.row(X + i, y) - j) * 960 + X + i) * 4; hit += body.has([...surface.data.slice(o, o + 3)].join()); } under.push([ago, hit]); } return write.call(this, x, y, words, font, ...rest); };
      const seen = {};
      for (const [view, at, screen] of [["wide", panels, "chart1"], ["btc", panelsIn(viewOf("btc", SHOTS.btc), panels), "chart1"], ["eth", panelsIn(viewOf("eth", SHOTS.eth), panels), "chart2"]]) { seen[view] = 0; for (ago = 0; ago < 16; ago++) {
        const call = { direction: "up", made_at: new Date(now - ago * 60000).toISOString(), judge_at: new Date(now + (15 - ago) * 60000).toISOString() }, n = under.length;
        paintScreen(surface, screen, chartData("BTCUSDT", { ...facts, calls: { BTCUSDT: call } }, undefined, BARS, now), at.get(screen)); seen[view] += under.length - n; } }
      const without = under.length; paintScreen(surface, "chart1", chartData("BTCUSDT", facts, undefined, BARS, now)); out({ seen, bad: under.filter(([, hit]) => hit), without: under.length - without });""")
    assert got["bad"] == [] and got["without"] == 0
    assert min(got["seen"]["btc"], got["seen"]["eth"]) >= 10 and got["seen"]["wide"] >= 3


def test_a_verdict_changes_the_chart_the_grid_and_the_log_at_one_moment():
    """The state may know the end before the stream has told it, and the other way round."""
    before = room_lab.scene_state("calm", [{"at": 0, "calls": [[BTC, "up", .55, 16]]}], 0)
    after = json.loads(json.dumps(room_lab.scene_state("calm", [{"at": 0, "event": {
        "event_type": "signal_resolved", "severity": 25.0, "payload": {"direction": "up", "outcome": "win", "realized_return": .0028}}}], 0), default=str))
    panels = after["room"]["facts"]["panels"]
    panels["record"] = {**panels["record"], "marks": [*panels["record"]["marks"][1:], 1], "right": 99}
    got = story("""
      const see = () => { const { log, record } = page.feed().data; return [chart(1).verdict?.word ?? null, record.right, log.lines[0].said[0]]; };
      await ask("open"); await go(1); const res = { open: see() };
      await ask("after"); await go(2); res.state_first = see();
      tell("right"); await acted(); res.told = see(); await go(30); res.end = see(); out(res);""",
                states={"open": before, "after": after})
    assert got["open"] == got["state_first"] and got["open"][0] is None
    assert got["told"] == ["RIGHT", 99, "robot right: BTC"]
    assert got["end"] == [None, 99, "robot right: BTC"]


def test_a_stamp_does_not_wait_for_an_answer_that_never_comes():
    got = story("""
      await ask("btc_due"); await go(1); net["/world/state"] = () => new Promise(() => {}); tell("wrong");
      await go(2); const soon = chart(1).verdict; await go(2); await acted(); out([soon, chart(1).verdict, page.feed().data.log]);""")
    assert got[0] is None and got[1]["word"] == "WRONG" and got[1]["stamp"] is True
    assert got[2]["lines"][0]["said"] == ["robot wrong: BTC"]      # the event brought its own line


def test_a_judged_guess_keeps_its_place_on_the_chart_and_the_stamp_goes_first():
    got = story("""
      await ask("btc_due"); await go(1); net["/world/state"] = () => ok(STATES.none); tell("right"); await acted();
      const { judged, verdict, said } = chart(1), other = chart(2).verdict; await go(5.2); const later = chart(1); out({ words: [said[0], later.said[0]], judged, verdict, other, later: [later.judged, later.verdict.stamp], end: (await go(25), chart(1).verdict) });""")
    assert got["judged"]["up"] is True and got["judged"]["at"] and got["verdict"]["good"] is True
    # The stamp is the word alone; the foot says the rest, for as long as the verdict stands.
    assert got["words"][0] == ["Robot was right", "guessed up, it rose 0.28%"] == got["words"][1]
    assert got["other"] is None and got["later"] == [got["judged"], False] and got["end"] is None


def test_an_outage_keeps_what_is_still_true_and_drops_what_has_a_time():
    got = story("""
      const keep = STATES.none.room.facts.keeps, see = () => JSON.parse(JSON.stringify(page.feed().data)); const res = { before: see() };
      net["/world/state"] = () => { throw new Error("down"); }; asleep = (keep + 5) * 1000; await go(0.2); res.after = see();
      asleep = 400000; await go(0.2); res.late = see(); out(res);""")
    before, after, late = got["before"], got["after"], got["late"]
    assert after["bets"]["quiet"] and not before["bets"].get("quiet")
    assert [x["said"] for x in after["log"]["lines"]] == [x["said"] for x in before["log"]["lines"]]
    assert {x["when"] for x in after["log"]["lines"]} == {None}
    for same in ("record", "fear"):
        assert before[same] == after[same] == late[same]
    assert not any(row.get("quiet") for row in after["day"]["rows"])
    assert all(row["quiet"][0] == "no new price" for name in ("day", "swing") for row in late[name]["rows"])
    assert late["chart1"]["old"] is True and len(late["chart1"]["candles"]) > 20


def test_the_event_of_a_trade_or_a_move_is_no_verdict():
    assert "verdict" not in event("big_move", BTC, 13, direction="down").get("room", {})
