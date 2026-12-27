# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 R5: when the picture cuts to a close-up and back. The rules are one pure module
(cuts.js): what happens and time in, the name of a camera out."""

import json
import random

import pytest

from tests.api.room3d.test_room3d_guesses import story
from tests.room3d_node import run_room3d
from tests.world_node import needs_node

pytestmark = needs_node

DIRECTOR = """
const C = await R("cuts.js");
const make = (more = {}) => { const cuts = C.makeCuts(more), log = [], is = { ready: true, clear: true, still: true, quiet: false }; let t = 0;
  const go = (seconds) => { for (let i = 0; i < Math.round(seconds * 30); i++) { t += 1 / 30; const was = cuts.view, now = cuts.tick(1 / 30, { ready: () => is.ready, clear: () => is.clear, still: is.still, quiet: is.quiet }); if (now !== was) log.push([Math.round(t * 10) / 10, now]); } };
  return { cuts, log, is, go }; };
const verdict = (chart = "chart1", place = "home") => ({ kind: "verdict", tier: 1, chart, place }), event = (tier, chart = "chart1", place = "chart1") => ({ kind: "event", tier, chart, place }), guess = { kind: "guess", tier: 0, chart: "chart1", place: "chart1" };
"""


def direct(body: str):
    return run_room3d(DIRECTOR + body)


def test_a_verdict_is_seen_close_up_and_then_the_room_again():
    got = direct("""const d = make(); d.go(200); d.cuts.coming(verdict()); const next = d.cuts.next; d.go(2); const before = d.cuts.view; d.cuts.moment(verdict()); d.go(6.5); d.cuts.over(); d.go(60); out({ next, before, log: d.log });""")
    assert got["next"] == "btc" and got["before"] == "wide"
    (a, first), (b, second) = got["log"]
    assert [first, second] == ["btc", "wide"] and 5 <= b - a <= 9


@pytest.mark.parametrize("what, seen", [
    ("event(0)", None), ("event(1)", None), ("event(2)", "btc"), ("event(3)", "btc"), ("guess", "btc"),
    ('({ ...guess, chart: "chart2", place: "home" })', "eth"), ('verdict("chart2")', "eth"), ('event(2, "chart2", "chart2")', None), ('event(2, "chart2", "home")', "eth"),
    ('verdict("chart1", "chart2")', None),       # it would stand between the camera and the chart
    ('verdict("chart1", "rack")', None), ("verdict(null)", None),
])
def test_only_what_is_worth_it_is_shown_and_from_where_the_robot_is_not_in_the_way(what, seen):
    got = direct(f"""const d = make(); d.go(200); d.cuts.moment({what}); d.go(1); out(d.cuts.view);""")
    assert got == (seen or "wide")


def test_how_long_it_lasts_whatever_the_story_does():
    got = direct("""const res = [];
      for (const [after, still] of [[.1, true], [7, true], [99, true], [3, false]]) { const d = make(); d.go(200); d.cuts.moment(verdict()); d.go(after); d.cuts.over(); d.is.still = still; d.go(60); res.push(d.log[1][0] - d.log[0][0]); }
      out(res);""")
    assert all(4.9 <= s <= 9.1 for s in got) and got[0] < 5.2 and 6.8 < got[1] < 7.3 and got[2] > 8.8
    assert got[3] > 8.8                       # it walks: the cut waits for it to stand, but not for ever


def test_the_moment_passes_if_the_camera_the_bubble_or_the_robot_is_not_ready():
    got = direct("""const res = {};
      for (const what of ["ready", "clear", "still"]) { const d = make(); d.go(200); d.is[what] = false; d.cuts.moment(verdict()); d.go(1); d.is[what] = true; d.go(.1); const soon = d.cuts.view;
        const e = make(); e.go(200); e.is[what] = false; e.cuts.moment(verdict()); e.go(4); e.is[what] = true; e.go(30); res[what] = [soon, e.log.length]; }
      out(res);""")
    assert set(map(tuple, got.values())) == {("btc", 0)}


def test_ninety_seconds_between_two_and_four_after_the_biggest():
    got = direct("""const d = make(); d.go(200); d.cuts.moment(verdict()); d.go(6); d.cuts.over(); d.go(20); d.cuts.moment(verdict()); d.go(20); const second = d.log.length;
      d.cuts.moment(event(3)); d.go(6); d.cuts.over(); d.go(1); d.cuts.moment(event(3)); d.go(2); const close = d.cuts.view; d.go(20); const n = d.log.length; d.go(75); d.cuts.moment(verdict()); d.go(1);
      out({ second, close, n, last: d.cuts.view });""")
    assert got == {"second": 2, "close": "wide", "n": 4, "last": "btc"}


def test_a_page_that_has_just_opened_shows_the_whole_room_first():
    assert direct("""const d = make(); d.go(5); d.cuts.moment(event(3)); d.go(3); const early = d.log.length; d.go(30); d.cuts.moment(event(2)); d.go(1); out([early, d.cuts.view]);""") == [0, "btc"]


def test_new_guesses_are_shown_now_and_then_only():
    got = direct("""const d = make(); d.go(100); for (let i = 0; i < 20; i++) { d.cuts.moment(guess); d.go(6); d.cuts.over(); d.go(114); } out(d.log.filter((one) => one[1] !== "wide").map((one) => one[0]));""")
    assert 2 <= len(got) <= 4 and all(b - a >= 600 for a, b in zip(got, got[1:]))


def test_in_a_quiet_hour_a_rare_calm_look_at_the_trader_and_never_otherwise():
    got = direct("""const d = make(); d.is.quiet = true; d.go(7200); const e = make(); e.go(7200); out({ quiet: d.log, busy: e.log });""")
    looks = [t for t, name in got["quiet"] if name != "wide"]
    assert {name for _, name in got["quiet"]} == {"trader", "wide"} and 2 <= len(looks) <= 6 and looks[0] > 900
    assert all(5 <= got["quiet"][i + 1][0] - got["quiet"][i][0] <= 9 for i in range(0, len(got["quiet"]) - 1, 2))
    assert got["busy"] == []


def test_switched_off_nothing_cuts_and_nothing_is_made_ready():
    assert direct("""const d = make({ on: false }); d.is.quiet = true; d.go(200); d.cuts.coming(verdict()); d.cuts.moment(event(3)); d.go(4000); out([d.log, d.cuts.next, d.cuts.view]);""") == [[], None, "wide"]


def test_a_lost_context_ends_a_close_up_at_once():
    assert direct("""const d = make(); d.go(200); d.cuts.moment(verdict()); d.go(1); const was = d.cuts.view; d.cuts.lost(); d.go(.1); out([was, d.cuts.view]);""") == ["btc", "wide"]


def test_whatever_comes_the_room_has_86_percent_of_every_hour_and_no_two_cuts_are_within_4_seconds():
    rng, script = random.Random(5), []
    for _ in range(4000):                          # three hours of a market gone mad
        script.append([rng.choice([0.2, 1, 2, 5, 12]), rng.choice(["event(3)", "event(3)", "event(2)", "verdict()", "guess", "far", "over"]), rng.random() < .8])
    exact = DIRECTOR.replace("Math.round(t * 10) / 10", "t")       # sixty tenths rounded up are seconds
    got = run_room3d(exact + f"""const d = make(), acts = {{ "event(3)": () => d.cuts.moment(event(3)), "event(2)": () => d.cuts.moment(event(2)), "verdict()": () => d.cuts.moment(verdict()), guess: () => d.cuts.moment(guess), far: () => d.cuts.moment({{ ...guess, chart: "chart2", place: "home" }}), over: () => d.cuts.over() }};
      for (const [wait, act, still] of {json.dumps(script)}) {{ d.is.still = still; acts[act](); d.go(wait); }} d.is.still = true; d.go(20); out(d.log);""")
    times = [t for t, _ in got]
    assert len(times) > 60 and min(b - a for a, b in zip(times, times[1:])) >= 3.9
    spans = [(got[i][0], got[i + 1][0]) for i in range(0, len(got) - 1, 2)]
    assert all(4.8 <= b - a <= 9.2 for a, b in spans), [b - a for a, b in spans]
    for start in [a for a, _ in spans] + [b - 3600 for _, b in spans]:
        assert sum(max(0, min(b, start + 3600) - max(a, start)) for a, b in spans) <= 0.14 * 3600 + .1


def test_it_has_no_clock_and_no_chance_of_its_own():
    from api.templating import WORLD3D_MODULE_DIR

    code = "\n".join(line.split("//")[0] for line in (WORLD3D_MODULE_DIR / "cuts.js").read_text().splitlines())
    assert not any(word in code for word in ("Date", "Math.random", "performance", "setTimeout", "import "))


# ---- on the page: `story` is the whole page with Python's own answers (test_room3d_guesses.py)
SEEN = """
      const picture = page.picture(), log = [], cut = picture.cut.bind(picture); picture.cut = (name) => { const ok = cut(name); log.push([Math.round(clock.now / 100) / 10, name, ok, page.robot().walking ?? false, picture.changed.size]); return ok; };
"""


def test_a_verdict_on_the_page_is_cut_to_and_left_before_the_robot_goes():
    got = story(SEEN + """await ask("btc_due"); await go(25); tell("wrong"); await go(40);
      const near = picture.sheets.near; out({ log, view: picture.shot.view.name, failed: window.__roomFailed ?? null, near: near.view });""")
    (a, first, ok, walks, unwritten), (b, second, back, _, stale) = got["log"]
    assert (first, second, ok, back, walks) == ("btc", "wide", True, True, False) and 5 <= b - a <= 9
    assert unwritten == 0 and stale == 0             # every screen of the view was written before it was shown
    assert got["view"] == "wide" and got["failed"] is None and got["near"] is None


def test_what_changes_during_a_close_up_changes_on_both_sheets():
    got = story(SEEN + """await ask("btc_due"); await go(25); tell("wrong"); for (let i = 0; i < 80 && picture.shot.view.name === "wide"; i++) await go(.1);
      const painted = [], paint = picture.paint; picture.paint = (surface, name, sheet) => { painted.push([name, sheet.view.name]); return paint(surface, name, sheet); };
      const during = picture.shot.view.name; picture.repaint("chart1"); await go(.3); out({ during, painted: painted.filter(([name]) => name === "chart1") });""")
    assert got["during"] == "btc" and ["chart1", "btc"] in got["painted"] and ["chart1", "wide"] in got["painted"]


def test_the_whole_room_comes_back_even_if_its_screens_never_stop_changing():
    got = story(SEEN + """await ask("btc_due"); await go(25); tell("wrong"); for (let i = 0; i < 80 && picture.shot.view.name === "wide"; i++) await go(.1);
      const during = picture.shot.view.name, next = picture.next.bind(picture); picture.next = () => { next(); picture.repaint("chart1"); picture.repaint("log"); };
      await go(9.5); out({ during, after: picture.shot.view.name, says: page.cuts().view, late: log.at(-1)[4] });""")
    assert got == {"during": "btc", "after": "wide", "says": "wide", "late": 0}


def test_a_context_lost_during_a_close_up_leaves_the_whole_room():
    got = story(SEEN + """await ask("btc_due"); await go(25); tell("wrong"); for (let i = 0; i < 80 && picture.shot.view.name === "wide"; i++) await go(.1);
      const during = picture.shot.view.name; loseContext(); await go(.5); restoreContext(); const back = [picture.shot.view.name, page.cuts().view, picture.canCut("btc")]; await go(12);
      out({ during, back, ready: picture.shots.btc.ready, failed: window.__roomFailed ?? null });""")
    assert got == {"during": "btc", "back": ["wide", "wide", False], "ready": True, "failed": None}


def test_a_bubble_begun_in_a_close_up_waits_if_there_is_no_room_for_it():
    got = run_room3d("""
      const S = await R("speech.js"), { WIDE } = await R("kit.js"), { SHOTS, viewOf } = await R("cameras.js"), eth = viewOf("eth", SHOTS.eth);
      const say = S.makeSpeech({ headOf: (who, view) => (view === WIDE ? [222, 200, 68, 62] : [100, 150, 200, 200]), blocked: (view) => (view === WIDE ? [] : [[0, 0, 960, 480]]), write() {}, ready: () => true, show() {} });
      say.seen(eth); say.say("robot", ["Up it went."]); for (let i = 0; i < 60; i++) say.tick(1 / 30); const near = [say.now, say.waiting];
      say.seen(WIDE); for (let i = 0; i < 60; i++) say.tick(1 / 30); out({ near, then: say.now.lines, eth: say.fits(eth), wide: say.fits(WIDE), depth: say.mover.shape.position.distanceTo(WIDE.eye) > 4 });""")
    assert got == {"near": [None, 1], "then": ["Up it went."], "eth": False, "wide": True, "depth": True}


def test_no_close_up_is_made_or_shown_when_they_are_switched_off():
    got = story(SEEN + """await go(12); out(Object.values(picture.shots).filter((one) => one.ready).length);""")
    assert got == 4
    got = run_room3d("""const { WORLD_CONFIG } = await R("../world/config.js"); WORLD_CONFIG.renderer.closeups = false; await load(); await clock.advance(15000); out(Object.values(window.__world3d.picture().shots).filter((one) => one.main).length);""")
    assert got == 1


def test_the_trader_is_shown_close_by_only_while_he_watches():
    """The one pose whose face and hands hold up from there."""
    got = run_room3d("""await load(); await clock.advance(3000); const w = window.__world3d, seen = {}, cuts = w.cuts(), trader = w.trader(); let pose = "asleep";
      const tick = cuts.tick; cuts.tick = (dt, is) => { (seen[pose] ??= new Set()).add(is.quiet); return tick(dt, is); };
      Object.defineProperty(trader, "pose", { get: () => pose }); Object.defineProperty(trader, "settled", { get: () => true });
      Object.defineProperty(w.live(), "free", { get: () => true });
      for (pose of ["asleep", "resting", "watching", "working", "tense", "pleased", "stretching"]) await clock.advance(1000);
      out(Object.fromEntries(Object.entries(seen).map(([k, v]) => [k, [...v]])));""")
    assert got.pop("watching") == [True]
    assert len(got) == 6 and all(v == [False] for v in got.values()), got
