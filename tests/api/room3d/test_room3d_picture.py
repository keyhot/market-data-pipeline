# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""The rules the 3D room's picture is made by (S24 R1): the palette and nothing else, no
colour mixed from two, everything still drawn once, movers swapped and not rebuilt. What it
looks like is judged by eye and by `room_lab.py still`; `check frame` counts the colours
of a real picture."""

import re

import pytest

from tests.api.room3d.test_room3d_guesses import story
from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from tools import room_lab

pytestmark = needs_node

ROOM = """
await load(); await clock.advance(1000);
const page = window.__world3d, picture = page.picture(), { PAL, NAMES, RAMPS, ROWS } = await R("palette.js");
"""


def test_every_ramp_is_made_of_palette_colours_and_the_lab_reads_the_same_ones():
    got = run_room3d("""
      const { PAL, NAMES, RAMPS, ROWS, paletteTexture, rampTexture } = await R("palette.js");
      const ramp = rampTexture().image, steps = [];
      for (let y = 0; y < ramp.height; y++) for (let x = 0; x < 8; x++) steps.push(ramp.data[(y * 9 + x) * 4]);
      const row = paletteTexture().image.data, colours = NAMES.map((n, i) => [...row.slice(i * 4, i * 4 + 3)]);
      out({ names: NAMES.length, unknown: Object.values(RAMPS).flatMap((r) => r.slice(0, 3).join(" ").split(" ")).filter((n) => !(n in PAL)), high: Math.max(...steps), whole: steps.every(Number.isInteger), rows: ramp.height / 4 === ROWS.length, colours });""")
    assert got["unknown"] == [] and got["whole"] and got["rows"] and got["high"] < got["names"]
    assert {tuple(c) for c in got["colours"]} == room_lab.palette_colours()


def test_the_colours_of_the_air_stay_outside():
    """The room is drawn, and its wet floor mirrored, in the 47 colours that were approved."""
    got = run_room3d("""
      const { NAMES, RAMPS, ROOM_COLOURS, AIR } = await R("palette.js"), { PICTURE } = await R("shaders.js");
      const paler = (n, k = 0) => (AIR[n] && k < 20 ? paler(AIR[n], k + 1) : k);
      out({ air: NAMES.slice(ROOM_COLOURS), ramps: Object.values(RAMPS).flatMap((r) => r.slice(0, 3).join(" ").split(" ")), np: PICTURE.match(/const int NP=(\\d+);/)[1], steps: Object.keys(AIR).map((n) => paler(n)) });""")
    assert got["air"] == "a2 a3 a4 p2 p3 p4 p5 l4 l5 d4 d5".split() and not set(got["air"]) & set(got["ramps"]) and got["np"] == "47"
    assert max(got["steps"]) < 20                                  # mist ends at the palest tone, never in a ring


def test_nothing_the_room_draws_is_mixed_with_what_is_under_it():
    """No transparency, no smoothing between pixels, no antialiasing: each would make a colour the palette has not."""
    got = run_room3d(ROOM + """
      const materials = new Set(Object.values(picture.steps)), soft = [];
      for (const scene of [picture.scene, picture.moving, picture.castMoving, picture.castStill, picture.city.scene, picture.lifeScene, picture.fallScene, picture.steamScene]) scene.traverse((o) => { if (o.material) materials.add(o.material); });
      const textures = new Set([picture.palette, picture.sheets.wide.texture, picture.sheets.near.texture, picture.reflection.texture, picture.cityNow.texture, picture.cityKeep.texture, picture.steps.picture.uniforms.tRamp.value]);
      for (const view of [picture.main, picture.mirror]) for (const target of [view.keep, view.now, view.baked, view.lines, view.light]) target.textures.forEach((t) => textures.add(t));
      const near = (t) => t.magFilter === THREE.NearestFilter && t.minFilter === THREE.NearestFilter && !t.generateMipmaps;
      out({ n: materials.size, see: [...materials].filter((m) => m.transparent || m.blending > THREE.NormalBlending || m.alphaToCoverage).length, blurred: [...textures].filter((t) => !near(t)).length, smooth: page.stage().renderer.getContext().getContextAttributes().antialias,
        css: el("room").children[0].style.cssText });""")
    assert got["n"] > 50 and got["see"] == 0 and got["blurred"] == 0 and got["smooth"] is False
    assert "image-rendering:pixelated" in got["css"]


def test_a_screen_can_only_be_written_on_in_palette_colours():
    got = story("""
      await ask("btc"); await go(1); const { Surface } = await R("sheet.js"), { PAL } = await R("palette.js"), surface = page.picture().sheets.wide.surface;
      const known = new Set(Object.values(PAL).map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join() + ",255")), used = new Set();
      for (let i = 0; i < surface.data.length; i += 4) used.add(surface.data.slice(i, i + 4).join());
      let refused = false; try { new Surface(4, 4).fill(0, 0, 1, 1, "#123456"); } catch { refused = true; }
      out({ used: used.size, foreign: [...used].filter((c) => !known.has(c)), refused });""")
    assert got["used"] > 8 and got["foreign"] == [] and got["refused"]


def test_what_stands_still_is_drawn_once_and_again_only_after_a_lost_context():
    got = run_room3d("""
      await load(); const page = window.__world3d, picture = page.picture(); let kept = 0;
      const render = picture.gl.render.bind(picture.gl); picture.gl.render = (scene, eye) => { if (scene === picture.scene || scene === picture.city.scene || scene === picture.castStill && eye !== picture.lamps[8].shadow.camera) kept++; return render(scene, eye); };
      await clock.advance(10000); const calm = [picture.bakes, kept];
      loseContext(); await clock.advance(1000); restoreContext(); const back = [picture.bakes, kept], gone = Object.values(picture.shots).filter((one) => one.ready).length; await clock.advance(12000);
      out({ calm, back, gone, all: Object.values(picture.shots).every((one) => one.ready), later: [picture.bakes, kept], failed: window.__roomFailed ?? null, stats: page.stats().bakes });""")
    assert got["calm"] == [1, 3]                       # the three close-ups, after the first picture
    # The room and its mirror image, the city, and four still lamps (two of six sides).
    assert got["back"][0] == 2 and got["back"][1] == 3 + 3 + 2 + 12 and got["gone"] == 1
    assert got["later"] == [2, got["back"][1] + 3] and got["all"] and got["failed"] is None and got["stats"] == 2


@pytest.mark.parametrize("steps", [1, 2, 3])
def test_a_close_up_half_made_when_the_context_goes_is_made_again_from_the_start(steps):
    """Its shapes and its light are two steps. The shapes are gone with the context."""
    got = run_room3d("""
      await load(); const picture = window.__world3d.picture(), log = []; let n = 0;
      const keep = picture.keep.bind(picture), light = picture.bakeLight.bind(picture), name = (view) => Object.entries(picture.shots).find(([, s]) => s.main === view)?.[0], close = (view) => ["btc", "eth", "trader"].includes(name(view));
      picture.keep = (view, eye) => { if (close(view)) log.push("shapes " + name(view)); return keep(view, eye); }; picture.bakeLight = (view) => { if (close(view)) log.push("light " + name(view)); return light(view); };
      const prepare = picture.prepare.bind(picture); picture.prepare = () => { n++; return prepare(); };
      while (n < STEPS) await clock.advance(17);
      loseContext(); await clock.advance(1000); restoreContext(); log.length = 0; await clock.advance(12000);
      out({ log, ready: Object.values(picture.shots).every((one) => one.ready), failed: window.__roomFailed ?? null });""".replace("STEPS", str(steps)))
    assert got["log"] == [f"{step} {name}" for name in ("btc", "eth", "trader") for step in ("shapes", "light")]
    assert got["ready"] and got["failed"] is None


def test_drawing_the_room_for_the_first_time_does_not_trip_a_guard():
    """However long it takes: nothing counts time before it is there. So too after a loss."""
    got = run_room3d("""
      const { RoomRenderer } = await R("renderer.js"), bake = RoomRenderer.prototype.bake;
      RoomRenderer.prototype.bake = function (t) { clock.now += 40000; return bake.call(this, t); };
      await load(); await clock.advance(5000); const first = window.__world3d.stats().frames;
      loseContext(); await clock.advance(1000); restoreContext(); await clock.advance(30000);
      out([first > 100, window.__roomFailed ?? null, nav, window.__world3d.stats().bakeMs]);""")
    assert got == [True, None, [], 40000]


def test_a_pose_is_swapped_by_name_and_an_unknown_name_changes_nothing():
    got = run_room3d(ROOM + """
      const M = await R("mover.js"), { V, box } = await R("kit.js"), { mat } = await R("material.js");
      const up = new THREE.Group(); box(.4, .4, .4, mat("navy"), V(-1, 1, 2), up); up.updateMatrixWorld(true); picture.add("trader", "up", new M.Mover(up));
      const shapes = () => picture.flip.children.length + "/" + picture.castMoving.children.length, at = () => Object.entries(picture.movers.trader).find(([, m]) => m === picture.shown.trader)[0];
      const res = [[at(), shapes()]];
      for (const name of ["up", "up", "dancing", "constructor", "asleep"]) res.push([name, picture.show("trader", name), at(), shapes()]);
      res.push(picture.show("nobody", "up")); const before = page.stats().frames; await clock.advance(1000);
      out({ res, bakes: picture.bakes, runs: page.stats().frames - before > 25 });""")
    assert got["res"] == [
        ["asleep", "2/2"], ["up", True, "up", "2/2"], ["up", True, "up", "2/2"], ["dancing", False, "up", "2/2"],
        ["constructor", False, "up", "2/2"], ["asleep", True, "asleep", "2/2"], False]
    assert got["bakes"] == 1 and got["runs"]


def test_the_robot_blinks_looks_about_a_little_and_stays_where_it_stands():
    got = run_room3d("""
      const { makePuppet } = await R("puppet.js"), { buildRobot } = await R("robot.js"), { PLACES } = await R("places.js"), { V } = await R("kit.js");
      const { x, z, turn } = PLACES.home, robot = buildRobot(V(x, 0, z), turn), it = makePuppet(robot), { head } = robot.joints;
      it.rest(); const lids = () => { let least = 1; head.traverse((o) => { if (o.name === "lids" || o === robot.lids) least = Math.min(least, o.scale.y); }); return least; };
      const spot = () => [robot.group.position.x, robot.group.position.z], home = head.rotation.y, from = spot(); let turned = 0, step = 0, was = home, away = 0;
      for (let i = 0; i < 15 * 120; i++) { it.tick(1 / 15, true); turned = Math.max(turned, Math.abs(head.rotation.y - home)); step = Math.max(step, Math.abs(head.rotation.y - was)); was = head.rotation.y; const at = spot(); away = Math.max(away, Math.hypot(at[0] - from[0], at[1] - from[1])); }
      out({ turned, step, away });""")
    assert 0.1 < got["turned"] < 0.6 and got["step"] < 0.2 and got["away"] < 0.01


def test_the_shaders_know_their_lamps_by_the_renderers_order():
    """LIGHT is written for four lamps with a shadow, four without, and the face."""
    got = run_room3d(ROOM + """
      out(picture.lamps.map((l, i) => [Object.keys(picture.gain)[i], Boolean(l.castShadow), Boolean(l.isPointLight)]));""")
    assert [name for name, _, _ in got] == ["moon", "street", "chart1", "desk", "chart2", "record", "log", "trades", "robot"]
    assert [shadow for _, shadow, _ in got] == [True] * 4 + [False] * 4 + [True]
    assert [point for _, _, point in got] == [False] * 2 + [True] * 7


def test_the_font_ships_with_its_source_and_licence():
    text = (room_lab.REPO / "api" / "static" / "world3d" / "FONT-LICENSE.txt").read_text()
    assert re.search(r"Source\s+.*xfonts-base", text) and re.search(r"Licence\s+Public domain", text)
