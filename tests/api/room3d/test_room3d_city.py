# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""The rules of the city outside the 3D room's window (S24 R4a). What it looks like is
judged by eye; here is what must stay true when a building or a car is added."""

import re

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from tools import room_lab

pytestmark = needs_node

CITY = """
const { buildCity } = await R("city.js"), { drive } = await R("traffic.js"), { NAMES, PAL, IDX } = await R("palette.js"), city = buildCity();
const how = [...city.life.geometry.attributes.aHow.array], place = [...city.life.geometry.attributes.position.array], live = place.length / 3;
"""


def test_the_city_is_the_same_every_time_and_stands_in_palette_colours():
    got = run_room3d(CITY + """
      const all = (c) => JSON.stringify([c.scene.children.map((o) => [o.material.uniforms.uCode.value, [...o.geometry.attributes.position.array]]), Object.values(c.life.geometry.attributes).map((a) => [...a.array])]);
      const { City } = await R("city_kit.js"), refused = ["dot", "face", "alive"].map((what) => { const c = new City(1), bad = { dot: [700, 100, 50, "pink"], face: [[], "pink"], alive: [700, 100, 50, 0, 1, 0, 1, "pink"] }[what]; try { c[what](...bad); return false; } catch { return true; } });
      const codes = city.scene.children.map((o) => (o.material.uniforms.uCode.value - 64) % 128), col = [...city.life.geometry.attributes.aCol.array];
      const numbers = city.scene.children.flatMap((o) => [...o.geometry.attributes.position.array]).concat(...Object.values(city.life.geometry.attributes).map((a) => [...a.array]));
      out({ same: all(city) === all(buildCity()), refused, n: NAMES.length, low: Math.min(...codes), high: Math.max(...codes, ...col), least: Math.min(...col), sound: numbers.every(Number.isFinite), draws: city.scene.children.length });""")
    assert got["same"] and got["sound"] and got["refused"] == [True] * 3
    assert got["low"] >= 0 and got["high"] < got["n"] and got["least"] >= -1
    assert got["draws"] < 2 * got["n"]                             # one draw a colour for faces, one for dots; +128 marks a sign's halo


def test_what_is_close_is_darkest_and_what_is_far_is_palest():
    """As built; the mist that parts the two rows between them is laid on by the shader."""
    got = run_room3d(CITY + """
      const light = (n) => [1, 3, 5].map((i) => parseInt(PAL[n].slice(i, i + 2), 16)).reduce((a, b) => a + b) / 3;
      const bands = { near: [40, 75], middle: [85, 128], main: [130, 300], far: [400, 700] }, sum = {};
      for (const o of city.scene.children) if (o.isMesh) { const p = o.geometry.attributes.position.array, tone = light(NAMES[o.material.uniforms.uCode.value - 64]);
        for (let i = 0; i < p.length; i += 9) for (const [band, [a, b]] of Object.entries(bands)) if (-p[i + 2] >= a && -p[i + 2] <= b) { (sum[band] ||= [0, 0])[0] += tone; sum[band][1]++; } }
      out(Object.keys(bands).map((band) => sum[band][0] / sum[band][1]));""")
    near, middle, main, far = got
    assert near < min(middle, main) and far > max(middle, main) * 1.3 and far > near * 1.6


def test_vehicles_move_by_whole_pixels_turn_back_out_of_sight_and_are_not_a_swarm():
    got = run_room3d(CITY + """
      const { fleet, at } = city.cars, off = new Set(), seen = [], many = []; let was = null;
      for (let i = 0; i < 30 * 600; i++) { drive(city.cars, i / 30); const now = [...at]; now.forEach((x) => { if (x !== Math.round(x)) off.add(x); });
        if (was) now.forEach((x, k) => { if (Math.abs(x - was[k]) > 3) seen.push([Math.min(x, was[k]) + fleet[k].width, Math.max(x, was[k])]); }); was = now;
        many.push(now.filter((x, k) => x + fleet[k].width > 662 && x < 922).length); }
      out({ kinds: new Set(fleet.map((v) => v.kind)).size, lanes: new Set(fleet.map((v) => (v.d < 85 ? "near" : v.d < 130 ? "middle" : "far"))).size, off: off.size, jumps: seen, most: Math.max(...many), usual: many.reduce((a, b) => a + b) / many.length, shared: at === city.life.material.uniforms.uRide.value });""")
    assert got["kinds"] >= 4 and got["lanes"] == 3 and got["off"] == 0 and got["shared"]
    assert got["jumps"] and all(left <= 590 and right >= 925 for left, right in got["jumps"])
    assert 2 < got["usual"] < 6 and got["most"] <= 10


def test_what_blinks_or_switches_does_it_slowly():
    """A light that changes more often than every four seconds would pull the eye off the room; a television may."""
    got = run_room3d(CITY + """
      const K = await R("city_kit.js"), of = (kind) => Array.from({ length: live }, (_, i) => i).filter((i) => how[i * 4] === kind).map((i) => how[i * 4 + 1]);
      out({ blink: Math.min(...of(K.BLINK)), minutes: of(K.BLINK).filter((p) => p >= 60).length, frame: Math.min(...of(K.FRAME)), tv: of(K.FLICKER), live });""")
    assert got["blink"] >= 4 and got["frame"] >= 2 and got["minutes"] >= 20
    assert got["tv"] and max(got["tv"]) <= 2 and len(got["tv"]) < 60 and got["live"] < 2500


@pytest.mark.parametrize("name", ["city.js", "city_kit.js", "city_roofs.js", "city_towers.js", "traffic.js", "fall.js", "hours.js"])
def test_no_street_lamp_and_no_traffic_light(name):
    """The owner asked for them to go, twice."""
    text = (room_lab.REPO / "api" / "static" / "world3d" / name).read_text()
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    assert "export" in code and not re.search(r"lamp.?post|street.?(lamp|light)|traffic.?light|stop.?light", code, re.I)


def test_every_camera_sees_only_city_that_is_drawn_through_its_window():
    """A close-up looks at the glass from another corner (cameras.js `window` moves the city
    behind it): every pixel of the glass must land on a pixel the city is drawn in, or a stripe
    of bare sky with a hard edge shows (the trader's close-up, S24 R5). Left, right and top are
    exact. Below, the sill hides some of the glass in every view; the whole view, which is
    approved, says how much, and no close-up may show more of it than that."""
    got = run_room3d("""
      const { buildShell } = await R("shell.js"), { room, WIDE } = await R("kit.js"), { SHOTS, viewOf } = await R("cameras.js"), { WINDOW } = await R("renderer.js");
      buildShell();
      const box = new THREE.Box3().setFromObject(room.children.at(-1)), mid = (box.min.x + box.max.x) / 2;
      const ring = (top, bottom) => [[box.min.z, box.max.y, top], [box.max.z, box.max.y, top], [box.max.z, box.min.y, bottom], [box.min.z, box.min.y, bottom]].map(([z, y, x]) => new THREE.Vector3(x, y, z));
      // The glass is seen through the frame's opening: its top and sides stand out to x -.09.
      const glass = ring(mid, mid), opening = ring(-.09, -.09), [left, bottom, width, height] = WINDOW;
      const views = { wide: { ...WIDE, window: [0, 0] } };
      for (const [name, told] of Object.entries(SHOTS)) views[name] = viewOf(name, told);
      const within = (q, x, y) => { let s = 0; for (let i = 0; i < 4; i++) { const [ax, ay] = q[i], [bx, by] = q[(i + 1) % 4], c = (bx - ax) * (y - ay) - (by - ay) * (x - ax); if (c) { if (s && Math.sign(c) !== s) return false; s = Math.sign(c); } } return true; };
      const found = {};
      for (const [name, view] of Object.entries(views)) {
        const q = glass.map((p) => view.project(p)), o = opening.map((p) => view.project(p)), behind = glass.some((p) => view.depth(p) < .5), [ox, oy] = view.window ?? [0, 0];
        const r = { seen: 0, behind, west: 0, east: 0, top: 0, below: 0, from: Infinity, to: -Infinity };
        for (let y = 0; y < 480; y++) for (let x = 0; x < 960; x++) if (within(q, x + .5, y + .5) && within(o, x + .5, y + .5)) {
          const tx = x + ox, ty = 479 - y + oy;       // the city's pixel, counted from the bottom
          r.seen++; r.from = Math.min(r.from, tx); r.to = Math.max(r.to, tx);
          r.west = Math.max(r.west, left - tx); r.east = Math.max(r.east, tx - (left + width - 1));
          r.top = Math.max(r.top, ty - (bottom + height - 1)); r.below = Math.max(r.below, bottom - ty);
        }
        found[name] = r;
      }
      out({ found, window: WINDOW });""")
    wide = got["found"]["wide"]
    assert wide["seen"] and got["found"]["trader"]["seen"]       # the two that look at it
    for name, r in got["found"].items():
        if not r["seen"]:                                  # looks away from the window
            continue
        assert not r["behind"], name
        where = f"{name}: shows city from x {r['from']} to {r['to']}, drawn {got['window']}"
        assert r["west"] <= 0 and r["east"] <= 0 and r["top"] <= 0, where
        assert r["below"] <= wide["below"], where
