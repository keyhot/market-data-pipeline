# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 R6b: a top alert is said in words. Python's own sentence stands at the foot of that
coin's chart for a while, and the log has every event at once; the whole page, with Python's
own answers and events (test_room3d_guesses.py)."""

import pytest

from tests.api.room3d.test_room3d_guesses import story
from tests.world_node import needs_node

pytestmark = needs_node


@pytest.mark.parametrize("name, n, text, tone", [("drop", 2, "Ethereum dropped 5.0%", "bad"), ("rise", 1, "Bitcoin jumped 3.1%", "good")])
def test_a_top_alert_stands_at_the_foot_of_its_coins_chart_for_twenty_seconds(name, n, text, tone):
    got = story(f"""await ask("eth"); await go(1); const N = {n}, see = (n) => ({{ said: chart(n).said[0], tone: chart(n).tone, alert: chart(n).alert, guess: Boolean(chart(n).guess) }}), before = [see(N), see(3 - N)];
      tell("{name}"); await go(.2); const now = [see(N), see(3 - N)]; await go(18); const still = see(N); await go(3); out({{ before, now, still, end: see(N) }});""")
    mine, other = got["before"]
    assert got["now"][0] == {"said": [text, None], "tone": tone, "alert": True, "guess": mine["guess"]}
    assert got["now"][1] == other and mine["alert"] is False
    assert got["still"] == got["now"][0] and got["end"] == mine


@pytest.mark.parametrize("name", ["storm", "small", "gain"])
def test_without_a_headline_from_python_the_foot_line_stays_as_it_is(name):
    got = story(f"""await ask("btc"); await go(1); const see = () => JSON.stringify([1, 2].map((n) => [chart(n).said, chart(n).tone, chart(n).alert])), before = see(); tell("{name}"); await go(.3); out([before, see()]);""")
    assert got[0] == got[1]


def test_a_verdict_is_read_first_and_the_headline_comes_after_it():
    got = story("""await ask("btc_due"); await go(1); net["/world/state"] = () => ok(STATES.none); tell("right"); await acted(); tell("rise"); await go(3); const first = words(1); await go(24); const then = words(1); await go(22);
      const end = words(1); tell("rise"); await go(2); const again = chart(1).alert; tell("wrong"); await acted(); await go(1); out({ first, then, end, again, late: words(1), alert: chart(1).alert });""")
    assert "Robot was right" in got["first"] and "jumped" not in got["first"]
    assert "Bitcoin jumped 3.1%" in got["then"] and "jumped" not in got["end"]
    assert got["again"] is True and "Robot was wrong" in got["late"] and got["alert"] is False


def test_the_log_is_asked_for_at_once_and_never_more_than_once_in_five_seconds():
    got = story("""await ask("none"); await go(10); const asked = () => calls.filter((c) => c.url.startsWith("/world/state")).map((c) => c.at), n = asked().length, from = clock.now;
      tell("tiny"); await go(6); const none = asked().length - n; const at = clock.now; tell("small"); await go(.2); const soon = asked().length - n; for (let i = 0; i < 20; i++) { tell("small"); await go(1); } await go(8);
      out({ none, soon, times: asked().slice(n).map((t) => (t - at) / 1000) });""")
    assert got["none"] == 0 and got["soon"] == 1
    times = got["times"]
    assert 4 <= len(times) <= 6 and all(b - a >= 4.9 for a, b in zip(times, times[1:], strict=False))
    assert times[-1] >= 19                                  # the last event is asked for too


def test_the_room_stays_red_until_the_fall_has_been_told():
    got = story("""await ask("none"); await go(2); tell("drop"); await go(5); const during = [Boolean(page.live().job), page.air().light.beacon]; const face = page.robot().face;
      for (let i = 0; i < 300 && page.live().job; i++) await go(.1); await go(2); out({ during, face, after: page.air().light.beacon });""")
    assert got["during"][0] is True and got["during"][1] < -.9 and got["face"] == "alarmed"
    assert got["after"] == 0
