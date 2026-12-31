# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""S24 R3: the robot's body in the picture and the bubble beside it: nothing is covered."""

import json

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import needs_node

pytestmark = needs_node

# `cover()`: how many picture pixels of the glass of each screen lie behind the robot, from
# the triangles of its real shapes in the pose it is in.
BODY = """
const K = await R("kit.js"), P = await R("panels.js"), B = await R("robot.js"), U = await R("puppet.js"), S = await R("speech.js"), PL = await R("places.js");
P.hangPanels(); K.room.updateMatrixWorld(true);
const robot = B.buildRobot(K.V(PL.PLACES.home.x, 0, PL.PLACES.home.z), PL.PLACES.home.turn); robot.group.scale.setScalar(.895); robot.group.updateMatrixWorld(true);
const meshes = []; robot.group.traverse((o) => { if (o.isMesh) meshes.push(o); });
const it = U.makePuppet(robot), glass = [...P.panels.values()].map(({ name, tl, tr, bl, br }) => { const x = Math.min(tl[0], bl[0]), y = Math.min(tl[1], tr[1]); return [name, x + 1, y + 1, Math.max(tr[0], br[0]) - 1, Math.max(bl[1], br[1]) - 1]; });
const live = (seconds, each = () => {}) => { for (let i = 0; i < Math.round(seconds * 15); i++) { it.tick(1 / 15, false); each(); } };
const arrive = (each) => { let n = 0; do { live(1 / 15, each); } while (!it.there && ++n < 600); live(1.4, each); return n / 15; };
const v = new THREE.Vector3(), map = new Uint8Array(960 * 480);
function body(meshes_ = meshes, project = K.project) {
  map.fill(0); robot.group.updateMatrixWorld(true);
  for (const m of meshes_) {
    if (m.scale.x < .01 || m.matrixWorld.getMaxScaleOnAxis() < .01) continue;
    const at = m.geometry.attributes.position, index = m.geometry.index, pts = [];
    for (let i = 0; i < at.count; i++) pts.push(project(v.fromBufferAttribute(at, i).applyMatrix4(m.matrixWorld)));
    const n = index ? index.count : at.count;
    for (let i = 0; i < n; i += 3) {
      const [a, b, c] = [0, 1, 2].map((k) => pts[index ? index.getX(i + k) : i + k]), area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (Math.abs(area) < 1e-6) continue;
      for (let y = Math.max(0, Math.ceil(Math.min(a[1], b[1], c[1]) - .5)); y <= Math.min(479, Math.max(a[1], b[1], c[1]) - .5); y++) for (let x = Math.max(0, Math.ceil(Math.min(a[0], b[0], c[0]) - .5)); x <= Math.min(959, Math.max(a[0], b[0], c[0]) - .5); x++) {
        const px = x + .5, py = y + .5, side = (p, q) => ((q[0] - p[0]) * (py - p[1]) - (q[1] - p[1]) * (px - p[0])) * Math.sign(area);
        if (side(a, b) >= 0 && side(b, c) >= 0 && side(c, a) >= 0) map[y * 960 + x] = 1;
      }
    }
  }
}
const within = (x0, y0, x1, y1) => { let n = 0; for (let y = Math.ceil(y0); y < y1; y++) for (let x = Math.ceil(x0); x < x1; x++) n += map[y * 960 + x]; return n; };
const cover = () => { body(); const out = {}; for (const [name, ...r] of glass) { const n = within(...r); if (n) out[name] = n; } return out; };
"""


def test_nothing_of_it_hides_a_screen_wherever_it_stands_and_whatever_it_does():
    got = run_room3d(BODY + """const seen = {}; let joints = 0; robot.group.traverse((o) => { if (o.isGroup || o.type === "Group") joints++; });
      for (const place of Object.keys(PL.PLACES)) { it.hold("stand"); it.pointAt(null); it.lookAt(null); it.goTo(place); arrive(); seen[place] = cover();
        const act = { home: Object.keys(U.POSES), chart1: ["think"], chart2: ["think"], rack: ["reach"], desk: [] }[place];
        for (const pose of act) { if (pose === "reach") { it.turnTo("rack"); arrive(); } it.hold(pose); live(2); seen[place + " " + pose] = cover(); } it.hold("stand"); live(1);
        for (const sight of place === "rack" ? [] : ["chart1", "chart2", "window", "trader"]) { it.turnTo(sight); it.lookAt(sight); arrive(); seen[place + " to " + sight] = cover(); it.turnTo(null); it.lookAt(null); }
        for (const chart of place.startsWith("chart") ? [place] : ["chart1"].filter(() => place === "home")) { it.turnTo(chart); it.lookAt(chart); it.pointAt(chart); live(3); seen[place + " shows " + chart] = [it.pointing, cover()]; it.pointAt(null); it.lookAt(null); live(1); } }
      out({ seen, joints });""", timeout=120)
    bad = {k: v for k, v in got["seen"].items() if (v[1] if isinstance(v, list) else v)}
    assert bad == {}
    assert all(v[0] for v in got["seen"].values() if isinstance(v, list))
    assert got["joints"] <= 64


def test_a_raised_arm_is_clear_of_its_head_and_of_the_chart_in_every_view_that_shows_it():
    """The happiest close-up: an arm in front of the head or the chart is a dark lump on both."""
    got = run_room3d(BODY + """const C = await R("cameras.js"), of = (joint) => { const l = []; joint.traverse((o) => { if (o.isMesh && o.geometry.type !== "TubeGeometry") l.push(o); }); return l; };
      const arm = of(robot.joints.elbow[1]), head = of(robot.joints.head), seen = {};
      const views = { wide: [K.project, P.panels, "chart1"] };
      for (const [name, chart] of [["btc", "chart1"], ["eth", "chart2"]]) { const view = C.viewOf(name, C.SHOTS[name]); views[name] = [(q) => view.project(q), C.panelsIn(view, P.panels), chart]; }
      for (const pose of ["raise", "wave"]) { it.hold(pose); live(3);
        for (const [name, [project, panels, chart]] of Object.entries(views)) {
          body(head, project); const its = map.slice(); body(arm, project);
          const { tl, tr, bl, br } = panels.get(chart), glass = within(Math.min(tl[0], bl[0]) + 1, Math.min(tl[1], tr[1]) + 1, Math.max(tr[0], br[0]) - 1, Math.max(bl[1], br[1]) - 1);
          let both = 0, all = 0; for (let i = 0; i < map.length; i++) { all += map[i]; both += map[i] & its[i]; }
          seen[pose + " " + name] = [all > 300, both, glass]; } it.hold("stand"); live(2); }
      out(seen);""")
    assert len(got) == 6 and {k: v for k, v in got.items() if v != [True, 0, 0]} == {}


def test_no_cable_of_an_arm_ends_in_the_air():
    """Both ends of it lie in a part of the same limb, so they stay there however it folds."""
    got = run_room3d(BODY + """const loose = []; let cables = 0;
      for (const e of robot.joints.elbow) for (const t of e.children) { if (t.geometry?.type !== "TubeGeometry") continue; cables++;
        const at = t.geometry.attributes.position, ring = t.geometry.parameters.radialSegments + 1, rest = e.children.filter((o) => o.isMesh && o !== t);
        for (const from of [0, at.count - ring]) { const mid = new THREE.Vector3(); for (let i = 0; i < ring - 1; i++) mid.add(v.fromBufferAttribute(at, from + i)); mid.divideScalar(ring - 1).applyMatrix4(t.matrix);
          if (!rest.some((o) => { o.geometry.computeBoundingBox(); o.updateMatrix(); return o.geometry.boundingBox.clone().applyMatrix4(o.matrix).containsPoint(mid); })) loose.push(mid.toArray()); } }
      out([cables, loose]);""")
    assert got == [2, []]


def test_on_its_way_it_passes_the_small_screens_quickly_and_the_charts_never():
    got = run_room3d(BODY + """const time = {}, run = {}; let ticks = 0;
      const each = () => { if (ticks++ % 3) return; const over = cover(); for (const [name] of glass) { run[name] = over[name] ? (run[name] ?? 0) + .2 : 0; if (run[name]) time[name] = Math.max(time[name] ?? 0, run[name]); } };
      for (const [to, look] of [["chart1", "chart1"], ["home", null], ["chart2", "chart2"], ["home", null], ["rack", "rack"], ["home", null], ["desk", "window"], ["home", null]]) { it.goTo(to); it.lookAt(look); arrive(each); }
      out(time);""", timeout=120)
    assert not {"chart1", "chart2", "sign", "fear"} & set(got)
    assert all(seconds <= 3 for seconds in got.values()), got


def test_a_bubble_finds_a_place_beside_either_and_never_over_a_screen_or_a_head():
    got = run_room3d(BODY + """const heads = [[1, 0]], lines = ["Up it goes!", "Bitcoin moved 14 sigma - that is outside the usual range.", "The trader opened a new position in Ethereum. Fingers crossed!"], found = {};
      const taken = glass.map(([, x0, y0, x1, y1]) => [x0 - 1, y0 - 1, x1 - x0 + 2, y1 - y0 + 2]), h = new THREE.Vector3(), said = [];
      for (const place of Object.keys(PL.PLACES)) { it.goTo(place); arrive(); const [x, y] = K.project(it.headAt(h)); said.push([place, [x - 34, y - 28, 68, 62]]); }
      said.push(["trader", [655, 235, 40, 48]]);
      for (const [who, head] of said) for (const text of lines) { const rows = S.wrapText(text), w = 130, tall = 12 + rows.length * 11, at = S.placeBubble(head, w, tall, taken);
        (found[who] ??= []).push(at && !taken.some((one) => S.meets(at.box, one)) && !S.meets(at.box, head) && at.box[0] >= 0 && at.box[0] + w <= 960); }
      out(found);""")
    assert set(got) == {"home", "chart1", "chart2", "rack", "desk", "trader"}
    assert all(all(v) for v in got.values()), got


def test_words_are_whole_or_not_said():
    got = run_room3d("""const S = await R("speech.js"), long = "It moved more than it did in any hour of the last week, and that is why everyone looks at this chart now and nobody at the other one, which did nothing at all today.";
      const lines = S.wrapText("Bitcoin moved 14 sigma - that is outside the usual range.");
      out({ joined: lines.join(" "), rows: lines.length, long: S.wording([long]), brief: S.wording([long, "Shorter words."]), none: [S.wording([]), S.wording([null, undefined, "", "  ", 5]), S.wording(["Donaudampfschifffahrtsgesellschaftskapitaensmuetze"]), S.wording(["\u4f60\u597d"])],
            seconds: ["Up!", "Bitcoin moved 14 sigma - that is outside the usual range.", "x ".repeat(200)].map((t) => S.secondsFor([t])) });""")
    assert got["joined"] == "Bitcoin moved 14 sigma - that is outside the usual range." and got["rows"] <= 4
    assert got["long"] is None and got["brief"] == ["Shorter words."] and got["none"] == [None] * 4
    assert got["seconds"][0] == 5 and 5 < got["seconds"][1] < 9 and got["seconds"][2] == 9


def test_every_line_of_the_director_can_be_said():
    """The phrase banks (stream/director/phrases.py), filled in, in letters the room has."""
    import re

    from stream.director import phrases
    from world.captions import spoken_text

    texts = []
    names = [vars(phrases)[n] for n in vars(phrases) if n.isupper()]
    while names:
        one = names.pop()
        if isinstance(one, str):
            texts.append(one)
        elif isinstance(one, dict):
            names += one.values()
        elif isinstance(one, (list, tuple, set, frozenset)):
            names += one
    lines = []
    for text in texts:
        if " " in text:
            filled = re.sub(r"\{[^}]*\}", "12.34", re.sub(r"\{symbol[^}]*\}", "BTCUSDT", text))
            lines.append(spoken_text(filled, {"BTCUSDT": "Bitcoin"}) or filled)
    assert len(lines) > 30
    bad = run_room3d(f"""const S = await R("speech.js"); out({json.dumps(lines)}.filter((t) => S.wording([t])?.join(" ") !== t));""")
    assert bad == []


SPEECH = """
const S = await R("speech.js"), shown = []; (await R("panels.js")).hangPanels(); let t = 0, ready = true, free = true, wrote = 0;
const say = S.makeSpeech({ headOf: (who) => (who === "robot" ? [222, 200, 68, 62] : [655, 235, 40, 48]), write: () => { wrote++; }, ready: () => ready, show: (on) => shown.push([Math.round(t * 10) / 10, on]) });
const go = (seconds) => { for (let i = 0; i < seconds * 30; i++) { t += 1 / 30; say.tick(1 / 30, () => free); } };
"""


def test_one_bubble_at_a_time_for_five_to_nine_seconds():
    got = run_room3d(SPEECH + """say.say("robot", ["Up it goes!"]); say.say("trader", ["Not so fast, my friend."]); go(1); const first = say.now?.who ?? null; go(30); out({ shown, first, wrote, now: say.now ?? null });""")
    on = [t for t, up in got["shown"] if up]
    off = [t for t, up in got["shown"] if not up]
    assert got["first"] == "robot" and len(on) == 2 and got["wrote"] == 2 and got["now"] is None
    assert on[1] > off[0] and all(4.9 <= b - a <= 9.1 for a, b in zip(on, off, strict=True))


def test_a_line_waits_for_a_walk_and_is_dropped_when_it_is_old():
    got = run_room3d(SPEECH + """free = false; say.say("robot", ["Up it goes!"]); go(5); const early = shown.length; free = true; go(1); const then = shown.length; go(20);
      free = false; say.say("robot", ["Down it goes!"]); go(60); free = true; go(5); out([early, then, shown.filter(([, on]) => on).length]);""")
    assert got == [0, 1, 1]


def test_the_page_has_no_words_of_its_own_for_them():
    """What they say comes from Python: main.js hands on `room.said`, `room.brief` or the
    director's text, and nothing else calls `say`."""
    import re

    from tests.room3d_node import WORLD3D_MODULE_DIR

    calls = {}
    for path in WORLD3D_MODULE_DIR.glob("*.js"):
        text = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(), flags=re.S)
        for found in re.findall(r"speech\.say\([^;]*;", text):
            calls.setdefault(path.name, []).append(found)
    assert calls == {"main.js": ["speech.say(who, [room?.said, room?.brief, room?.said ? null : payload?.text]);"]}


def test_a_lost_worker_still_gives_a_trader_and_his_light_is_neutral():
    got = run_room3d("""const B = await R("bodies.js"), T = await R("trader_core.js"), P = await R("pack.js"), W2 = await R("wardrobe.js"), kept = [];
      const w = W2.makeWardrobe(), made = B.fetchBodies({ keep: (n, head, buf) => kept.push([n, w.body(head, buf).lowest > 0]), build: async (n) => P.pack(T.makeBody(n)), make: () => { throw new Error("no worker"); } });
      await made.first; const set = (l) => { w.lit(l); return w.light.toArray(); };
      out({ kept, light: w.light.toArray(), none: set(undefined), all: set({ level: .5, tint: -1, glow: 1, beacon: -.5 }), part: set({ glow: .5 }), odd: set({ level: NaN, tint: 9, glow: -1, beacon: "x" }), why: made.failed });""")
    assert got == {"kept": [["asleep", True]], "light": [0] * 4, "none": [0] * 4, "all": [0.5, -1, 1, -0.5], "part": [0, 0, 0.5, 0], "odd": [0, 1, 0, 0], "why": "none: no worker"}


WORKERS = """
const B = await R("bodies.js"), made = [], kept = [];
class Fake { constructor() { this.list = null; this.over = false; made.push(this); } postMessage(what) { this.list = what; } terminate() { this.over = true; }
  give(...names) { for (const spec of names) this.onmessage({ data: { type: "body", spec, head: {}, buf: null } }); } }
const him = B.fetchBodies({ keep: (n) => kept.push(n), build: async () => ({ head: {}, buf: null }), make: () => new Fake() });
"""


def test_a_worker_that_dies_is_started_again_for_what_is_missing_three_times_and_then_left():
    got = run_room3d(WORKERS + """const [a, b, c] = B.SPECS; made[0].give(a, b); made[0].onerror({ message: "gone" }); made[0].give(c);
      await clock.advance(29000); const early = made.length; await clock.advance(2000); const second = made[1].list; made[1].give(c);
      for (let i = 0; i < 40; i++) await clock.advance(30000);           // now they say nothing
      out({ kept: kept.length, first: a === kept[0], early, asked: [made[0].list.specs.length - second.specs.length, second.specs.includes(a), made[0].list.rest > 0, second.rest > 0],
            tries: made.length, over: made.every((w) => w.over), left: him.stats.count, why: him.failed, most: B.SPECS.length - made.at(-1).list.specs.length });""")
    assert got == {"kept": 3, "first": True, "early": 1, "asked": [2, False, True, True], "tries": 4, "over": True,
                   "left": 3, "why": "silent", "most": 3}


def test_a_second_worker_can_finish_what_the_first_began():
    got = run_room3d(WORKERS + """made[0].onerror({}); await him.first; const alone = [...kept]; await clock.advance(31000);
      made[1].give(...made[1].list.specs); made[1].onmessage({ data: { type: "done" } }); await clock.advance(600000);
      out({ alone, all: new Set(kept).size === B.SPECS.length && kept.length === B.SPECS.length, tries: made.length, over: made[1].over, done: him.stats.all !== null });""")
    assert got == {"alone": ["asleep"], "all": True, "tries": 2, "over": True, "done": True}


def test_bodies_are_made_without_hurry_the_poses_first_but_never_silently():
    """A room that opens must not take a whole core, and 30 s without a word is a fault."""
    got = run_room3d("""globalThis.self = globalThis; const log = []; globalThis.postMessage = (m) => log.push(m.type === "body" ? m.spec : m.type);
      const B = await R("bodies.js"), { POSES } = await R("poses.js"); await R("bodies_worker.js");
      let at = 0, took = 100; performance.now = () => (at += took); globalThis.setTimeout = (go, ms) => { log.push(Math.round(ms)); queueMicrotask(go); };
      await self.onmessage({ data: { specs: B.SPECS, rest: B.REST } }); const all = log.splice(0);
      took = 5000; await self.onmessage({ data: { specs: B.SPECS.slice(0, 3), rest: B.REST } });
      out({ first: B.SPECS.slice(0, Object.keys(POSES).length - 1), poses: Object.keys(POSES), names: all.filter((x) => typeof x === "string"), rests: [...new Set(all.filter(Number))], specs: B.SPECS, slow: log.filter(Number), ways: B.BLENDS.length });""")
    assert set(got["first"]) == set(got["poses"]) - {"stretching"} and got["first"][0] == "asleep"
    assert got["names"] == [*got["specs"], "done"] and len(got["rests"]) == 1 and got["rests"][0] >= 1100
    assert got["slow"] and max(got["slow"]) + 5000 < 30000


def test_the_trader_is_drawn_for_the_camera_of_the_room():
    """The worker has no three.js, so his files keep the camera's numbers themselves."""
    got = run_room3d("""const K = await R("kit.js"), C = await R("trader_cam.js"), own = Object.keys(C); const p = [[-1.2, 1.1, 2.3], [0, 0, 0], [-2, .5, 3]];
      out({ own, kit: p.map((q) => K.project(new THREE.Vector3(...q))), his: p.map((q) => (C.project ?? C.toPixel)(q)) });""")
    for a, b in zip(got["kit"], got["his"], strict=True):
        assert b[:2] == pytest.approx(a[:2], abs=0.02)


def test_his_close_up_is_the_same_camera_for_his_face_as_for_the_room():
    got = run_room3d("""const { SHOTS, viewOf } = await R("cameras.js"), { CLOSE } = await R("trader_cam.js"), view = viewOf("trader", SHOTS.trader); const p = [[-1.2, 1.1, 2.3], [-1.27, 1.25, 2.42], [-1.6, .5, 1.9]];
      out({ room: p.map((q) => { const v = new THREE.Vector3(...q); return [...view.project(v), view.depth(v)]; }), his: p.map((q) => [...CLOSE.project(q), CLOSE.depth(q)]), back: p.map((q) => CLOSE.at(CLOSE.ray(...CLOSE.project(q)), CLOSE.depth(q))), p });""")
    for a, b in zip(got["room"] + got["p"], got["his"] + got["back"], strict=True):
        assert b == pytest.approx(a, abs=0.001)


def test_nothing_is_exported_that_nobody_asks_for():
    """A name counts if another module, a flat page, the lab or a test uses it."""
    import re
    from pathlib import Path

    from tests.room3d_node import WORLD3D_MODULE_DIR

    root = Path(__file__).resolve().parents[3]
    texts = {path: path.read_text() for path in WORLD3D_MODULE_DIR.glob("*.js")}
    users = {path: path.read_text() for folder in ("tests", "tools", "scripts", "api/templates", "api/static/pixel") for path in (root / folder).rglob("*") if path.suffix in (".py", ".js", ".html") and path != Path(__file__)} | texts
    users[Path(__file__)] = Path(__file__).read_text()
    unused = []
    for path, text in texts.items():
        for name in re.findall(r"^export (?:async )?(?:function|const|let|class) (\w+)", text, re.M):
            inside = len(re.findall(rf"\b{name}\b", re.sub(r"//.*", "", text)))
            if inside < 2 and not any(re.search(rf"\b{name}\b", other) for user, other in users.items() if user != path):
                unused.append(f"{path.name}: {name}")
    assert unused == []


def test_every_module_of_the_room_can_be_loaded():
    got = run_room3d("""const { readdirSync } = await import("node:fs"), { fileURLToPath } = await import("node:url"), bad = [];
      globalThis.self = globalThis; await R("main.js");
      const files = readdirSync(fileURLToPath(ROOT + "world3d")).filter((n) => n.endsWith(".js"));
      for (const name of files) await R(name).catch((e) => bad.push(name + ": " + e.message));
      out([files.length > 20, bad]);""")
    assert got == [True, []]


def test_no_expression_has_loose_dark_pixels_on_the_forehead():
    """Single hairs above the brows read as dirt, close by and from afar."""
    got = run_room3d("""const { FACES } = await R("faces.js"), high = {};
      for (const [name, views] of Object.entries(FACES)) for (const [view, { at, px }] of Object.entries(views)) {
        const dots = px.flatMap((row, r) => [...row].map((c, k) => [k, r, c])), brows = dots.filter(([, , c]) => c === "b"), x = brows.map(([k]) => k), over = dots.filter(([k, , c]) => "ikK".includes(c) && k >= Math.min(...x) && k <= Math.max(...x)); // beside them is his ear
        high[name + " " + view] = [brows, over].map((l) => at[1] + Math.min(...l.map(([, r]) => r))); }
      out(high);""")
    assert len(got) == 14 and {name: v for name, v in got.items() if v[1] < v[0]} == {}


def test_every_pose_has_a_face_of_its_own_that_lies_on_his_head():
    """The pictures are drawn for one head, turned one way: another head or another turn leaves
    them beside it. `far` for the whole room, `near` for his close-up, and each in one of them only."""
    got = run_room3d("""const T = await R("trader_core.js"), C = await R("trader_cam.js"), { POSES } = await R("poses.js"), { FACES } = await R("faces.js"), off = {}, faces = {};
      for (const [pose, { face, place }] of Object.entries(POSES)) { faces[pose] = face; const g = T.makeBody(pose), hd = T.headBody(g.joints), { toLocal } = C.placement(place);
        for (const [view, cam] of [["far", C.WHOLE], ["near", C.CLOSE]]) { const dots = g.pts.filter((p) => (p.mat & T.ONLY[view])); let miss = 0;
          for (const { q } of dots) { const w = g.world(q), d = cam.ray(...cam.project(w)), on = toLocal(cam.at(d, cam.depth(w) + .035)); if (Math.abs(Math.min(hd.f(...on), hd.hair(...on))) > .004) miss++; }
          off[pose + " " + view] = [dots.length === FACES[face][view].px.join("").replaceAll(".", "").length, miss / dots.length]; } }
      out({ off, faces });""", timeout=120)
    assert all(pose == face for pose, face in got["faces"].items()) and len(got["off"]) == 14
    assert {k: v for k, v in got["off"].items() if not v[0] or v[1] > .04} == {}


def test_a_turn_never_joins_an_eye_to_its_brow():
    got = run_room3d("""const T = await R("trader_core.js"), B = await R("bodies.js"), letter = (p) => T.MATERIALS[p.mat % 64][0].slice(3), most = {};
      const count = (g) => { const n = {}; for (const p of g.pts) if (p.mat & T.ONLY.far) n[letter(p)] = (n[letter(p)] ?? 0) + 1; return n; };
      for (const [a, b] of B.BLENDS) { const from = count(T.makeBody(a)), to = count(T.makeBody(b)), mid = count(T.makeBody(`${a}:${b}:0.429`)); most[a + " " + b] = "bi".split("").map((c) => mid[c] / Math.max(from[c], to[c])); }
      out(most);""", timeout=120)
    assert len(got) == 6 and {k: v for k, v in got.items() if max(v) > 1.6} == {}


def test_finger_lines_are_one_step_darker_than_the_hand_and_his_head_is_beside_the_lamp_when_he_works():
    got = run_room3d("""const T = await R("trader_core.js"), C = await R("trader_cam.js"), { POSES } = await R("poses.js"), dark = {}, near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); let lines = 0;
      for (const pose of Object.keys(POSES)) { const g = T.makeBody(pose), j = g.joints; for (const { mat, q } of g.pts) if ((near(q, j.wristN) < .13 || near(q, j.wristF) < .13) && near(q, j.head) > .17) { const name = T.MATERIALS[mat % 64][0]; if (/^ink[2345]$/.test(name)) lines++; if (name === "ink2") dark[pose] = (dark[pose] ?? 0) + 1; } }
      const g = T.makeBody("working"), head = g.parts.filter((p) => /^(hair|fade.)$/.test(T.MATERIALS[p.mat][0])); let right = 0;
      for (const { raw: { P }, matrix: m } of head) for (let i = 0; i < P.length; i += 3) right = Math.max(right, C.project(g.world([0, 1, 2].map((k) => m[k] * P[i] + m[4 + k] * P[i + 1] + m[8 + k] * P[i + 2] + m[12 + k])))[0]);
      out({ dark, lines, head: head.length, past: right - C.project([-.36, 1.13, .82])[0] });""", timeout=120)
    assert got["dark"] == {} and got["lines"] > 60 and got["head"] == 4  # the long hair and the three steps of the fade
    assert got["past"] < 4      # pixels; the shade reaches 20 beyond the lamp's foot, enough to be seen as one
