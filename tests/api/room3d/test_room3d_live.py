# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 R3: who does what, and when. The real live.js, trader.js and puppet.js on a clock."""

import json

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from world.reactions import ANIMATIONS, MOODS

pytestmark = needs_node

# A robot that takes a moment to get anywhere and writes down what it is told.
STAGE = """
const L = await R("live.js"), log = [], coins = { BTCUSDT: "chart1", ETHUSDT: "chart2" };
let t = 0, busy = 0;
const robot = { place: "home", face: null, on: null };
const say = (what, arg) => log.push([Math.round(t * 10) / 10, what, arg]);
Object.assign(robot, {
  goTo: (p) => { if (p !== robot.place) { busy = p === "chart2" || robot.place === "chart2" ? 4 : 1; robot.place = p; say("goTo", p); } }, turnTo: (n) => { busy = Math.max(busy, .5); say("turnTo", n); },
  lookAt: (n) => say("lookAt", n), hold: (n) => say("hold", n), carry: (n) => say("carry", n), once: (n) => say("once", n),
  pointAt: (n) => { robot.on = n; if (n) say("pointAt", n); }, mood: (n) => { if (n !== robot.face) say("mood", n); robot.face = n; } });
Object.defineProperty(robot, "there", { get: () => busy <= 0 }); Object.defineProperty(robot, "pointing", { get: () => Boolean(robot.on) });
const near = { on: false }, trader = { glance: () => say("trader", "glance") }, opened = [], close = [];
const ended = [], live = L.makeLive({ robot, trader, chartOf: (s) => coins[s] ?? null, wall: () => 1e12 + t * 1000, open: () => opened, soon: () => close,
  judged: (symbol, told) => ({ reveal: () => say("reveal", symbol), stamp: () => say("stamp", symbol), late: () => say("late", symbol) }),
  watched: () => near.on, notify: (how, job) => { if (!["start", "moment", "told"].includes(how)) ended.push([how, job.story ?? job.idle ?? job.about]); } });
const go = (seconds) => { for (let i = 0; i < Math.round(seconds * 30); i++) { t += 1 / 30; busy -= 1 / 30; live.tick(1 / 30); } };
const ev = (event_type, symbol, severity, more = {}) => ({ event_type, symbol, severity, occurred_at: new Date(1e12 + t * 1000).toISOString(), payload: {}, ...more });
const verdict = (symbol, good) => ev("signal_resolved", symbol, 28, { payload: { outcome: good ? "win" : "loss" }, room: { verdict: { tone: good ? "good" : "bad", mood: "alert" } } });
const guess = (symbol) => ({ story: "guess", symbol, mood: "focused", tier: 0, draw: () => say("draw", symbol), late: () => say("late", symbol) });
const whats = (what) => log.filter((one) => one[1] === what).map((one) => one[2]), when = (what, arg) => log.find((one) => one[1] === what && (arg === undefined || one[2] === arg))?.[0];
"""
BIG = 14          # severity of a big_move at tier 3; 9 is tier 2, 5 tier 1 (world/state.py)


def stage(body: str):
    return run_room3d(STAGE + body)


def test_a_guess_is_thought_over_shown_and_left():
    got = stage("""live.story(guess("BTCUSDT")); go(40);
      out({ order: ["think"].map((n) => when("hold", n)).concat(when("goTo", "chart1"), when("pointAt"), when("draw"), when("goTo", "home")), place: robot.place, ended, drawn: whats("draw").length, face: robot.face });""")
    order = got["order"]
    assert None not in order and order == sorted(order) and len(set(order)) == 5
    assert got["place"] == "home" and got["ended"] == [["end", "guess"]] and got["drawn"] == 1 and got["face"] == "calm"


@pytest.mark.parametrize("good", [True, False])
def test_the_stamp_comes_first_and_then_the_reaction(good):
    got = stage(f"""live.react(verdict("BTCUSDT", {json.dumps(good)})); go(40);
      out({{ log, before: log.filter((one) => one[0] < when("stamp")), ended, place: robot.place, glance: when("trader"), stamp: when("stamp"),
             raise: when("hold", "raise") ?? null, slump: when("hold", "slump") ?? null, trader: when("lookAt", "trader") ?? null }});""")
    # Before the stamp nothing of it gives the end away.
    told = [one for one in got["before"] if one[1] in ("hold", "once") and one[2] not in ("stand",)]
    assert told == [] and {one[2] for one in got["before"] if one[1] == "mood"} <= {"alert"}
    assert got["glance"] == got["stamp"]
    if good:
        assert got["raise"] > got["stamp"] and got["slump"] is None and got["trader"] is None
    else:
        assert got["raise"] is None and got["stamp"] < got["slump"] < got["trader"]
    assert got["ended"] == [["end", "verdict"]] and got["place"] == "home"


def test_the_far_chart_is_walked_to_once_in_three_minutes_whatever_asks():
    got = stage("""for (let i = 0; i < 40; i++) { live.react(ev("big_move", "ETHUSDT", 14)); live.story(guess("ETHUSDT")); go(20); }
      out({ walks: log.filter((one) => one[1] === "goTo" && one[2] === "chart2").map((one) => one[0]), points: whats("pointAt").filter((n) => n === "chart2").length, looks: whats("turnTo").filter((n) => n === "chart2").length });""")
    walks = got["walks"]
    assert len(walks) >= 4 and all(b - a >= 180 for a, b in zip(walks, walks[1:], strict=False))
    # In between it turns to the chart from where it is, and does not reach across a screen.
    assert got["points"] <= 2 * len(walks) < got["looks"]


def test_a_guess_for_the_far_chart_is_made_from_home():
    """Walked to, its legs left the picture and its back was all a close-up could show."""
    got = stage("""const by = live.stand(guess("BTCUSDT")), far = live.stand(guess("ETHUSDT")); live.story(guess("ETHUSDT")); go(30); const calm = [...log]; log.length = 0;
      robot.goTo("rack"); busy = 0; log.length = 0; live.story(guess("ETHUSDT")); go(30);
      const all = (list) => list.map(([, what, arg]) => what + " " + arg); out({ near: by, far, calm: all(calm), rack: all(log), at: [when("goTo", "home"), when("hold", "think"), when("draw")], big: live.stand({ symbol: "ETHUSDT", tier: 3 }), place: robot.place });""")
    assert got["near"] == "chart1" and got["far"] == "home" and got["big"] == "chart2"
    for acted in (got["calm"], got["rack"]):
        assert not {"goTo chart2", "pointAt chart2"} & set(acted)
        assert acted.index("turnTo chart2") < acted.index("hold think") < acted.index("draw ETHUSDT") and "lookAt chart2" in acted
    assert got["at"] == sorted(got["at"]) and got["place"] == "home"


@pytest.mark.parametrize("close", [False, True])
def test_seen_close_by_the_arm_is_down_before_the_guess_is_written(close):
    """There it lies across the words at the chart's foot."""
    got = stage(f"""near.on = {json.dumps(close)}; live.story(guess("BTCUSDT")); let up = null; const seen = []; for (let i = 0; i < 900; i++) {{ go(1 / 30); if (robot.pointing) up ??= t; else if (up && !seen.length) seen.push(t); }}
      out({{ up, down: seen[0], draw: when("draw") }});""")
    if close:
        assert got["up"] + .7 < got["down"] <= got["draw"] - 1.3
    else:
        assert got["up"] < got["draw"] < got["down"] - 2


def test_a_fall_is_told_with_an_alarmed_face_and_a_rise_is_not():
    got = stage("""const faceAt = (severity, moved) => { live.react(ev("big_move", "BTCUSDT", severity, { payload: { return: moved } })); go(1); const face = robot.face; go(60); return face; };
      out([faceAt(14, -.05), faceAt(9, -.03), faceAt(5, -.01), faceAt(14, .05)]);""")
    assert got == ["alarmed", "alarmed", "startled", "startled"]


def test_after_a_wrong_guess_it_does_not_smile_for_a_while():
    got = stage("""const after = (good, base) => { live.feel(base); live.react(verdict("BTCUSDT", good)); let i = 0; while (live.job && i++ < 2000) go(1 / 30); const at = t, faces = [robot.face]; go(1); live.feel(base); go(9); faces.push(robot.face); while (t < at + 21) go(1 / 30); faces.push(robot.face); go(100); return faces; };
      out({ wrong: after(false, "calm"), right: after(true, "calm"), low: after(false, "dejected") });""")
    assert got == {"wrong": ["focused", "focused", "calm"], "right": ["calm"] * 3, "low": ["dejected"] * 3}


def test_an_arm_that_has_pointed_comes_down_at_its_side():
    """Folded in first it went a third of a metre up, over its head and through the chart."""
    got = run_room3d("""const { buildRoom } = await R("room.js"), P = await R("puppet.js"), built = buildRoom(), robot = P.makePuppet(built.robot), hand = built.robot.joints.wrist[1], at = new THREE.Vector3();
      const go = (s) => { const out = []; for (let i = 0; i < s * 30; i++) { robot.tick(1 / 30); out.push(hand.getWorldPosition(at).y); } return out; };
      robot.goTo("chart1"); go(6); robot.turnTo("chart1"); go(2); robot.pointAt("chart1"); go(6); const up = robot.pointing, y = hand.getWorldPosition(at).y; robot.pointAt(null); const down = go(4); out({ up, y, top: Math.max(...down), end: down.at(-1) });""")
    assert got["up"] and got["top"] <= got["y"] + .2 and got["end"] < got["y"] - .5


def test_what_is_old_is_not_acted_and_the_bigger_one_wins():
    got = stage("""
      const old = live.react({ ...ev("big_move", "BTCUSDT", 14), occurred_at: new Date(1e12 - 481000).toISOString() }), idle = live.job;
      const small = live.react(ev("big_move", "BTCUSDT", 5)), tiers = [live.job.tier]; go(.5);
      const big = live.react(ev("big_move", "ETHUSDT", 14)); tiers.push(live.job.tier); go(.5);
      const less = live.react(ev("big_move", "BTCUSDT", 5)), none = live.react(ev("big_move", "BTCUSDT", .1)); go(60);
      out({ old, idle, small, big, less, none, tiers, ended });""")
    assert got["old"] == "stale" and got["idle"] is None
    assert [got[k] for k in ("small", "big", "less", "none")] == ["start", "start", "wait", "drop"]
    assert got["tiers"][1] > got["tiers"][0]
    # What waited too long is not shown after all.
    assert got["ended"] == [["cut", "big_move"], ["stale", "big_move"], ["end", "big_move"]]


def test_one_story_at_a_time_verdicts_first_and_nothing_cuts_a_verdict():
    got = stage("""live.react(verdict("BTCUSDT", false)); go(1); live.story(guess("BTCUSDT")); live.react(verdict("ETHUSDT", true));
      const cut = live.react(ev("big_move", "BTCUSDT", 14)); go(70); out({ cut, ended: ended.filter(([, what]) => what !== "big_move"), stamps: whats("stamp") });""")
    assert got["cut"] == "wait" and got["stamps"] == ["BTCUSDT", "ETHUSDT"]
    assert got["ended"] == [["end", "verdict"], ["end", "verdict"], ["end", "guess"]]


def test_a_guess_that_is_cut_short_is_ended_by_its_chart():
    got = stage("""live.story(guess("BTCUSDT")); go(1); live.react(ev("big_move", "ETHUSDT", 14)); const late = whats("late"); go(60); out({ late, ended });""")
    assert got["late"] == ["BTCUSDT"] and got["ended"] == [["cut", "guess"], ["end", "big_move"]]


def test_a_losing_streak_stays_on_its_face_and_in_its_shoulders():
    got = stage("""live.feel("dejected"); go(5); const low = [robot.face, whats("carry").at(-1)]; live.react(ev("big_move", "BTCUSDT", 5)); go(40);
      const after = robot.face; live.feel("calm"); out({ low, after, then: [robot.face, whats("carry").at(-1)] });""")
    assert got == {"low": ["dejected", "low"], "after": "dejected", "then": ["calm", "stand"]}


def test_a_quiet_hour_has_a_few_calm_things_in_it():
    got = stage("""go(3600); out({ ended: ended.map(([, what]) => what), place: robot.place, walks: whats("goTo").length, points: whats("pointAt").length });""")
    assert set(got["ended"]) == {"rack", "window", "hand", "trader", "desk"}
    assert 15 < len(got["ended"]) < 45 and got["points"] == 0 and got["place"] == "home"


def test_while_a_guess_waits_it_looks_at_the_minutes_and_more_often_near_the_end():
    got = stage("""opened.push("BTCUSDT"); go(300); const early = whats("lookAt").filter((n) => n === "chart1").length; close.push("BTCUSDT"); go(300);
      out([early, whats("lookAt").filter((n) => n === "chart1").length - early]);""")
    assert 3 <= got[0] <= 8 and got[1] >= 2 * got[0]


def test_every_animation_and_mood_of_python_has_a_body_and_a_face():
    got = run_room3d("""const L = await R("live.js"), F = await R("robot_faces.js"), P = await R("puppet.js");
      out({ react: Object.fromEntries(Object.entries(L.REACT).map(([k, [hold]]) => [k, hold in P.POSES])), faces: F.FACE_OF, drawn: Object.keys(F.FACES),
            odd: ["constructor", "", null].map(F.faceOf), shapes: Object.values(F.FACES).map(({ art }) => art.trim().split("\\n").map((l) => l.length)), arts: new Set(Object.values(F.FACES).map((f) => f.art)).size });""")
    assert set(got["react"]) == ANIMATIONS and all(got["react"].values())
    # The market's own moods too (world/state.py `_mood`), and the trader's of old.
    assert set(got["faces"]) >= MOODS | {"calm", "bullish", "bearish", "panicked"}
    assert set(got["faces"].values()) == set(got["drawn"]) and got["arts"] == len(got["drawn"]) == 9
    assert got["odd"] == ["content"] * 3 and all(rows == [17] * 13 for rows in got["shapes"])


# --- the trader --------------------------------------------------------------

TRADER = """
const T = await R("trader.js"), B = await R("bodies.js"), seen = []; let t = 0; const have = new Set(B.SPECS);
const he = T.makeTrader({ has: (n) => have.has(n), show: (n) => seen.push([Math.round(t * 100) / 100, n]) }); he.begin();
const go = (seconds) => { for (let i = 0; i < Math.round(seconds * 30); i++) { t += 1 / 30; he.tick(1 / 30); } };
const poseOf = (n) => n.split("*")[0], poses = (from = 0) => { const out = []; for (const [at, n] of seen) { const p = poseOf(n); if (at >= from && !p.includes(":") && out.at(-1)?.[1] !== p) out.push([at, p]); } return out; };
"""


@pytest.mark.parametrize("market, may, must", [
    ("quiet", {"asleep", "resting", "watching", "working"}, {"asleep", "resting", "watching"}),
    ("normal", {"asleep", "resting", "watching", "working"}, {"watching", "working"}),
    ("nervous", {"asleep", "resting", "watching", "tense"}, {"tense", "watching"})])
def test_without_a_trade_the_trader_lives_by_the_market_and_is_never_glad(market, may, must):
    got = run_room3d(TRADER + f"""he.market("{market}"); go(4 * 3600); out({{ poses: poses(60), seen: seen.length }});""")
    names = [name for _, name in got["poses"]]
    stretches = [at for at, name in got["poses"] if name == "stretching"]
    assert set(names) - {"stretching"} <= may - {"pleased"} and must <= set(names)
    # Now and then, and never when the market is wild.
    assert (4 <= len(stretches) <= 34) if market != "nervous" else not stretches
    assert all(b - a > 400 for a, b in zip(stretches, stretches[1:], strict=False))
    # Calm: a pose is held for a minute or more, save the ones he only passes through.
    held = [b[0] - a[0] for a, b in zip(got["poses"], got["poses"][1:], strict=False)]
    assert 25 < len(held) < 260 and sorted(held)[len(held) // 2] > (45 if market != "quiet" else 60)
    assert got["seen"] > 4 * 3600                       # he breathes all the while


def test_he_goes_only_through_ready_steps_and_never_jumps():
    got = run_room3d(TRADER + """he.market("nervous"); go(300); he.react("pleased"); go(60); he.market("quiet"); go(3000);
      const linked = (a, b) => a === b || B.BLENDS.some(([p, q]) => (p === a && q === b) || (p === b && q === a)), went = poses().map(([, p]) => p);
      const bodies = seen.map(([, n]) => n), jumps = []; for (let i = 1; i < bodies.length; i++) { const [a, b] = [bodies[i - 1], bodies[i]]; if (!a.includes(":") && !b.includes(":") && poseOf(a) !== poseOf(b)) jumps.push([a, b]); }
      out({ bad: went.slice(1).filter((p, i) => !linked(went[i], p)), jumps, all: bodies.every((n) => have.has(n)), pleased: went.includes("pleased") });""")
    assert got == {"bad": [], "jumps": [], "all": True, "pleased": True}


def test_whatever_happens_comes_before_a_stretch():
    got = run_room3d(TRADER + """he.market("normal"); const until = (name) => { for (let i = 0; i < 40000 && he.moment !== name; i++) go(1 / 30); return he.moment; };
      const began = until("stretch"); go(2); const up = he.pose; he.glance(); const seen_ = he.moment; go(4); const now = he.pose;
      go(60); const again = until("stretch"); he.react("tense"); go(5); out([began, up, seen_ !== "stretch", now !== "stretching", again, he.pose]);""")
    assert got == ["stretch", "stretching", True, True, "stretch", "tense"]


def test_a_body_that_is_not_there_yet_is_waited_for():
    got = run_room3d(TRADER + """have.clear(); have.add("asleep"); he.market("normal"); go(20); const only = [...new Set(seen.map(([, n]) => n))];
      for (const n of B.SPECS) if (!n.includes(":")) have.add(n); go(20); out({ only, then: he.pose, missing: seen.some(([, n]) => n.includes(":")) });""")
    assert got == {"only": ["asleep"], "then": "watching", "missing": False}


def test_a_moment_passes_and_a_greater_one_is_not_replaced_by_a_lesser():
    got = run_room3d(TRADER + """he.market("normal"); go(10); he.react("tense"); go(5); const a = he.pose; he.react("look"); go(5); const b = he.pose; he.react("nonsense"); he.react("constructor"); go(70);
      out([a, b, he.moment, he.pose === "tense"]);""")
    assert got == ["tense", "tense", None, False]


def test_a_sleeper_opens_his_eyes_for_a_verdict():
    got = run_room3d(TRADER + """go(5); const before = he.pose; he.glance(); go(4); out([before, he.awake, he.pose]);""")
    assert got == ["asleep", True, "watching"]
