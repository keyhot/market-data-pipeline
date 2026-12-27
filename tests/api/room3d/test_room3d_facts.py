# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""What the 3D room's screens say (S24 T23, R1): only what is true now. An old price looks
old, also when nobody answers any more; a screen nobody feeds is off; and no number is on
any screen that Python or the stored bars did not give."""

import copy
import json
import re

import pytest

from tests.api.room3d.test_room3d_guesses import BARS, BTC, STATES, story
from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from tools import room_lab

pytestmark = needs_node

BEFORE_A_STATE = {"sign", "chart1", "chart2"}
# Every word that is written on the glass from now on, by screen.
READ = """
const { Sheet } = await R("sheet.js"), written = {}, write = Sheet.prototype.text;
Sheet.prototype.text = function (x, y, text, ...rest) { (written[this.panel.name] ??= []).push(String(text)); return write.call(this, x, y, text, ...rest); };
"""


def _old(name, detail="last one 23 min ago"):
    """`name` as Python words it when Bitcoin's newest bar is 23 minutes old."""
    state = copy.deepcopy(STATES[name])
    state["room"]["facts"]["screens"][BTC]["old"] = {
        "title": "PRICE", "value": "No new price", "short": "No new price", "tone": "neutral", "detail": detail}
    return state


def test_an_old_price_is_grey_and_says_since_when_and_a_guess_keeps_its_own_line():
    got = story("""
      const res = {}; for (const name of ["none", "old", "old_guess", "none"]) { await ask(name); await go(0.3); res[name] = { old: [chart(1).old, chart(2).old], words: words(1), guess: chart(1).guess, times: chart(1).times.map(([, w]) => w) }; }
      out(res);""", states={"old": _old("none"), "old_guess": _old("btc")})
    assert got["none"]["old"] == [False, False] and got["old"]["old"] == got["old_guess"]["old"] == [True, False]
    assert "No new price" in got["old"]["words"] and "last one 23 min ago" in got["old"]["words"]
    assert got["old"]["times"] == ["last one 23 min ago"] and "30 min ago" in got["none"]["times"]
    assert "guess: up" in got["old_guess"]["words"] and "No new price" not in got["old_guess"]["words"]


def test_a_page_that_hears_nothing_more_stops_calling_its_price_new():
    """Python's words were true when they were sent. Nobody can correct them now."""
    got = story("""
      const keeps = STATES.none.room.facts.screens.BTCUSDT.keeps, look = () => [chart(1).old, words(1)], res = { keeps };
      net["/world/state"] = () => { throw new Error("down"); };
      asleep = (keeps - 5) * 1000; await go(0.2); res.before = look(); asleep += 10000; await go(0.2); res.after = look();
      net["/world/state"] = () => ok(STATES.none); asleep = 0; await page.refresh(); await go(0.2); res.back = look(); out(res);""")
    assert 60 < got["keeps"] <= 255
    for name in ("before", "back"):
        assert got[name][0] is False and "No new price" not in got[name][1], name
    assert got["after"][0] is True and "No new price" in got["after"][1] and "for a few minutes" in got["after"][1]


def test_candles_that_stopped_are_history_and_a_bad_answer_leaves_them_to_grow_old():
    got = story("""
      await ask("btc"); await go(0.3); const res = [chart(1)];
      asleep = 6 * 60000; await ask("btc"); await go(0.3); res.push(chart(1));
      asleep = 0; bars = false; await ask("btc"); await page.feed().poll(); await go(0.3); res.push(chart(1));
      asleep = 6 * 60000; await ask("btc"); await go(0.3); res.push(chart(1)); out(res.map((c) => ({ ...c, candles: c.candles.length })));""")
    fresh, late, blip, outage = got
    assert fresh["old"] is False and fresh["candles"] > 20 and fresh["guess"]
    assert late["old"] is True and late["guess"] is None and late["times"] == []
    assert blip == fresh and outage == late                    # their own times say how old they are


def test_a_chart_that_never_had_a_candle_shows_pythons_price_and_no_guess_box():
    got = story("""
      bars = false; const { chartData } = await R("feed.js"); out(chartData("BTCUSDT", STATES.btc.room.facts, null, [], Date.now()));""")
    assert got["candles"] == [] and got["guess"] is None and got["note"] is None
    assert got["price"] == STATES["btc"]["room"]["facts"]["screens"][BTC]["value"]


def test_candles_are_five_minutes_by_the_clock_and_a_hole_stays_a_hole():
    got = run_room3d("""
      const { candlesOf } = await R("feed.js"), at = (m) => new Date(1.8e12 - 1.8e12 % 300000 + m * 60000).toISOString();
      const bar = (m, o, h, l, c, v = 1) => ({ timestamp: at(m), open: o, high: h, low: l, close: c, volume: v });
      const c = candlesOf([bar(0, 10, 12, 9, 11), bar(4, 11, 15, 11, 14, 3), bar(5, 14, 14, 13, 13), bar(20, 13, 13, 8, 9), { timestamp: "soon", open: 1 }, bar(21, null, 1, 1, 1)]);
      out([c.map(({ slot, ...rest }) => [slot - c[0].slot, ...Object.values(rest)]), candlesOf([])]);""")
    assert got == [[[0, 10, 15, 9, 14, 1], [1, 14, 14, 13, 13, 0.25], [4, 13, 13, 8, 9, 0.25]], []]


@pytest.mark.parametrize("bad", [{"open": 0, "high": 0, "low": 0, "close": 0}, {"low": 0}, {"close": -3}, {"open": None}])
def test_a_bar_without_a_real_price_is_left_out(bad):
    """A price of 0 broke the scale of the chart, and with it the picture."""
    got = run_room3d("""
      const { candlesOf, chartData } = await R("feed.js"), { paintScreen } = await R("screens.js"), { Surface } = await R("sheet.js"), { hangPanels, panels } = await R("panels.js"); hangPanels();
      const bar = (i, more = {}) => ({ timestamp: new Date(i * 60000).toISOString(), open: 10, high: 12, low: 9, close: 11, volume: 1, ...more }), good = [0, 1, 2, 3, 4, 5].map((i) => bar(i)), now = 8 * 60000, see = (bars) => { const data = chartData("BTCUSDT", null, undefined, bars, now); paintScreen(new Surface(960, 480), "chart1", data, panels.get("chart1")); return data; };
      out([JSON.stringify(see([...good, bar(6, BAD)])) === JSON.stringify(see(good)), candlesOf([bar(6, BAD)]), see([bar(6, BAD)]).price, see(good).price]);""".replace("BAD", json.dumps(bad)))
    assert got == [True, [], None, "11.00"]


def test_a_price_above_nothing_never_reads_as_nothing():
    prices = [97412.4, 3500.26, 12.3, 1, 0.5, 0.1, 0.0999996, 0.012, 0.0004567, 0.0000123, 4.5e-8, 1e-9, 3e-13]
    got = run_room3d(f"""const {{ money }} = await R("screens.js"); out([...{json.dumps(prices)}, 0].map((n) => money(n)));""")
    assert got[:6] == ["97,412", "3,500.3", "12.30", "1.00", "0.5000", "0.1000"] and got[-1] == "0.0000"
    for price, text in zip(prices, got, strict=False):
        assert float(text.replace(",", "")) == pytest.approx(price, rel=0.006)
    assert got[9] == "0.0000123"


@pytest.mark.parametrize("path", ["/world/state", "/bars/BTCUSDT", "/world/heartbeat"])
@pytest.mark.parametrize("stuck", ["answer", "body"])
def test_a_question_that_is_never_answered_is_given_up_after_ten_seconds(path, stuck):
    got = run_room3d("""
      let open = 0, most = 0, asked = 0; const hang = (signal) => new Promise((_, no) => { asked++; open++; most = Math.max(most, open); signal?.addEventListener("abort", () => { open--; no(new Error("aborted")); }); });
      for (const s of ["BTCUSDT", "ETHUSDT"]) net["/bars/" + s] = () => ok({ bars: [] });
      net[PATH] = ({ signal }) => STUCK === "answer" ? hang(signal) : { ok: true, status: 200, json: () => hang(signal), text: () => hang(signal) };
      await load(); await clock.advance(131000); const during = [asked > 2, most];
      net[PATH] = () => ok(PATH === "/world/state" ? { symbols: {}, prices: {} } : { bars: [] }); await clock.advance(61000); const left = timers.size, frames = window.__world3d.stats().frames; await clock.advance(1000);
      out({ during, open, failed: window.__roomFailed ?? null, draws: window.__world3d.stats().frames > frames });""".replace("PATH", json.dumps(path)).replace("STUCK", json.dumps(stuck)))
    assert got == {"during": [True, 1], "open": 0, "failed": None, "draws": True}


def test_without_a_room_block_the_window_keeps_its_weather_and_hour():
    got = story("""
      const see = () => { const { weather, shares, wears } = page.air(); return JSON.stringify([weather.now, shares.map((s) => Math.round(s * 100)), wears]); };
      STATES.none.room.weather = STATES.storm.room.weather; STATES.none.room.time = STATES.storm.room.time; await page.refresh(); await go(120); const before = see();
      net["/world/state"] = () => ok({ ...STATES.none, room: undefined }); await page.refresh(); await go(60); out([before, see(), page.air().weather.now.wet]);""",
                states={"storm": room_lab.scene_state("calm", [{"at": 0}], 0) | {"room": {"weather": {"kind": "storm", "intensity": 1}, "time": {"mix": {"night": 0, "dawn": 0, "day": 1, "dusk": 0}, "phase": "day", "hour": 12}}}})
    assert got[0] == got[1] and got[2] > 0


def test_a_room_without_a_state_says_that_it_starts_up_and_shows_no_number():
    got = run_room3d(READ + """
      net["/world/state"] = () => ({ ok: false, status: 404, text: async () => "" });
      await load(); await clock.advance(1000); out(written);""")
    assert set(got) == BEFORE_A_STATE
    assert not re.search(r"\d", " ".join(sum(got.values(), [])))
    for chart, coin in (("chart1", "Bitcoin"), ("chart2", "Ethereum")):
        assert "Robot is starting up" in got[chart] and coin in got[chart]


def test_every_number_on_a_screen_was_given():
    """Python's facts and the bars, or a price level of the scale between them."""
    got = story("""
      net["/world/state"] = () => ok({ ...STATES.btc, room: null }); await page.refresh(); await go(1);
      for (const name in written) delete written[name];
      await ask("btc"); await go(1); out(written);""".replace("net", READ + "net", 1))
    facts = json.dumps(STATES["btc"]["room"]["facts"])
    fixed = {"1 bar = 5 min", "30 min ago", "90 min ago"}
    seen = 0
    for name, coin in (("chart1", BTC), ("chart2", "ETHUSDT")):
        closes = {f"{b['close']:,.{d}f}" for b in BARS[coin] for d in (0, 1)}
        low, high = min(b["low"] for b in BARS[coin]), max(b["high"] for b in BARS[coin])
        for text in got.get(name, []):
            if not re.search(r"\d", text) or text in fixed or text in closes:
                continue
            seen += 1
            level = re.fullmatch(r"[\d,]+(\.\d+)?", text) and float(text.replace(",", ""))
            assert text in facts or level and low * .999 < level < high * 1.001 and level % 5 == 0, text
    assert seen >= 4
    # The smaller screens have not one number of the page's own.
    said = json.loads(json.dumps(STATES["btc"]["room"]["facts"]["panels"]))
    given = {str(v) for v in _leaves(said)}
    given |= {str(v).split()[0] for v in given}              # "14 min" is written in two pieces
    small = [(name, text) for name in got if name in said for text in got[name] if re.search(r"\d", text)]
    assert not [pair for pair in small if pair[1] not in given and pair[1].removesuffix(" wrong") not in given]
    assert {name for name, _ in small} >= {"log", "day"}


def _leaves(value):
    for part in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from _leaves(part)
    if not isinstance(value, (dict, list)):
        yield value


def test_a_screen_without_data_is_off_and_one_that_knows_nothing_gives_no_light():
    got = story("""
      const lit = () => ({ ...page.picture().gain }); await ask("btc"); await go(0.5); const res = [lit()]; await ask("unknown"); await go(0.5); res.push(lit());
      net["/world/state"] = () => ok({ ...STATES.btc, room: null }); await page.refresh(); await go(0.5); const { SCREENS, paintScreen } = await R("screens.js"), { Surface } = await R("sheet.js"), { PAL } = await R("palette.js");
      const surface = new Surface(960, 480), inks = {}; const fill = surface.fill.bind(surface); let name;
      surface.fill = (x, y, w, h, ink) => { (inks[name] ??= new Set()).add(ink); fill(x, y, w, h, ink); };
      const data = page.feed().data, off = SCREENS.filter((n) => !data[n]); for (name of off) paintScreen(surface, name, null);
      out({ off, inks: Object.values(inks).map((s) => [...s].sort()), gain: [...res, lit()] });""", states={"unknown": _unknown()})
    assert set(got["off"]) == {"record", "day", "swing", "bets", "log", "fear", "trades"}
    assert all(inks == ["k0", "k1"] for inks in got["inks"])
    dark = [{n for n, g in gain.items() if g == 0} for gain in got["gain"]]
    assert dark == [set(), {"record", "trades"}, {"record", "log", "trades"}]


def _unknown():
    """Nobody could read the robot's guesses or the trader's trades."""
    state = copy.deepcopy(STATES["btc"])
    for name in ("record", "trades"):
        state["room"]["facts"]["panels"][name] = {"title": name, "quiet": ["not known now"]}
    return state


def test_the_labs_still_is_nowhere_near_the_page():
    """Its numbers are invented. No page asks for them and no module knows them."""
    assert (room_lab.REPO / "api" / "static") not in room_lab.STILL.parents
    invented = [t for t in ("97412", "97,412", "3422.6", "96,850", "4.2M", "+$184", "95880")]
    for path in (room_lab.REPO / "api" / "static" / "world3d").glob("*.js"):
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(), flags=re.S)
        assert not [t for t in invented if t in code], path.name


def test_the_stopwatch_runs_out_for_the_block_once_and_only_in_what_it_takes_back():
    got = run_room3d("""
      const { makeTrust } = await R("fresh.js"); let t = 0; const w = makeTrust({ now: () => t * 1000 }), res = [];
      const facts = { keeps: 100, later: { log: ["late"], calls: {}, boards: { last_verdict: "late" } }, log: ["new"], calls: { A: 1 }, strip: "s", boards: { last_verdict: "new", desk: "d" }, screens: {} };
      w.heard(facts); for (const at of [0, 100, 101, 102]) { t = at; res.push([w.tick(), w.faced(facts)]); }
      w.heard(facts); res.push([w.tick(), w.faced(facts)]);
      const old = { screens: {}, log: ["x"] }; w.heard(old); t = 1e6; out({ res, facts, untold: [w.tick(), w.faced(old)] });""")
    facts = got["facts"]
    assert [tick for tick, _ in got["res"]] == [False, False, True, False, False]
    assert all(got["res"][i][1] == facts for i in (0, 1, 4))
    late = got["res"][2][1]
    assert (late["log"], late["calls"]) == (["late"], {})
    assert late["boards"] == {"last_verdict": "late", "desk": "d"} and late["strip"] == "s"
    assert got["untold"] == [False, {"screens": {}, "log": ["x"]}]      # no shelf life sent


def test_the_stopwatch_runs_out_per_coin_once_and_starts_again_with_an_answer():
    got = run_room3d("""
      const { makeTrust } = await R("fresh.js"); let t = 0; const w = makeTrust({ now: () => t * 1000 }), res = [];
      const facts = { screens: { A: { keeps: 100, later: "late", old: null }, B: { keeps: 200, later: "late", old: null } } };
      const see = (at) => { t = at; res.push([at, w.tick(), Object.values(w.faced(facts).screens).map((s) => s.old)]); };
      const none = [w.tick(), w.faced(null)]; w.heard(facts); for (const at of [0, 99, 100, 101, 102, 201, 900]) see(at);
      w.heard(facts); see(900); see(700); w.heard({}); out({ res, none, kept: facts.screens.A.old, bare: w.tick() });""")
    assert got["none"] == [False, None] and got["bare"] is False and got["kept"] is None
    fresh, one, both = [None, None], ["late", None], ["late", "late"]
    assert got["res"] == [
        [0, False, fresh], [99, False, fresh], [100, False, fresh],
        [101, True, one], [102, False, one], [201, True, both],
        [900, False, both], [900, False, fresh],
        [700, True, one]]                   # a clock that was put back is not trusted
