# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""The robot's guess and its verdict on the 3D room's glass (S24 T33, R1): one is there
from the first answer that has it until it is judged, and is said to be right or wrong
when Python says so and never otherwise. Guesses arrive the way the page gets them
(`/world/state`), verdicts too (the EventSource); words, moods and tones are the real ones.
The robot acts each of
them out first (test_room3d_live.py); here its time is played at once, so that what is
on the glass afterwards can be read."""

import json
from datetime import timedelta

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import needs_node, run_world
from tools import room_lab
from world.public import stage_event

pytestmark = needs_node

BTC, ETH = "BTCUSDT", "ETHUSDT"
# `ask(state)`: Python's next answer, fetched there and then. `tell(event)`: one on the live
# stream. `go(s)`: the page's own loop. `acted()`: the robot has acted what it had to. `words(chart)`: every way its foot may be worded.
STORY = """
const T0 = __NOW__; let asleep = 0; Date.now = () => T0 + asleep + clock.now;
const STATES = __STATES__, EVENTS = __EVENTS__, BARS = __BARS__;
let bars = true;
for (const s of ["BTCUSDT", "ETHUSDT"]) net["/bars/" + s] = () => bars ? ok({ bars: BARS[s] }) : ({ ok: false, status: 503, text: async () => "" });
net["/world/state"] = () => ok(STATES.none);
await load();
const page = window.__world3d;
const ask = async (state) => { net["/world/state"] = () => ok(STATES[state]); await page.refresh(); await acted(); };
const played = () => { for (let i = 0; i < 2000 && page.live().job; i++) { page.live().tick(1 / 15); page.robot().tick(1 / 15, false); } };
const acted = async () => { await clock.advance(200); played(); await clock.advance(100); };
const tell = (event) => sources[0].onmessage({ data: JSON.stringify(EVENTS[event]) });
const go = (s) => clock.advance(s * 1000);
const chart = (n) => page.feed().data["chart" + n], words = (n) => JSON.stringify(chart(n).said);
await go(0.5);
"""


def state(*calls, scene="calm"):
    """`/world/state` with these guesses open: (symbol, direction, minutes ago)."""
    return room_lab.scene_state(scene, [{"at": 0, "calls": [[s, d, 0.55, ago] for s, d, ago in calls]}], 0)


def event(kind, symbol=None, severity=1.0, *, at=1, **payload):
    """One live event as the stream sends it, about a moment `at` minutes ago. It keeps its
    date: `story` sets the page's clock to the same moment."""
    when = room_lab.FIXED_NOW - timedelta(minutes=at)
    return stage_event({"id": 7, "event_type": kind, "symbol": symbol, "severity": severity,
                        "occurred_at": when, "payload": payload}, now=room_lab.FIXED_NOW)


def judged(symbol, direction, outcome, move, severity=25.0, at=1):
    return event("signal_resolved", symbol, severity, at=at, direction=direction, outcome=outcome, realized_return=move)


STATES = {
    "none": state(), "btc": state((BTC, "up", 2)), "btc_old": state((BTC, "up", 9)),
    "btc_due": state((BTC, "up", 16)), "eth": state((ETH, "down", 2)),
    "btc_next": state((BTC, "down", 1)),
}
EVENTS = {
    "right": judged(BTC, "up", "win", 0.0028), "wrong": judged(BTC, "up", "loss", -0.0028),
    "wrong_late": judged(BTC, "up", "loss", -0.0028, 60.0, at=12), "drop_late": event("big_move", ETH, 13, at=12, **{"return": -0.05}),
    "void": event("signal_resolved", BTC, direction="up", outcome="void"),
    "contradicts": judged(BTC, "up", "win", -0.0028),
    "storm": event("big_move", ETH, 13, direction="down", return_pct=-5.0),
    "gain": event("trader_closed", None, 1, swing_pct=0.6, profit_pct=-3.0), "loss": event("trader_closed", None, 1, swing_pct=-0.6, profit_pct=3.0),
    "drop": event("big_move", ETH, 13, **{"return": -0.05}), "rise": event("big_move", BTC, 13, **{"return": 0.031}),
    "small": event("big_move", BTC, 5, **{"return": -0.01}), "tiny": event("big_move", BTC, 0.1, **{"return": 0.001}),
    "flat": event("trader_closed", None, 1, swing_pct=0.0, profit_pct=3.0),
}
BARS = {s: room_lab.scene_bars("calm", s) for s in (BTC, ETH)}


def story(body: str, states=None, *, unseen=False, **kw):
    """`unseen`: the page opens while its scene is not on program, so nothing is drawn yet."""
    given = ("clock.raf = false;" if unseen else "") + STORY.replace("__NOW__", str(int(room_lab.FIXED_NOW.timestamp() * 1000)))
    for name, value in {"__STATES__": STATES | (states or {}), "__EVENTS__": EVENTS, "__BARS__": BARS}.items():
        given = given.replace(name, json.dumps(value, default=str))
    return run_room3d(given + body, **kw)


def test_a_guess_is_on_its_coins_chart_and_no_other_and_time_goes_down():
    got = story("""
      const res = {}; for (const name of ["none", "btc", "btc_old", "eth"]) { await ask(name); await go(0.3); res[name] = [1, 2].map((n) => ({ words: words(n), guess: chart(n).guess })); }
      out(res);""")
    assert "no guess right now" in got["none"][0]["words"] and got["none"][0]["guess"] is None
    first, later = got["btc"][0], got["btc_old"][0]
    assert "guess: up" in first["words"] and "answer in 13 min" in first["words"] and "answer in 6 min" in later["words"]
    assert first["guess"]["up"] is True and first["guess"]["to"] - first["guess"]["from"] == 3        # a quarter of an hour, five minutes a candle
    assert got["btc"][1]["guess"] is None and "no guess" in got["btc"][1]["words"]
    assert got["eth"][1]["guess"]["up"] is False and got["eth"][0]["guess"] is None


def test_a_guess_stands_at_the_price_it_was_made_at_or_at_none():
    """The line across the chart is a price: without a bar from that minute there is none."""
    made = [b for b in BARS[BTC] if b["timestamp"] <= STATES["btc"]["room"]["facts"]["calls"][BTC]["made_at"]][-1]
    got = story("""
      const { guessOf } = await R("feed.js"), call = STATES.btc.room.facts.calls.BTCUSDT;
      await ask("btc"); await go(0.3); out([chart(1).guess.at, guessOf(call, BARS.BTCUSDT.slice(0, 60)).at, guessOf(call, []).at, guessOf({ ...call, direction: "void" }, BARS.BTCUSDT), guessOf(null, [])]);""")
    assert got == [made["close"], None, None, None, None]


@pytest.mark.parametrize("name, tone, says", [("right", "good", "right"), ("wrong", "bad", "wrong")])
def test_a_verdict_is_told_in_its_tone_and_the_room_asks_for_the_facts(name, tone, says):
    got = story("""
      await ask("btc_due"); await go(1); const before = words(1), asked = calls.length;
      net["/world/state"] = () => ok(STATES.none); tell(NAME); await acted();
      const at_once = [words(1), chart(1).tone, chart(1).guess, chart(2).tone];
      await go(60); out({ before, at_once, asked: calls.slice(asked).some((c) => c.url === "/world/state?room=1" && c.at < calls[asked].at + 1000), end: [words(1), chart(1).tone] });
    """.replace("NAME", json.dumps(name)))
    assert says not in got["before"].replace("right now", "")
    words, tone_told, guess, other = got["at_once"]
    assert says in words and tone_told == tone and guess is None and other is None
    assert got["asked"] and "no guess right now" in got["end"][0] and got["end"][1] is None


@pytest.mark.parametrize("name", ["void", "contradicts", "storm", None])
def test_without_a_plain_result_from_python_nothing_is_said_to_be_right_or_wrong(name):
    got = story("""
      await ask("btc_due"); await go(1); if (NAME) tell(NAME); await ask("none"); const seen = new Set(), tones = new Set();
      for (let i = 0; i < 80; i++) { await go(0.5); seen.add(words(1)); tones.add(chart(1).tone); }
      out({ seen: [...seen], tones: [...tones], end: words(1) });
    """.replace("NAME", json.dumps(name)))
    assert got["tones"] == [None]
    assert not any("right" in w.replace("right now", "") or "wrong" in w for w in got["seen"])
    assert any("checking now" in w for w in got["seen"]) and "no guess right now" in got["end"]


def test_the_next_guess_waits_until_the_verdict_has_been_seen():
    got = story("""
      await ask("btc_due"); await go(1); net["/world/state"] = () => ok(STATES.btc_next); tell("wrong"); await go(3); const still = words(1);
      await go(30); out({ still, then: words(1), up: chart(1).guess.up });""")
    assert "wrong" in got["still"] and "guess: " not in got["still"]
    assert "guess: down" in got["then"] and got["up"] is False


def test_the_pixi_room_reacts_to_every_trade_and_verdict_as_it_always_did():
    """Its reaction comes from the registry by `reactionFor`, which must not see the key."""
    events = {name: EVENTS[name] for name in ("gain", "loss", "flat", "right", "wrong")}
    got = run_world("""
      const { reactionFor } = await W("rules.js"); const events = __EVENTS__;
      const pick = (e) => { const r = reactionFor(e); return [r.mood, r.animation]; };
      console.log(JSON.stringify(Object.fromEntries(Object.entries(events).map(([k, e]) => { const { room, ...plain } = e; return [k, [Boolean(room), pick(e), pick(plain)]]; }))));
    """.replace("__EVENTS__", json.dumps(events, default=str)))
    assert got["gain"][0] and got["loss"][0] and got["right"][0]
    for name, (_, with_key, without) in got.items():
        assert with_key == without, name
    assert got["gain"][1] == got["loss"][1] == got["flat"][1] == ["weighing", "turn"]


def test_the_light_of_a_verdict_comes_with_its_stamp_and_any_other_events_at_once():
    """Before the stamp the light would give the end away, red or not."""
    got = story("""
      const lit = [], air = page.air(), happens = air.happens; air.happens = (event) => { lit.push(event.event_type); return happens(event); };
      await ask("btc_due"); await go(1); tell("wrong"); await clock.advance(200); const before = [...lit];
      played(); const stamped = [...lit]; played(); await go(1); tell("storm"); out({ before, stamped, then: lit });""")
    assert got == {"before": [], "stamped": ["signal_resolved"], "then": ["signal_resolved", "big_move"]}


@pytest.mark.parametrize("answers", [True, False])
def test_a_verdict_that_comes_too_late_is_told_by_the_chart_alone_and_the_next_guess_is_let_in(answers):
    """It is dated by the minute it was due, so one missed run of the resolver makes it old."""
    got = story("""
      await ask("btc_due"); await go(1); net["/world/state"] = () => ANSWERS ? ok(STATES.btc_next) : new Promise(() => {}); tell("wrong_late"); await go(4);
      const first = { word: chart(1).verdict?.word, says: words(1), log: page.feed().data.log.lines[0].said[0], job: page.live().job?.story ?? null, light: page.air().light.beacon, moment: page.trader().moment };
      net["/world/state"] = () => ok(STATES.btc_next); await go(110); out({ first, says: words(1), up: chart(1).guess?.up, held: page.guesses().coins.get("BTCUSDT").coming });
    """.replace("ANSWERS", json.dumps(answers)))
    first = got["first"]
    assert first["word"] == "WRONG" and "checking now" not in first["says"] and first["log"] == "robot wrong: BTC"
    assert first["job"] is None and first["light"] == 0 and first["moment"] is None
    assert "guess: down" in got["says"] and got["up"] is False and got["held"] is None


def test_an_event_that_comes_too_late_lights_nothing_and_is_not_said():
    got = story("""await ask("none"); await go(1); tell("drop_late"); await go(1); out([page.air().light.beacon, page.air().light.glow, chart(2).alert, page.live().job]);""")
    assert got == [0, 0, False, None]
