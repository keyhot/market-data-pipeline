"""KI-118: no page we load into OBS may leave a fetch reply unread.

OBS 33 (CEF 150) keeps an unread reply open, leaking a file handle and a block
of shared memory per request. The two heartbeats run for real under node with a
fake fetch whose reply records whether anything read its body; the remaining
fetches in the on-air pages are checked in comment-stripped source, because a
string assertion passes on a comment.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import NODE, run_world

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

ROOT = Path(__file__).resolve().parents[2]

# A reply that notes the first time anything reads it. cancel() is deliberately
# not a read: the remedy that was tested is reading to the end.
_REPLY = """
const makeReply = (status) => {
  const reply = { ok: status < 300, status, read: false };
  for (const name of ["text", "json", "arrayBuffer", "blob"]) {
    reply[name] = async () => { reply.read = true; return name === "json" ? {} : ""; };
  }
  return reply;
};
"""


@pytest.mark.parametrize("status", [200, 503])
def test_the_pixi_heartbeat_reads_its_reply(status):
    got = run_world(
        _REPLY
        + f"""
        const timers = [];
        globalThis.setInterval = (fn, ms) => {{ timers.push([fn, ms]); return 0; }};
        const replies = [];
        globalThis.fetch = (url) => {{
          if (url !== "/world/heartbeat") return new Promise(() => {{}});
          const r = makeReply({status}); replies.push(r); return Promise.resolve(r);
        }};
        await boot();
        const beat = timers.find(([, ms]) => ms === 15000);
        if (!beat) throw new Error("no 15s heartbeat timer");
        beat[0]();
        await settle();
        console.log(JSON.stringify({{ n: replies.length,
            read: replies.map((r) => r.read) }}));
        """
    )
    assert got == {"n": 1, "read": [True]}


@pytest.mark.parametrize("status", [200, 503])
def test_the_three_heartbeat_reads_its_reply(status):
    got = run_room3d(
        _REPLY
        + f"""
        const replies = [];
        net["/world/heartbeat"] = () => {{
            const r = makeReply({status}); replies.push(r); return r; }};
        await load(); await clock.advance(16000);
        out({{ n: replies.length, read: replies.map((r) => r.read), nav }});
        """
    )
    assert got["nav"] == [], (
        "a heartbeat answer must never trigger the renderer fallback")
    assert got["n"] >= 1
    assert all(got["read"])


def _code(path: str) -> str:
    """Page source with // and /* */ comments removed."""
    text = (ROOT / path).read_text()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?<![:\"'`])//[^\n]*", "", text)


ON_AIR = [
    "api/static/world/main.js",
    "api/static/world/monitors.js",
    "api/static/world3d/main.js",
    "api/static/world3d/feed.js",
    "api/templates/overlay_events.html",
    "api/templates/overlay_signals.html",
    "api/templates/charts.html",
    "api/templates/pixel_page.html",
    "api/templates/chart.html",
]


@pytest.mark.parametrize("path", ON_AIR)
def test_no_early_return_leaves_a_reply_unread(path):
    """Every `if (!X.ok)` branch must read X (or a later read must be reached
    first) - a down stack answers errors for hours."""
    code = _code(path)
    bad = []
    for m in re.finditer(r"if \(!(\w+)\.ok\)", code):
        branch = code[m.end() : m.end() + 160]
        end = re.search(r"\breturn\b", branch)   # the read must precede it
        branch = branch[: end.start()] if end else branch
        if not re.search(rf"{m.group(1)}\.(text|json|arrayBuffer|blob)\(", branch):
            bad.append(m.group(0))
    assert not bad, f"{path}: unread error replies: {bad}"


@pytest.mark.parametrize("status", [200, 503])
def test_the_three_bars_poll_reads_its_reply(status):
    """The two chart screens fetch /bars every 20 s for as long as OBS runs."""
    got = run_room3d(
        _REPLY
        + f"""
        const replies = [];
        for (const symbol of ["BTCUSDT", "ETHUSDT"]) {{
          net["/bars/" + symbol] = () => {{
            const r = makeReply({status}); replies.push(r); return r; }};
        }}
        await load(); await clock.advance(21000);
        out({{ n: replies.length, read: replies.map((r) => r.read), nav }});
        """
    )
    assert got["nav"] == []
    assert got["n"] >= 4
    assert all(got["read"])


@pytest.mark.parametrize("status", [200, 503])
def test_the_way_back_to_pixi_reads_every_reply_and_asks_one_at_a_time(status):
    """The failure ladder asks whether the server is up, for as long as it is not:
    hours of 503, or of requests that nobody answers."""
    got = run_room3d(
        _REPLY
        + f"""
        const replies = [];
        let open = 0, most = 0, hang = false, aborted = 0;
        net["/world"] = (options) => {{
          if (hang) {{
            most = Math.max(most, ++open);
            return new Promise((_, reject) => options.signal?.addEventListener(
              "abort", () => {{ open--; aborted++; reject(new Error("aborted")); }}));
          }}
          const r = makeReply({status}); replies.push(r); return r; }};
        (0, eval)(INLINE);
        hang = true; window.__roomFail("boot"); await clock.advance(60000);
        const asked = calls.length;
        hang = false; await clock.advance(60000);
        out({{ asked, most, open, aborted, n: replies.length,
              read: replies.map((r) => r.read), nav: nav.length }});
        """,
        url="/world?renderer=three&three_retry=1",
    )
    assert got["most"] == 1 and got["open"] == 0, "requests pile up"
    assert got["asked"] >= 3, "one that never ends must not end the asking"
    assert got["n"] >= (1 if status == 200 else 10) and all(got["read"])
    assert got["nav"] == (1 if status == 200 else 0)
