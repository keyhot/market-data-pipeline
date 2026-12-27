"""Shared helpers for the world-page tests in this directory.

They were one module (tests/api/test_world_page.py) before the P2 split of the
restructure; the original docstring follows.

The canvas itself isn't unit-testable, so these tests pin the things that
silently break a 24/7 browser source: substitution, the same-origin rule
for the renderer (KI-045), the bounded boot retry, and the textContent-only
rule that keeps event payloads from becoming markup."""

import dataclasses
import functools
import json
import math
import re
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from world_node import (
    DRIVER_MARK,
    NODE,
    function_source,
    run_driver,
    run_world,
)

from api.main import app
from api.templating import world_modules
from world.plate import load_manifest

client = TestClient(app)


def _without_comments(js: str) -> str:
    """The same JS with its `//` comments removed.

    A string-matching assertion over page source passes on a comment that
    merely MENTIONS what it is looking for - the `d1ad270` shape this file
    keeps re-learning. It bit again in increment 11: the machine's new body
    explains in prose why it no longer pumps, and the old assertion, which
    searched for `"pump"`, read that sentence and went green on the exact
    change it existed to catch.
    """
    return re.sub(r"//[^\n]*", "", js)


def _world_source(path="/world?renderer=pixi", via=None):
    """The served page plus every module it loads (#42), in evaluation order:
    one text, as the page was one file before the split. Each module is
    fetched from /static/world/ and must be served, so a content check here
    also proves the browser can load what it checks."""
    via = via or client
    parts = [via.get(path).text]
    for name in world_modules():
        response = via.get(f"/static/world/{name}")
        assert response.status_code == 200, f"/static/world/{name} not served"
        parts.append(response.text)
    return "".join(parts)


def _served_config(body: str | None = None) -> dict:
    """The page's one JSON config block (#41), parsed - what `const NAME =
    WORLD_CONFIG.key;` resolves to. Tests that used to regex a literal out of
    the served page read the value here instead."""
    body = body if body is not None else _world_source()
    found = re.search(
        r'<script type="application/json" id="world-config">(.*?)</script>',
        body,
        re.S,
    )
    assert found, "the page carries no world-config block"
    return json.loads(found.group(1))


def _js_const(source: str, name: str) -> str:
    """One `const NAME = ...;` line, lifted from the page.

    The node drivers below must run against the page's own constants. Restating
    `GROUND = 0.66` or the cast fractions in the test would make the fallback
    assertions test the test — the page could drift to any value and stay green.
    """
    match = re.search(rf"^\s*const {name} = .*;$", source, re.M)
    assert match, f"the page no longer declares a one-line const {name}"
    line = match.group(0).strip() + "\n"
    # A const that reads the config is lifted WITH the values it resolves to:
    # the driver has no `WORLD_CONFIG`, and restating the value in the test
    # would test the test.
    if "WORLD_CONFIG." in line:
        config = _served_config(source)
        line = re.sub(
            r"WORLD_CONFIG\.(\w+)", lambda m: json.dumps(config[m.group(1)]), line
        )
    return line


def _js_block(source: str, opening: str) -> str:
    """The brace-matched source of one JS construct, from `opening` to its
    closing brace.

    The plan's own Task 4 checks were substring-presence over the whole page:
    `assert "plateReady" in body` passes on a comment, and asserting a colour
    literal passes because `visuals.css_variables()` already injects `#131722`
    into every page — it was green before a line of plate code existed. That is
    the `d1ad270` shape, the third time this sprint. Slicing the actual function
    is what makes "the failure path calls the fallback" a claim that can fail.
    """
    start = source.index(opening)
    depth = 0
    for j in range(source.index("{", start), len(source)):
        if source[j] == "{":
            depth += 1
        elif source[j] == "}":
            depth -= 1
            if depth == 0:
                return source[start : j + 1]
    raise AssertionError(f"unbalanced braces after {opening!r}")


def _shading_prelude(source: str) -> str:
    """Everything `seatedRig`/`BODIES.*` need to draw since KI-051 (Task 6):
    they now call `paint`, which calls `shade`/`mixHex`, and draw their rim
    via `rimStyle`/`rimStroke`/`BODY_RIM_SHADED` (Task 8 put `rimStyle` between
    `paint` and the stroke, so the mood can reach the rim's own albedo).
    Pulled from the real page rather than re-typed, the same reason every
    driver in this file pulls `snap` from the page instead of restating it - a
    second definition drifts from the first and stops proving anything about
    the page that actually ships.
    """
    return (
        function_source("shading.js", "mixHex") + "\n"
        + function_source("shading.js", "shade") + "\n"
        + function_source("shading.js", "rampLevel") + "\n"
        + function_source("shading.js", "keyAxis") + "\n"
        + _js_const(source, "KEY_AXIS")
        + _js_const(source, "BAND_INSET")
        + _js_const(source, "BAND_MAX")
        + function_source("shading.js", "circleBand") + "\n"
        + function_source("shading.js", "bandExtent") + "\n"
        + function_source("shading.js", "bandInside") + "\n"
        + function_source("shading.js", "slideToKey") + "\n"
        + _js_const(source, "quant")
        + _js_const(source, "MIN_BAND")
        + ("const litRect = " + function_source("shading.js", "litRect")) + "\n"
        + ("const litCircle = " + function_source("shading.js", "litCircle")) + "\n"
        + ("const litPath = " + function_source("shading.js", "litPath")) + "\n"
        + function_source("shading.js", "insideConvex") + "\n"
        + function_source("shading.js", "pathBand") + "\n"
        + function_source("shading.js", "convexHull") + "\n"
        + function_source("shading.js", "clipToConvex") + "\n"
        + _js_const(source, "BODY_RIM_SHADED")
        + function_source("shading.js", "rimStyle") + "\n"
        + function_source("shading.js", "paint") + "\n"
        + function_source("shading.js", "rimStroke") + "\n"
        + function_source("shading.js", "rimStrokeCircle") + "\n"
        # The character redesign: `seatedRig` and the human head paint their
        # volumes in authored colours (hair/skin/sweater/jeans/shoes) rather
        # than in `BODY_FILL`, so the palette is now as much a prerequisite for
        # executing them as `paint` is. Pulled from the page for the same
        # reason as every other entry here — a second copy of the palette in
        # this file would drift and stop proving anything about what ships.
        + _js_block(source, "const HUMAN = {") + "\n"
        # And increment 11 does the same for the other half of the cast:
        # `BODIES.bars` paints the cuts between its plates in `MACHINE.seam`.
        + _js_block(source, "const MACHINE = {") + ";\n"
    )


def _catch_clause(draw_plate: str) -> str:
    """`drawPlate`'s catch clause, from `catch (` to the end of the function
    text the engine reports. The catch is drawPlate's last construct, so that
    is the clause plus the function's own closing brace and nothing else; the
    brace count and the tail are asserted so a statement added AFTER the catch
    cannot slip into (or out of) what the tests below call the failure path."""
    clause = draw_plate[draw_plate.index("catch (") :]
    assert clause.count("catch (") == 1, "drawPlate has more than one catch"
    assert clause.count("{") + 1 == clause.count("}"), clause
    assert re.search(r"\}\s*\}\s*$", clause), "drawPlate no longer ends in its catch"
    return clause


_TICKER_JS = """
await boot();
const { app } = need(await W("boot.js"), "app");
const { startAmbient } = need(await W("ambient.js"), "startAmbient");
const added = [];
app.ticker = { add(fn) { added.push(fn); } };
startAmbient();
console.log(JSON.stringify(added.map((fn) => fn.toString())));
"""


@functools.lru_cache(maxsize=1)
def _ambient_ticker_source() -> str:
    """The per-frame callback `startAmbient` hands to `app.ticker.add`, as the
    engine reports its text (`Function.prototype.toString`): the real
    `startAmbient` run under node against a ticker that keeps what it is given.
    Exactly one callback, so a second per-frame callback added to
    `startAmbient` must be looked at here rather than slip past the
    allocation checks below."""
    added = run_world(_TICKER_JS)
    assert len(added) == 1, f"startAmbient registered {len(added)} tickers"
    return added[0]


def _eval_roles() -> dict:
    """`EVAL_LAYER_ROLES` as data — the one rule both eval gates apply (KI-064)."""
    literal = _js_const(_world_source(), "EVAL_LAYER_ROLES").split("=", 1)[1]
    return json.loads(re.sub(r"(\w+):", r'"\1":', literal.strip().rstrip(";")))


def _run_node(driver: str):
    if driver.startswith(DRIVER_MARK):
        return run_driver(driver)
    result = subprocess.run(
        [NODE, "-e", driver], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _painted_cast(manifest: dict) -> dict:
    """What `/world` injects for the cast: the server's own decision about
    which entries are people, not a copy of the rule (KI-076). Taken from
    `world.plate` so a change to `characters()` reaches this harness."""
    shipped = load_manifest()
    return dataclasses.replace(shipped, cast=manifest["cast"]).cast_payload()


def _manifest() -> dict:
    path = (
        Path(__file__).resolve().parents[3]
        / "api"
        / "static"
        / "world-plate-btc-eth.json"
    )
    return json.loads(path.read_text())


def _js_range(source: str, start: str, end_marker: str) -> str:
    """Source from `start` through the end of the line containing
    `end_marker` (inclusive).

    `_js_block` brace-matches one construct and stops at its closing brace —
    it cannot reach the two `SEATED_ANIMATIONS.x = SEATED_ANIMATIONS.y;`
    statements that follow the object literal, since those are separate
    top-level statements, not part of it. Reads them from the page rather
    than restating the names in the test, for the same reason `_js_const`
    does: a drifted alias should fail here, not stay silently untested.
    """
    begin = source.index(start)
    end = source.index(end_marker, begin)
    end = source.index("\n", end)
    return source[begin:end] + "\n"


# The trader's head, as `character()` paints it on the `facesAway` branch this
# chair's yaw selects: since increment 16 a PROFILE turned to the charts,
# built by `profileHead` where node can run it. The chin every neck
# measurement starts from is read off that builder's own return value rather
# than pinned as a literal here, so a redrawn head moves it with the drawing.
def _seated_rig_block(source: str) -> str:
    """`seatedRig` with the hand outline it draws from (increment 18)."""
    return (
        _js_const(source, "HAND_OUTLINE") + "\n"
        + function_source("animation.js", "seatedRig")
    )


def _profile_head_run(side: int = -1, manifest: dict | None = None) -> dict:
    """`profileHead` built for one `side`, plus the gaze helpers run on the
    real manifest's chart screens.

    `paint` and the feature Graphics are recorders: every volume comes back as
    `{kind, geom, fill, opts}` in head-local units BEFORE banding, and every
    flat feature as the rect or polygon it fills. `shade` is the page's own,
    so a feature colour compares against the palette it is shaded from.
    """
    source = _world_source()
    plate = manifest or _manifest()
    return _run_node(
        f"const PLATE = {json.dumps(plate)};\n"
        + f"const PAINTED_CAST = {json.dumps(_painted_cast(plate))};\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + _js_block(source, "const HUMAN = {") + ";\n"
        + function_source("shading.js", "mixHex") + "\n"
        + function_source("shading.js", "shade") + "\n"
        + function_source("shading.js", "rampLevel") + "\n"
        + function_source("tiers.js", "snap") + "\n"
        + _js_const(source, "CELL")
        + _js_const(source, "CAST_SCALE")
        + _js_block(source, "const PROFILE_HEAD = {") + ";\n"
        + function_source("cast.js", "mirrorRect") + "\n"
        + function_source("cast.js", "profileHead") + "\n"
        + function_source("cast.js", "chartTarget") + "\n"
        + function_source("cast.js", "gazeSide") + "\n"
        + _js_const(source, "GAZE_MAX")
        + _js_const(source, "GAZE_HEAD_SHARE")
        + function_source("cast.js", "gazePitch") + "\n"
        + function_source("scene.js", "aimAtCharts") + "\n"
        + f"const SIDE = {int(side)};\n"
        + """
        const volumes = [];
        const litRect = (x, y, w, h, r) => ({ kind: "rect", geom: [x, y, w, h, r] });
        const litCircle = (cx, cy, rad) => ({ kind: "circle", geom: [cx, cy, rad] });
        const litPath = (pts) => ({ kind: "path", geom: pts.flat() });
        function paint(g, volume, fill, rim, opts) {
          volumes.push({ kind: volume.kind, geom: volume.geom, fill, opts: opts || {} });
        }
        const features = [];
        let pending = null;
        const recorder = {
          rect(x, y, w, h) { pending = { kind: "rect", geom: [x, y, w, h] }; return this; },
          poly(pts) { pending = { kind: "poly", geom: pts }; return this; },
          ellipse(cx, cy, rx, ry) { pending = { kind: "ellipse", geom: [cx, cy, rx, ry] }; return this; },
          fill(colour) { features.push({ ...pending, fill: colour }); pending = null; return this; },
        };
        const head = profileHead({}, recorder, SIDE);
        const target = chartTarget(PLATE.screens);
        const cast = PLATE.cast.trader;
        const side = gazeSide(target, cast.x, cast.facing);
        console.log(JSON.stringify({
          head, volumes, features, target, side, HUMAN, P: PROFILE_HEAD,
          CAST_SCALE, GAZE_MAX, GAZE_HEAD_SHARE,
          noPlateSide: gazeSide(null, cast.x, cast.facing),
          noPlatePitch: gazePitch({ x: 0, y: 0 }, null, -1),
        }));
        """  # noqa: E501
    )


def _inside_convex(pts, px, py) -> bool:
    """Is (px, py) inside or on the convex polygon `pts`, either winding?
    The test-side twin of the page's `insideConvex`, written separately so
    the two can disagree."""
    sign = 0
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
        if abs(cross) < 1e-9:
            continue
        if sign and (cross > 0) != (sign > 0):
            return False
        sign = cross
    return True


def _seated_rig_run() -> dict:
    """`seatedRig` run in node against recording stubs: `{headY, drawn, HUMAN}`."""
    source = _world_source()
    return _run_node(
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + _js_block(source, "const HUMAN = {")
        + ";\n"
        # The far leg mixes its jeans toward ambient; that is the only piece of
        # the shading chain this driver needs, because the stubs below replace
        # `litRect`/`litCircle`/`paint` wholesale.
        + function_source("shading.js", "mixHex")
        + "\n"
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() { this.pivot = { x: 0, y: 0 }; this.rotation = 0; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          fill() { return this; } stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        // The authored volumes, before banding and snapping smear them. A
        // recording `litRect` reports the rect `seatedRig` asked for, which is
        // what this test is about; the real one is graded elsewhere.
        const drawn = [];
        const litRect = (x, y, w, h, r) => ({
          rect: [x, y, w, h], radius: r || 0, band: (g) => g, rim: (g) => g });
        const litCircle = (cx, cy, rad) => ({
          rect: [cx - rad, cy - rad, 2 * rad, 2 * rad], radius: rad,
          band: (g) => g, rim: (g) => g });
        const litPath = (pts, ox = 0, oy = 0) => {
          const [mnx, mny, mxx, mxy] = [Math.min(...pts.map((q) => q[0])), Math.min(...pts.map((q) => q[1])),
                                         Math.max(...pts.map((q) => q[0])), Math.max(...pts.map((q) => q[1]))];
          return { rect: [ox + mnx, oy + mny, mxx - mnx, mxy - mny], radius: 0,
                   pts: pts.map(([x, y]) => [ox + x, oy + y]),
                   band: (g) => g, rim: (g) => g };
        };
        function paint(g, volume, fill, rim, opts) {
          drawn.push({ rect: volume.rect, fill, opts: opts || {},
                       host: g, radius: volume.radius, pts: volume.pts || null });
        }
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        const BODY = new FakeGraphics();
        const headY = seatedRig(BODY, accents);
        // Each leg bone as the joint it starts at, the joint it ends at and
        // its width — `boneGfx` sets these after painting, in rig space.
        const legs = accents.filter((a) => a.limb === "leg").map((a) => ({
          start: [a.x, a.y],
          end: [a.x - Math.sin(a.restRotation) * a.boneLength,
                a.y + Math.cos(a.restRotation) * a.boneLength],
          width: a.boneWidth,
          behindSeat: !!a.behindSeat,
        }));
        // Where each volume went: the torso (`body`, which the seated
        // animations move), or an accent — by the part it plays.
        for (const d of drawn) {
          const g = d.host;
          d.host = g === BODY ? "body"
            : accents.includes(g) ? (g.limb || g.gestureMode || "accent") : "child";
        }
        // The palette rides along rather than being restated in python: a
        // recoloured sweater must not silently empty the filter below.
        console.log(JSON.stringify({ headY, drawn, HUMAN, legs, CELL }));
        """
    )


def _inside_round_rect(px, py, rect, r, slack=0.5) -> bool:
    """Is (px, py) inside `rect` [x, y, w, h] with corners rounded to `r`?"""
    x, y, w, h = rect
    hw, hh = w / 2, h / 2
    ax, ay = abs(px - (x + hw)), abs(py - (y + hh))
    if ax > hw + slack or ay > hh + slack:
        return False
    dx, dy = max(0.0, ax - (hw - r)), max(0.0, ay - (hh - r))
    return math.hypot(dx, dy) <= r + slack


def _rig_bone_driver(source: str) -> str:
    """`seatedRig`, with every painted volume tagged by the bone it went into.

    The driver above throws `g` away, which is enough to ask "what was
    drawn" and not enough to ask "what was drawn OVER what". A joint is a
    relationship between two bones, so this one keeps the Graphics: each gets
    an id and reports its final transform, because `boneGfx` sets `x`/`y`
    AFTER it paints and a transform read at paint time is all zeroes.
    """
    return (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + _js_block(source, "const HUMAN = {")
        + ";\n"
        + function_source("shading.js", "mixHex")
        + "\n"
        + """
        let nextId = 0;
        class FakeGraphics {
          constructor() {
            this.gid = nextId++;
            this.pivot = { x: 0, y: 0 };
            this.rotation = 0; this.x = 0; this.y = 0;
          }
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          fill() { return this; } stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const drawn = [];
        // `at` is what the call site authored; `snapped` is where `litRect`
        // actually puts it, because `band()` runs both coordinates through
        // `snap()` and the CELL grid is coarser than a finger is wide. A check
        // written against `at` would pass a hand whose separations authored
        // 3.9 units apart all landed in the same cell.
        const litRect = (x, y, w, h, r) => ({
          shape: "rect", at: [x, y, w, h], snapped: [snap(x), snap(y), w, h],
          // Alongside `at`/`snapped` rather than inside them: both are unpacked
          // positionally throughout this file, so a fifth element would
          // re-point every `x, y, w, h = ...` in it. Gradeable because the
          // corner is what domes a hand's finger end over.
          radius: r === undefined ? 0 : r,
          band: (g) => g, rim: (g) => g });
        const litCircle = (cx, cy, rad) => ({
          shape: "circle", at: [cx, cy, rad], band: (g) => g, rim: (g) => g });
        // A path reports its BOUNDING BOX as `at`/`snapped` (only its origin
        // snaps), and its outline, snapped, as `points`.
        const litPath = (pts, ox = 0, oy = 0) => {
          const [mnx, mny, mxx, mxy] = [Math.min(...pts.map((q) => q[0])), Math.min(...pts.map((q) => q[1])),
                                         Math.max(...pts.map((q) => q[0])), Math.max(...pts.map((q) => q[1]))];
          return {
            shape: "path", at: [ox + mnx, oy + mny, mxx - mnx, mxy - mny],
            snapped: [snap(ox) + mnx, snap(oy) + mny, mxx - mnx, mxy - mny],
            radius: null, points: pts.map(([x, y]) => [snap(ox) + x, snap(oy) + y]),
            band: (g) => g, rim: (g) => g };
        };
        function paint(g, volume, fill, rim, opts) {
          drawn.push({
            gid: g.gid, shape: volume.shape, at: volume.at,
            snapped: volume.snapped || volume.at, points: volume.points,
            radius: volume.radius === undefined ? 0 : volume.radius,
            fill, opts: opts || {},
          });
        }
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        seatedRig(new FakeGraphics(), accents);
        // Only the bones report a width, and only legs are tagged `leg`. The
        // ORDER is the accent order, which is the order they render in.
        const bones = accents
          .filter((g) => g.limb === "leg")
          .map((g, order) => ({
            gid: g.gid, order, x: g.x, y: g.y,
            width: g.boneWidth, length: g.boneLength,
            rotation: g.rotation, depth: g.depth || null,
            // The drawn outline in the bone's own frame (`limbOutline`), or
            // null for a bone still painted as a capsule.
            outline: g.outline || null,
          }));
        // An arm is the accent that carries a forearm. They are not tagged
        // `limb` — `arm.limb` was deliberately removed when the arms came back
        // inside the cushion and answered to the seat-fit tests again — so the
        // child IS the identification.
        const arms = accents
          .filter((g) => g.forearm)
          .map((g) => ({
            gid: g.gid, width: g.boneWidth,
            foreGid: g.forearm.gid, foreWidth: g.forearm.boneWidth,
            // The forearm's rotation is stored RELATIVE to its parent, so the
            // angle that says which way its local axes point on screen is the
            // sum. Carried here rather than recomputed per test: "which side of
            // the hand is downward" is a fact about the rig, not about a caller.
            foreWorldRotation: g.rotation + g.forearm.rotation,
            // Enough to place the arm in the room: the shoulder, the upper
            // arm's angle and drawn length, the forearm's drawn length, and
            // which side of the torso it composites on.
            x: g.x, y: g.y, rotation: g.rotation, length: g.boneLength,
            foreLength: g.forearm.boneLength, depth: g.depth || null,
            outline: g.outline || null, foreOutline: g.forearm.outline || null,
          }));
        // The palette rides along rather than being restated in python: the
        // hand is identified by its skin fill, and a recoloured hand must not
        // silently empty that lookup.
        console.log(JSON.stringify({ bones, arms, drawn, HUMAN }));
        """
    )


def _bone_capsule(drawn: list, gid: int, palette: dict) -> dict | None:
    """The limb volume `boneGfx` builds for a bone: the one painted into that
    Graphics that is not skin or a crease.

    It used to be simply the FIRST volume there. Increment 20 paints the
    forearm's sleeve AFTER the hand, so its cuff laps over the wrist, and
    "first" then quietly returned the hand -- a test comparing the palm with
    the sleeve compared the palm with itself and passed.
    """
    return next(
        (
            d
            for d in drawn
            if d["gid"] == gid
            and d["fill"]
            not in (palette["skin"], palette["crease"], palette.get("contact"))
        ),
        None,
    )


# `const CELL = (PLATE && PLATE.cell) || 4`, and the rig runs with no plate in
# these drivers. Restated here rather than parsed because it is the grid the
# ASSERTION is about: if the page's cell ever moves, this check should be read
# again rather than silently follow it.
CELL_U = 4


def _hand_webs(points):
    """The webs between the fingers: the hand outline's reflex vertices, each
    with its two neighbours (the fingertip corners either side of a notch)."""
    n = len(points)
    edges = zip(points, points[1:] + points[:1])
    area = sum(ax * by - bx * ay for (ax, ay), (bx, by) in edges)
    webs = []
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy) = points[i - 1], points[i], points[(i + 1) % n]
        if ((bx - ax) * (cy - by) - (by - ay) * (cx - bx)) * area < -1e-9:
            webs.append((points[i - 1], points[i], points[(i + 1) % n]))
    return webs


def _rects_intersect(a, b):
    return (
        a["x"] < b["x"] + b["w"]
        and b["x"] < a["x"] + a["w"]
        and a["y"] < b["y"] + b["h"]
        and b["y"] < a["y"] + a["h"]
    )


def _geometry_driver(source: str, body: str) -> str:
    """The page's real shading geometry, plus a shape recorder."""
    return (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _shading_prelude(source)
        + """
        const shapes = [];
        const rec = {
          roundRect(x, y, w, h, r) {
            shapes.push({ kind: "rect", x, y, w, h, r }); return this;
          },
          circle(x, y, r) { shapes.push({ kind: "circle", x, y, r }); return this; },
          poly(flat) { shapes.push({ kind: "poly", flat }); return this; },
          fill() { return this; },
          stroke() { return this; },
        };
        """
        + body
    )


def _relative_luminance(colour: int) -> float:
    def lin(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = ((colour >> s) & 255 for s in (16, 8, 0))
    return 0.2126 * lin(r / 255) + 0.7152 * lin(g / 255) + 0.0722 * lin(b / 255)
