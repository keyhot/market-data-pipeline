# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 R7: the page after a while in which nothing was drawn. OBS stops drawing a page whose
scene is not on program (KI-082), a laptop sleeps, a page opens before its scene is shown;
the events and the answers of Python go on. What is old when the room is seen again is not
played as new; what came in the last seconds is, since the director switches to the room
because of it. The whole page, with Python's own answers and events."""

import json

import pytest

from tests.api.room3d.test_room3d_guesses import (
    BTC,
    ETH,
    EVENTS,
    event,
    judged,
    state,
    story,
)
from tests.world_node import needs_node
from tools import room_lab

pytestmark = needs_node

EVENTS |= {
    "line": event("commentary_spoken", BTC, 1, at=0, character="optimist", text="Look at that."),
    "eth_right": judged(ETH, "down", "win", -0.004, at=1),
}
# `off(s)`: nothing is drawn from now on, for so long. `on()`: again, and the first pictures of it.
GAP = """
const off = async (s) => { clock.raf = false; await go(Math.min(s, 1)); asleep += Math.max(0, s - 1) * 1000; }, on = async (s = .2) => { clock.raf = true; await go(s); };
const now_ = (name) => { const e = EVENTS[name]; e.occurred_at = new Date(Date.now()).toISOString(); return tell(name); };
const see = () => ({ job: page.live().job?.story ?? page.live().job?.about ?? null, waiting: page.live().waiting?.about ?? null, said: page.speech().now?.lines.join(" ") ?? null, lines: page.speech().waiting,
  alert: [1, 2].map((n) => chart(n).alert), beacon: page.air().glow.now.beacon, view: page.picture().shot.view.name, stamp: [1, 2].map((n) => chart(n).verdict?.stamp ?? null) });
const QUIET = JSON.stringify({ job: null, waiting: null, said: null, lines: 0, alert: [false, false], beacon: 0, view: "wide", stamp: [null, null] });
const watch = async (s) => { const odd = []; for (let i = 0; i < s * 5; i++) { await go(.2); const is = JSON.stringify(see()); if (is !== QUIET) odd.push(is); } return odd; };
"""


def gap(body, states=None, **kw):
    return story(GAP + body, states, **kw)


@pytest.mark.parametrize("seconds", [40, 120, 2400, 86400])
def test_what_happened_while_nobody_saw_the_room_is_not_played_when_it_comes_back(seconds):
    got = gap(f"""await ask("none"); await go(25); await off(2); now_("drop"); now_("line"); now_("small"); await off({seconds}); now_("line"); await off(31); await on(0.1); const first = see();
      out({{ first, odd: await watch(30), trader: page.trader().moment, quiet: JSON.parse(QUIET), failed: window.__roomFailed ?? null }});""")
    assert got["first"] == got["quiet"] and got["odd"] == [] and got["failed"] is None and got["trader"] is None


@pytest.mark.parametrize("before", ["drawn", "missed"])
def test_a_scene_a_bubble_a_headline_and_a_red_light_end_with_the_gap(before):
    """Whether they had begun to be seen, or came in the first seconds of the gap."""
    got = gap("""await ask("none"); await go(25); if ("%s" === "missed") clock.raf = false; now_("line"); now_("drop"); await go(4); const during = see(); await off(60); await on(.1); const first = see();
      out({ during, first, odd: await watch(20), quiet: JSON.parse(QUIET) });""" % before)
    assert got["during"]["job"] == "big_move"
    if before == "drawn":
        assert got["during"]["said"] and got["during"]["alert"][1] and got["during"]["beacon"] > .5
    assert got["first"] == got["quiet"] and got["odd"] == []


def test_a_close_up_from_before_the_gap_is_over_at_once():
    got = gap("""await ask("btc_due"); await go(25); now_("wrong"); for (let i = 0; i < 80 && page.picture().shot.view.name === "wide"; i++) await go(.1);
      const during = page.picture().shot.view.name; net["/world/state"] = () => ok(STATES.none); await off(60); await on(.05); out({ during, first: see(), cuts: page.cuts().view, odd: await watch(20), says: words(1), place: page.robot().place, quiet: JSON.parse(QUIET) });""")
    assert got["during"] == "btc" and got["cuts"] == "wide" and got["first"] == got["quiet"] and got["odd"] == []
    assert "no guess right now" in got["says"] and got["place"] == "home"


@pytest.mark.parametrize("ago", [1, 10, 25])
def test_what_came_seconds_before_the_room_is_seen_again_is_acted(ago):
    """The director switches to the room because of it."""
    got = gap(f"""await ask("btc_due"); await go(25); await off(600); net["/world/state"] = () => ok(STATES.none); now_("drop"); await off(60); now_("wrong"); now_("line"); await go({min(ago, 4)}); await off({max(0, ago - 4)}); const kept = words(1); await on(.2);
      const first = see(), says = words(1); await go(4); const later = see(), light = page.air().light.beacon, views = new Set(); for (let i = 0; i < 100; i++) {{ await go(.1); views.add(page.picture().shot.view.name); }} out({{ kept, first, says, later, light, word: chart(1).verdict?.word, views: [...views] }});""")
    assert "WRONG" not in got["says"] and got["first"]["stamp"] == [None, None] and got["first"]["alert"] == [False, False]
    assert got["later"]["job"] == "verdict" and got["later"]["said"] == "Look at that." and got["word"] == "WRONG"
    assert "btc" in got["views"]


def test_a_young_event_is_not_lost_behind_an_old_one():
    """Kept in the room's own order the small one would have been dropped for the big one."""
    got = gap("""await ask("none"); await go(25); await off(2); now_("drop"); await off(120); now_("small"); await go(1); await on(.5); const first = see(); out({ first, odd: page.live().job?.tier });""")
    assert got["first"]["job"] == "big_move" and got["odd"] == 1 and got["first"]["alert"] == [False, False] and got["first"]["beacon"] == 0


def test_after_three_hours_of_verdicts_charts_log_and_guesses_are_right_at_once():
    until = room_lab.scene_state("calm", [{"at": 0, "event": {"event_type": "signal_resolved", "severity": 25.0, "payload": {"direction": "up", "outcome": "win", "realized_return": .0028}}}], 0)
    until = json.loads(json.dumps(until, default=str))
    fresh = state((BTC, "down", 1))["room"]["facts"]
    until["room"]["facts"] |= {"calls": fresh["calls"], "call_lines": fresh["call_lines"]}
    got = gap("""await ask("btc_due"); await go(25); net["/world/state"] = () => ok(STATES.until); await off(30);
      for (let i = 0; i < 9; i++) { now_(i % 2 ? "eth_right" : "wrong"); await go(.5); await off(1200); } await page.refresh(); await off(40); await on(.1);
      const first = see(), says = words(1), log = page.feed().data.log.lines.map((l) => l.said[0]); out({ first, says, log, last: page.feed().data.log.lines[0].key, odd: await watch(30), then: words(1), quiet: JSON.parse(QUIET) });""",
              states={"until": until})
    lines = until["room"]["facts"]["panels"]["log"]["lines"]
    assert got["first"] == got["quiet"] and got["odd"] == []
    assert "guess: down" in got["says"] and "guess: down" in got["then"]
    assert got["log"] == [line["said"][0] for line in lines]


def test_a_guess_made_and_judged_while_nobody_saw_is_never_drawn():
    got = gap("""await ask("none"); await go(25); await off(2); net["/world/state"] = () => ok(STATES.btc); await page.refresh(); const during = page.guesses().coins.get("BTCUSDT").next !== null;
      await off(900); net["/world/state"] = () => ok(STATES.none); now_("wrong"); await off(120); await on(.1); const seen = new Set([words(1)]); for (let i = 0; i < 120; i++) { await go(.5); seen.add(words(1)); } out({ during, seen: [...seen], job: page.live().job?.story ?? null });""")
    assert got["during"] is True and len(got["seen"]) == 1 and "no guess right now" in got["seen"][0] and got["job"] is None


@pytest.mark.parametrize("known", [90, 10])
def test_a_guess_that_was_made_meanwhile_is_there_and_a_new_one_is_still_made(known):
    got = gap(f"""await ask("none"); await go(25); await off(100); net["/world/state"] = () => ok(STATES.btc); await page.refresh(); await off({known}); await on(.2); const first = [words(1), page.live().job?.story ?? null]; await go(30); out({{ first, then: words(1) }});""")
    says, job = got["first"]
    assert "guess: up" in got["then"]
    if known > 30:
        assert "guess: up" in says and job is None
    else:
        assert "thinking" in says and job == "guess"


def test_a_judged_guess_whose_verdict_never_came_goes_at_once():
    got = gap("""await ask("btc_due"); await go(1); await ask("none"); const during = words(1); await off(300); await on(.1); out([during, words(1)]);""")
    assert "checking now" in got[0] and "no guess right now" in got[1]


def test_an_old_verdict_does_not_give_away_a_young_one():
    """Bitcoin's is old and Ethereum's is still to be told: the log has all but that."""
    after = json.loads(json.dumps(state(), default=str))
    lines = after["room"]["facts"]["panels"]["log"]["lines"]
    old, young = EVENTS["wrong"]["room"]["verdict"]["log"], EVENTS["eth_right"]["room"]["verdict"]["log"]
    after["room"]["facts"]["panels"]["log"]["lines"] = [young, old, *lines][:max(3, len(lines))]
    got = gap("""await ask("btc_due"); await go(25); net["/world/state"] = () => ok(STATES.after); await off(10); now_("wrong"); await go(1); await off(300); now_("eth_right"); await go(2); await on(.1);
      const says = () => page.feed().data.log.lines.map((l) => l.said[0]), first = says(), judged = see().stamp; await go(12); out({ first, judged, then: says() });""", states={"after": after})
    assert got["first"][0] == old["said"][0] and young["said"][0] not in got["first"] and got["judged"] == [None, None]
    assert got["then"][:2] == [young["said"][0], old["said"][0]]


@pytest.mark.parametrize("answers", [True, False])
def test_a_page_that_opened_unseen_shows_the_room_as_it_is(answers):
    """OBS loads every page at its start, whatever scene is on program."""
    got = gap("""const frames = page.stage().stats().frames; now_("drop"); now_("line"); now_("wrong"); if (ANSWERS) await ask("btc"); await off(1800); await on(.2);
      const first = see(), says = words(1); out({ frames, first, says, odd: await watch(30), quiet: JSON.parse(QUIET), failed: window.__roomFailed ?? null });""".replace("ANSWERS", json.dumps(answers)), unseen=True)
    assert got["frames"] == 0 and got["first"] == got["quiet"] and got["odd"] == [] and got["failed"] is None
    assert ("guess: up" in got["says"]) is answers


# A gap no longer than this changes nothing at all: what is seen, second by second of the
# room's own time, is what would have been seen without it.
SHORT = """await ask("btc_due"); await go(25); now_("wrong"); now_("line"); now_("small"); await go(AT); if (GONE) { clock.raf = false; await go(GONE); clock.raf = true; }
      const seen = []; for (let i = 0; i < 40; i++) { await go(.5); seen.push(see()); } out(seen);"""


@pytest.mark.parametrize("at", [1.5, 5])
def test_a_very_short_gap_changes_nothing(at):
    with_gap, without = (gap(SHORT.replace("AT", str(at)).replace("GONE", str(gone))) for gone in (4, 0))
    pick = ("job", "said", "alert", "view", "stamp")
    assert [{k: one[k] for k in pick} for one in with_gap] == [{k: one[k] for k in pick} for one in without]
    assert {"verdict"} <= {one["job"] for one in without} and "btc" in {one["view"] for one in without}


def test_a_line_that_is_old_when_it_comes_is_not_said():
    """The director's log is written later when the database was away."""
    got = gap("""await ask("none"); await go(5); const e = EVENTS.line; e.occurred_at = new Date(Date.now() - 60000).toISOString(); tell("line"); await go(3); const old = see().said; now_("line"); await go(3); out([old, see().said]);""")
    assert got == [None, "Look at that."]
