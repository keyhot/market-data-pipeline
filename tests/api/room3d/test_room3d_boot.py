# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 T4: the 3D page lives, reports honestly, and always ends in Pixi.

Each failure is made to happen: the shipped inline script and modules run in
node with a faked browser edge (tests/room3d_node.py), and the page they ask
for next is fetched from the real app with the server set to `three`.
"""

import json

import pytest

from api.renderer_choice import FALLBACK_REASONS, PIXI_SCRIPTS
from tests.room3d_node import THREE_URL, get_page, run_room3d
from tests.world_node import needs_node

pytestmark = needs_node

RETRY_URL = THREE_URL + "&three_retry=1"

# name -> (reason, modules, what goes wrong before load, after a good start)
FAILURES = {
    "module missing": ("modules", {"stage.js": None}, "", ""),
    "module will not link": (
        "modules", {"stage.js": "export const nothing = 1;"}, "", ""),
    "module syntax error": ("modules", {"stage.js": "export const ="}, "", ""),
    "no webgl2": ("no-webgl", {}, "gpu.webgl2 = false;", ""),
    "no float render targets": ("no-webgl", {}, "gpu.floats = false;", ""),
    "software renderer": (
        "software", {}, 'gpu.renderer = "ANGLE (Google, SwiftShader)";', ""),
    "exception in boot": (
        "boot", {}, 'el("room").appendChild = () => { throw new Error("x"); };', ""),
    "exception in every frame": (
        "render-error", {}, "", 'glCalls.clear = () => { throw new Error("x"); };'),
    "context lost for good": ("context-lost", {}, "", "loseContext();"),
    "context lost without an event": ("stalled", {}, "", "gpu.lost = true;"),
    "never draws a frame": ("no-first-frame", {}, "gpu.lost = true;", ""),
    "given back on a CPU rasteriser": (
        "software", {}, "", """loseContext(); await clock.advance(1000);
        gpu.renderer = "ANGLE (Google, SwiftShader)"; restoreContext();"""),
    "five frames a second for a minute": (
        "slow", {}, "", "paced(5); await clock.advance(62000);"),
    "no shader links": ("render-error", {}, "linked = () => false;", ""),
    "a shader of something new does not link": (
        "render-error", {}, "", """linked = () => false;
        const odd = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.MeshNormalMaterial());
        const picture = window.__world3d.picture(); picture.scene.add(odd); picture.bake();"""),
    "what was lost cannot be made again": (
        "render-error", {}, "", """
        window.__world3d.picture().bake = () => { throw new Error("x"); };
        loseContext(); await clock.advance(1000); restoreContext();"""),
}
# A reload would find the same machine.
NO_RETRY = ("software", "slow")
# `paced(n)`: the browser gives n animation frames a second. `linked(source)`: whether a
# program with this fragment shader links, as the driver would say.
BROWSER = """
let pace = null, linked = () => true;
const paced = (n) => { clearInterval(pace); clock.raf = !n; if (n) pace = setInterval(() => {
  const batch = rafs; rafs = new Map(); for (const fn of batch.values()) fn(clock.now); }, 1000 / n); };
glCalls.createShader = () => ({}); glCalls.createProgram = () => ({ text: "" });
glCalls.shaderSource = (shader, text) => { shader.text = text; };
glCalls.attachShader = (program, shader) => { program.text += shader.text; };
glCalls.getProgramParameter = (p, key) => key === glConst("LINK_STATUS") ? linked(p.text) : 0;
"""


def _break(name: str, url: str = THREE_URL) -> dict:
    _, modules, before, after = FAILURES[name]
    return run_room3d(
        BROWSER + f"""
        {before}
        await load(); await clock.advance(2000);
        const good = window.__world3d?.stats()?.frames ?? 0;
        {after}
        await clock.advance(28000);
        const sent = beats().length;
        await clock.advance(60000);
        out({{ nav, good, lateBeats: beats().length - sent,
              running: window.__world3d?.stats()?.running ?? false,
              reason: window.__roomFailed, text: el("fallback").textContent }});
        """,
        modules=modules,
        url=url,
    )


def _path(url: str) -> str:
    assert url.startswith("http://127.0.0.4:8000/world?"), "left its OBS shard"
    return url.removeprefix("http://127.0.0.4:8000")


@pytest.mark.parametrize(
    "start, retry, env",
    [
        ("/world", "/world?three_retry=1", ""),     # what OBS opens, nothing set
        (THREE_URL, RETRY_URL, "three"),
    ],
    ids=["nothing set", "three by name"],
)
@pytest.mark.parametrize("name", FAILURES)
def test_every_failure_ends_in_pixi_and_cannot_loop_back(name, start, retry, env):
    reason = FAILURES[name][0]
    assert reason in FALLBACK_REASONS
    url, loads = start, []
    while PIXI_SCRIPTS not in get_page(url, env=env):
        loads.append(url)
        assert len(loads) <= 2, f"reload loop: {loads}"
        result = _break(name, url)
        assert result["reason"] == reason
        assert len(result["nav"]) == 1, "one failure, one navigation"
        assert result["running"] is False
        assert result["lateBeats"] == 0, "a dead room kept reporting"
        assert result["text"], "the wait must not be a wordless dark frame"
        if FAILURES[name][3]:
            assert result["good"] > 30, "it was to break after a good start"
        url = _path(result["nav"][0])
    assert loads == ([start] if reason in NO_RETRY else [start, retry])
    assert url == f"/world?renderer=pixi&renderer_fallback={reason}"


@pytest.mark.parametrize("reason", FALLBACK_REASONS)
@pytest.mark.parametrize(
    "mark, retries",
    [(None, True), ("", True), ("0", True), ("1", False), ("abc", False),
     ("-1", False), ("0.5", False), ("NaN", False)],
)
def test_first_failure_retries_once_then_goes_to_pixi(reason, mark, retries):
    url = THREE_URL if mark is None else f"{THREE_URL}&three_retry={mark}"
    nav = run_room3d(
        f"""
        (0, eval)(INLINE);
        window.__roomFail({json.dumps(reason)});
        window.__roomFail("boot");
        await clock.advance(4900); const early = nav.length;
        await clock.advance(30000); out([early, ...nav]);
        """,
        url=url,
    )
    if retries and reason not in NO_RETRY:
        assert nav[0] == 0 and [_path(u) for u in nav[1:]] == [RETRY_URL]
    else:
        want = f"/world?renderer=pixi&renderer_fallback={reason}"
        assert [_path(u) for u in nav[1:]] == [want]


def test_it_leaves_only_when_the_server_answers():
    """Navigating into a restarting API puts the browser's error page on air."""
    result = run_room3d(
        """
        let answers = "refused";
        net["/world"] = () => {
          if (answers === "refused") throw new Error("connection refused");
          if (answers === "hangs") return new Promise(() => {});
          return { ok: answers === "ok", text: async () => "" };
        };
        (0, eval)(INLINE);
        window.__roomFail("boot");
        const seen = [];
        for (const next of ["hangs", "503", "ok"]) {
          await clock.advance(60000); seen.push(nav.length); answers = next;
        }
        await clock.advance(60000); seen.push(nav.length);
        out(seen);
        """,
        url=RETRY_URL,
    )
    assert result == [0, 0, 0, 1]


def test_a_room_that_works_never_leaves_and_draws_30_frames_a_second():
    frames, nav, text, room = run_room3d(
        """
        const waiting = el("fallback").textContent;
        await load(); await clock.advance(60000);
        out([__world3d.stats().frames, nav, [waiting, el("fallback").textContent],
             el("room").children.length]);
        """
    )
    assert 1780 <= frames <= 1801
    assert nav == []
    assert text == ["Waking the world…", ""]
    assert room == 1


@pytest.mark.parametrize("jitter", [0, 3])
def test_a_30_fps_source_is_not_halved_by_the_frame_cap(jitter):
    frames = run_room3d(
        f"""
        const {{ createStage }} = await R("stage.js");
        const stage = createStage({{ mount: el("room"), size: {{ width: 960, height: 480 }}, onFail() {{}} }});
        stage.start();
        for (let i = 1; i <= 300; i++) {{
          const batch = rafs; rafs = new Map();
          const now = i * 1000 / 30 + (i % 2 ? {jitter} : -{jitter});
          for (const fn of batch.values()) fn(now);
        }}
        out(stage.stats().frames);
        """
    )
    assert frames >= 299


def test_frames_are_counted_by_the_render_loop_only():
    """Timers go on, the browser stops asking for frames: the count stands
    still and says so. OBS does this to an off-program source (KI-082), so it
    is not a failure, and the room carries on when it is shown again."""
    result = run_room3d(
        """
        await load(); await clock.advance(15000);
        clock.raf = false; await clock.advance(300000);
        const paused = beats().map((b) => b.body.frames);
        clock.raf = true; await clock.advance(15000);
        out({ paused, resumed: beats().at(-1).body.frames, nav });
        """
    )
    assert len(result["paused"]) == 21
    assert len(set(result["paused"][1:])) == 1
    assert result["resumed"] > result["paused"][-1] + 400
    assert result["nav"] == []


def test_the_heartbeat_posts_page_world_renderer_three_and_the_frame_count():
    beats = run_room3d(
        """
        net["/world/heartbeat"] = () => { throw new Error("api is down"); };
        await load(); await clock.advance(46000);
        out(beats().map((b) => [Math.round(b.at / 100), b.method, b.body]));
        """
    )
    assert [(at, method) for at, method, _ in beats] == [
        (150, "POST"), (300, "POST"), (450, "POST")]
    for index, (_, _, body) in enumerate(beats, 1):
        assert body.keys() == {"page", "frames", "renderer"}
        assert (body["page"], body["renderer"]) == ("world", "three")
        assert abs(body["frames"] - 450 * index) <= 3


@pytest.mark.parametrize("bad, fails", [(2, False), (3, True)])
def test_three_bad_frames_in_a_row_fail_but_two_do_not(bad, fails):
    result = run_room3d(
        f"""
        const {{ createStage }} = await R("stage.js");
        const reasons = [];
        const stage = createStage({{ mount: el("room"), size: {{ width: 960, height: 480 }},
                                    onFail: (r) => reasons.push(r) }});
        let n = 0;
        // Three rounds of `bad` broken frames with one good frame between.
        stage.onTick(() => {{ if (n++ % ({bad} + 1) < {bad}) throw new Error("x"); }});
        stage.start(); await clock.advance(400);
        out({{ reasons, stats: stage.stats() }});
        """
    )
    assert result["reasons"] == (["render-error"] if fails else [])
    assert result["stats"]["running"] is not fails
    assert (result["stats"]["frames"] == 0) is fails


def test_a_restored_context_does_not_fail():
    result = run_room3d(
        """
        await load(); await clock.advance(2000);
        const seen = [];
        for (let i = 0; i < 3; i++) {
          const event = loseContext();
          const at = __world3d.stats().frames;
          await clock.advance(4500);
          seen.push([event.defaultPrevented, __world3d.stats().frames - at]);
          restoreContext(); await clock.advance(2000);
          seen.push(__world3d.stats().frames - at);
        }
        await clock.advance(20000);
        out({ seen, nav, failed: window.__roomFailed ?? null });
        """
    )
    assert result["nav"] == [] and result["failed"] is None
    for lost, after in zip(result["seen"][::2], result["seen"][1::2], strict=True):
        assert lost == [True, 0], "no frame counts while the context is gone"
        assert after > 50


@pytest.mark.parametrize("name, life", {
    "ten frames a second": "paced(12); await clock.advance(300000);",
    "a slow start that gets better": "paced(4); await clock.advance(50000); paced(0);",
    "off program for hours, now and then on": """for (let i = 0; i < 4; i++) {
        clock.raf = false; await clock.advance(120000); clock.raf = true; await clock.advance(3000); }""",
    "slow, but off program in between": """for (let i = 0; i < 4; i++) {
        paced(5); await clock.advance(50000); paced(0); clock.raf = false; await clock.advance(5000); }""",
    "slow in a page nobody sees": "document.hidden = true; paced(3); await clock.advance(300000);",
    "a loss in the middle that recovers": """for (let i = 0; i < 3; i++) {
        paced(5); await clock.advance(45000); loseContext(); await clock.advance(4000); restoreContext(); }""",
}.items())
def test_the_slow_guard_leaves_a_room_alone(name, life):
    got = run_room3d(BROWSER + f"""
        await load(); {life} paced(0); await clock.advance(20000);
        const at = window.__world3d.stats().frames; await clock.advance(1000);
        out({{ nav, failed: window.__roomFailed ?? null, still: window.__world3d.stats().frames - at }});""")
    assert got["nav"] == [] and got["failed"] is None and got["still"] >= 29


def test_a_program_that_does_not_link_because_the_context_went_is_no_failure():
    got = run_room3d(BROWSER + """
        let once = 0; await load(); await clock.advance(1000);
        // The context goes again while the room is being drawn anew after a loss.
        linked = () => { if (once++) return true; gpu.lost = true; return false; };
        loseContext(); await clock.advance(500); restoreContext(); await clock.advance(50);
        loseContext(); await clock.advance(1000); restoreContext(); await clock.advance(20000);
        out([once > 1, nav, window.__roomFailed ?? null, window.__world3d.stats().frames > 500]);""")
    assert got == [True, [], None, True]


STATE = {
    "symbols": {"BTCUSDT": {"mood": "calm"}},
    "prices": {"BTCUSDT": 97412},
    "model": {"reaction": {"mood": "panicked"},
              "accuracy": {"wins": 5, "losses": 4, "window": 9, "hit_rate": 0.55}},
    "trader": None,
}


@pytest.mark.parametrize(
    "answer",
    [
        "({ ok: false, status: 404 })",
        "({ ok: true, json: async () => { throw new Error('not json'); } })",
        "ok(null)",
        "(() => { throw new Error('connection refused'); })()",
        "new Promise(() => {})",
    ],
)
def test_a_failed_state_request_keeps_the_last_frame(answer):
    told = {**STATE, "room": {"facts": {"call_lines": {
        "BTCUSDT": {"value": "Robot: no guess right now"}}}}}
    result = run_room3d(
        f"""
        net["/world/state"] = () => ok({json.dumps(told)});
        await load(); await clock.advance(1000);
        const words = () => JSON.stringify(__world3d.feed().data.chart1.said);
        const before = words();
        net["/world/state"] = () => {answer};
        await clock.advance(121000);
        out({{ before, after: words(), nav, frames: __world3d.stats().frames,
              asked: calls.filter((c) => c.url === "/world/state?room=1")
                          .map((c) => Math.round(c.at / 1000)) }});
        """
    )
    assert "Robot: no guess right now" in result["before"]
    assert result["after"] == result["before"]
    assert result["asked"] == [0, 60, 120]
    assert result["nav"] == [] and result["frames"] > 3600


def test_an_empty_world_still_gets_a_drawn_room():
    drawn, nav = run_room3d(
        """
        net["/world/state"] = () => ({ ok: false, status: 404 });
        await load(); await clock.advance(1000);
        out([window.__worldDrawn, nav]);
        """
    )
    assert drawn is True and nav == []


def test_one_event_source_only():
    """KI-013: six connections per origin, shared by every OBS source."""
    urls, paths = run_room3d(
        """
        await load(); await clock.advance(200000);
        sources[0].onmessage({ data: JSON.stringify({
          event_type: "commentary_spoken", payload: { character: "optimist",
          text: "<b>up</b>" } }) });
        sources[0].onmessage({ data: JSON.stringify({
          event_type: "signal_resolved", severity: 1, payload: {} }) });
        await clock.advance(1000);
        out([sources.map((s) => s.url),
             [...new Set(calls.map((c) => c.url))].sort()]);
        """
    )
    assert urls == ["/stream/world/events?room=1"]
    # The chart screens poll bars (T9); nothing else is fetched.
    assert paths == ["/bars/BTCUSDT?interval=1m&limit=120",
                     "/bars/ETHUSDT?interval=1m&limit=120",
                     "/world/heartbeat", "/world/state?room=1"]


def test_boot_sets_worldDrawn_after_the_first_rendered_frame():
    result = run_room3d(
        """
        let answer;
        net["/world/state"] = () => new Promise((r) => { answer = r; });
        await load(); await clock.advance(500);
        const waiting = window.__worldDrawn ?? false;
        clock.raf = false;
        answer(ok({})); await clock.advance(500);
        const noFrame = window.__worldDrawn ?? false;
        clock.raf = true; await clock.advance(100);
        out([waiting, noFrame, window.__worldDrawn]);
        """
    )
    assert result == [False, False, True]


def test_modules_arriving_after_the_page_gave_up_do_not_start_a_second_room():
    result = run_room3d(
        """
        (0, eval)(INLINE); await clock.advance(10100);
        await R("main.js"); await clock.advance(20000);
        out([el("room").children.length, sources.length, nav.length]);
        """
    )
    assert result == [0, 0, 1]


def test_a_beat_without_renderer_is_pixi_and_health_names_the_renderer():
    from fastapi.testclient import TestClient

    from api import main

    client = TestClient(main.app)
    seen = []
    for extra in ({}, {"renderer": "three"}):
        client.post("/world/heartbeat", json={"page": "world", "frames": 7} | extra)
        pages = client.get("/health").json()["data"]["renderer"]["pages"]
        seen.append(pages["testserver"]["renderer"])
    assert seen == ["pixi", "three"]
