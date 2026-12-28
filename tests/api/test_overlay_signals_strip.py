"""The signals strip says what the room above it says, in the same words.

It used to word and count on its own: "p=0.58", "hit 52% of 50 · streak 3 win" under
a room saying "57 right, 43 wrong", and the newest guess as if it were open long after
it was judged (KI-133). Now it draws the facts of `/world/state?room=1`. The page's own
script runs here under node, against a small stand-in for the document.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.watchlist import TickerJobSpec, Watchlist
from world.public import build_room_block, project_state, waiting_facts

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

_WATCHLIST = Watchlist(
    interval_seconds=300,
    tickers=tuple(TickerJobSpec(s, "1d", market="crypto", predict=True)
                  for s in ("BTCUSDT", "ETHUSDT")),
    events=(),
)

_STAGE = """
class El {
  constructor() { this.kids = []; this.text = ""; this.names = new Set(); }
  set textContent(t) { this.text = String(t); this.kids = []; }
  get textContent() {
    return this.text + this.kids.map((k) => k.textContent).join(" "); }
  set className(c) { this.names = new Set(c.split(" ").filter(Boolean)); }
  get className() { return [...this.names].join(" "); }
  get classList() { const names = this.names;
    return { add: (n) => names.add(n), remove: (n) => names.delete(n) }; }
  get children() { return this.kids; }
  append(...kids) { this.kids.push(...kids); }
  appendChild(kid) { this.kids.push(kid); return kid; }
  all(name) {
    const below = this.kids.flatMap((k) => k.all(name));
    return this.names.has(name) ? [this, ...below] : below; }
}
const byId = {};
globalThis.document = {
  getElementById: (id) => (byId[id] ??= new El()), createElement: () => new El() };
let time = 1e12; Date.now = () => time;
const timers = [];
globalThis.setInterval = (fn, ms) => { timers.push([fn, ms]); };
const sources = [];
globalThis.EventSource = class { constructor(url) { sources.push(url); } };
let answer = null;       // what /world/state says: an object, a status, or "down"
const unread = [], asked = [];
globalThis.fetch = async (url) => {
  asked.push(url);
  if (answer === "down") throw new Error("down");
  const status = typeof answer === "number" ? answer : 200;
  const reply = { ok: status < 300, status };
  unread.push(reply);
  const read = (value) => async () => {
    unread.splice(unread.indexOf(reply), 1); return value; };
  const data = url.startsWith("/music") ? { playing: null } : answer;
  reply.text = read(""); reply.json = read({ data });
  return reply;
};
const settle = async () => { for (let i = 0; i < 20; i++) await null; };
const wait = async (seconds) => {
  for (let s = 0; s < seconds; s++) {
    time += 1000;
    for (const [fn, ms] of timers) if ((time - 1e12) % ms === 0) fn();
    await settle();
  }
};
const strip = () => document.getElementById("strip");
const words = () => strip().textContent.replace(/\\s+/g, " ").trim();
const dots = () => strip().all("dot").map((d) => d.className);
"""


def _record(marks):
    """As `world.screens.record_screen` gives it."""
    note = ["last", "100"] if len(marks) == 100 else [str(len(marks)), "so far"]
    return {"title": "ROBOT'S GUESSES", "marks": marks, "of": 100,
            "right": sum(marks), "wrong": len(marks) - sum(marks),
            "words": ["right", "wrong"], "note": note}


def _line(value, detail=None):
    return {"value": value, "detail": detail}


NONE_OPEN = _line("Robot: no guess right now")
NOT_KNOWN = _line("Robot: guess not known")


def _state(*, up=None, record=None):
    """`/world/state?room=1`, as far as the strip reads it. `up`: how long an open
    Bitcoin guess still has."""
    return {"room": {"facts": {
        "keeps": 150,
        "calls": {"BTCUSDT": {"direction": "up"} if up else None, "ETHUSDT": None},
        "call_lines": {
            "BTCUSDT": _line("Robot's guess: up", up) if up else NONE_OPEN,
            "ETHUSDT": NONE_OPEN},
        "later": {"calls": {}, "call_lines": {
            "BTCUSDT": NOT_KNOWN, "ETHUSDT": NOT_KNOWN}},
        "panels": {"record": record or _record([1] * 57 + [0] * 43)},
    }}}


def _page() -> str:
    with patch("api.routers.world.load_watchlist", return_value=_WATCHLIST):
        return TestClient(app).get("/overlay/signals").text


def _play(tmp_path, body: str):
    script = re.search(r"<script>(.*?)</script>", _page(), re.S).group(1)
    first, rest = body.split("LOAD;", 1)
    driver = tmp_path / "strip.mjs"
    driver.write_text(f"{_STAGE}\n{first}\n{{\n{script}\n}}\nawait settle();\n{rest}")
    done = subprocess.run([NODE, str(driver)], capture_output=True, text=True,
                          timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_with_no_open_guess_the_strip_says_so_like_the_room(tmp_path):
    got = _play(tmp_path, f"""answer = {json.dumps(_state())}; LOAD;
        console.log(JSON.stringify(words()))""")
    assert got.count("Robot: no guess right now") == 2
    assert "Bitcoin" in got and "Ethereum" in got


def test_a_new_guess_appears_without_any_event(tmp_path):
    got = _play(tmp_path, f"""answer = {json.dumps(_state())}; LOAD;
        const before = words(); answer = {json.dumps(_state(up="answer in 12 min"))};
        await wait(15);
        console.log(JSON.stringify({{ before, after: words(),
            up: strip().all("dir-up").map((e) => e.textContent) }}))""")
    assert "guess: up" not in got["before"]
    assert "Robot's guess: up" in got["after"] and "answer in 12 min" in got["after"]
    assert got["up"] == ["Robot's guess: up"]


def test_the_count_is_the_rooms_count(tmp_path):
    got = _play(tmp_path, f"""answer = {json.dumps(_state())}; LOAD;
        console.log(JSON.stringify({{ words: words(), dots: dots() }}))""")
    assert "last 100: 57 right, 43 wrong" in got["words"]
    assert got["dots"] == ["dot loss"] * 20      # the newest marks are the last ones


def test_a_short_record_leaves_the_missing_dots_empty(tmp_path):
    short = _state(record=_record([0, 1]))
    got = _play(tmp_path, f"""answer = {json.dumps(short)}; LOAD;
        console.log(JSON.stringify({{ words: words(), dots: dots() }}))""")
    assert "2 so far: 1 right, 1 wrong" in got["words"]
    assert got["dots"] == ["dot"] * 18 + ["dot loss", "dot win"]


def test_a_record_nobody_could_read_is_said_not_counted(tmp_path):
    quiet = {"title": "ROBOT'S GUESSES", "quiet": ["not known now"]}
    got = _play(tmp_path, f"""answer = {json.dumps(_state(record=quiet))}; LOAD;
        console.log(JSON.stringify({{ words: words(), dots: dots() }}))""")
    assert "not known now" in got["words"] and "undefined" not in got["words"]
    assert got["dots"] == ["dot"] * 20


@pytest.mark.parametrize("trouble", ['"down"', "503", "{ room: null }"])
def test_an_open_guess_goes_once_nobody_has_answered_for_long(tmp_path, trouble):
    guess = _state(up="answer in 12 min")
    got = _play(tmp_path, f"""answer = {json.dumps(guess)}; LOAD;
        answer = {trouble};
        await wait(140); const still = words();
        await wait(30);
        console.log(JSON.stringify({{ still, gone: words(), unread: unread.length,
            up: strip().all("dir-up").length }}))""")
    assert "Robot's guess: up" in got["still"]
    assert "guess: up" not in got["gone"] and "12 min" not in got["gone"]
    assert got["gone"].count("Robot: guess not known") == 2
    assert got["up"] == 0
    assert "57 right, 43 wrong" in got["gone"]   # a record does not grow old
    assert got["unread"] == 0                    # KI-118


def test_only_a_newly_judged_guess_moves_its_dot(tmp_path):
    longer = _record([1] * 57 + [0] * 42 + [1])
    got = _play(tmp_path, f"""answer = {json.dumps(_state())}; LOAD;
        await wait(15); const quiet = strip().all("settled").length;
        answer = {json.dumps(_state(record=longer))};
        await wait(15);
        console.log(JSON.stringify({{ quiet,
            now: dots().filter((c) => c.includes("settled")) }}))""")
    assert got == {"quiet": 0, "now": ["dot win settled"]}


def test_the_strip_holds_no_connection_open(tmp_path):
    """Every browser source shares six connections per origin (KI-013)."""
    got = _play(tmp_path, f"""answer = {json.dumps(_state())}; LOAD;
        console.log(JSON.stringify({{ sources, asked }}))""")
    assert got["sources"] == []
    assert sorted(got["asked"]) == ["/music/now-playing", "/world/state?room=1"]


def test_no_word_on_the_strip_needs_explaining():
    body = re.sub(r"<style>.*?</style>|<script>.*?</script>", "", _page(), flags=re.S)
    text = re.sub(r"<[^>]+>", " ", body)
    for hard in ("p=", "hit", "streak", "resolved", "P&amp;L", "signal-based", "USDT"):
        assert hard not in text
    assert "no real money" in text


@pytest.mark.parametrize("trouble", ['"down"', "503", "{ room: null }"])
def test_a_strip_that_never_got_an_answer_says_that_it_waits(tmp_path, trouble):
    """The failure names itself (KI-020): not two coin names over grey dots."""
    got = _play(tmp_path, f"""answer = {trouble}; LOAD;
        await wait(30); const waits = words();
        answer = {json.dumps(_state())}; await wait(15);
        console.log(JSON.stringify({{ waits, then: words() }}))""")
    waiting = waiting_facts(["BTCUSDT"])
    for said in (waiting["call_lines"]["BTCUSDT"]["value"], waiting["strip"]["value"]):
        assert said in got["waits"] and said not in got["then"]


def test_the_strip_reads_the_block_python_really_builds(tmp_path):
    """The other tests write the facts by hand; this one pins both sides of the seam."""
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

    def row(minutes, **more):
        return {"symbol": "BTCUSDT", "interval": "1m", "horizon_bars": 15,
                "signal_timestamp": now - timedelta(minutes=minutes),
                "direction": "down", "probability": 0.6, **more}

    room = build_room_block(
        project_state([]), now=now, watched=["BTCUSDT", "ETHUSDT"],
        open_calls=[row(5)], judged=[row(60, outcome="win"), row(90, outcome="loss")])
    state = json.dumps({"room": room}, default=str)
    got = _play(tmp_path, f"""answer = {state}; LOAD;
        const fresh = words(); answer = "down"; await wait(180);
        console.log(JSON.stringify({{ fresh, gone: words() }}))""")
    assert "Robot's guess: down" in got["fresh"] and "answer in 10 min" in got["fresh"]
    assert "2 so far: 1 right, 1 wrong" in got["fresh"]
    assert "guess: down" not in got["gone"]
    assert got["gone"].count("Robot: guess not known") == 2
