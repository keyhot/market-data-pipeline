"""World page checks: Task 6: the pixel grid, one drawing rule the whole cast obeys.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import re

import pytest
from _wp_helpers import (
    _js_block,
    _js_const,
    _run_node,
    _without_comments,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
    served_config,
    world_driver,
)

# --- Task 6: the pixel grid — one drawing rule the whole cast obeys ---------


def test_the_cast_is_drawn_on_a_pixel_grid():
    """The pixel look comes from drawing rules, not from sprite sheets - the
    tested animation layer (reactions, breathing, the B7 glance, bubbles)
    survives precisely because we did not replace it with PNGs."""
    body = _world_source()
    assert "function snap(" in body
    assert "roundPixels" in body
    assert "scaleMode" in body


def test_animation_displacement_is_snapped_too():
    """Unsnapped motion over snapped art reads as sub-pixel crawl - the exact
    tell that gives away 'pixel art' that is really a smooth render.

    Review round 1, Finding 3: `const ANIM = {` (where every displacement
    write actually lives) precedes `function playAnimation(` in the file, so
    a forward-only window from `playAnimation` never reaches it - reverting
    a single ANIM entry left the old version of this test green, and only
    reverting all three of restCharacter's snaps (textually the one thing
    inside the old window) turned it red. Sliced on the ANIM table itself
    instead, which is what the name promises.

    A bare `"snap(" in anim` is not enough, though, and mutation-checking it
    caught why: `jolt` calls `EASE.snap(p)` - a pre-existing easing curve
    named `snap`, unrelated to this ticket's grid quantiser - and that alone
    makes the substring true with every quantiser snap() stripped out. The
    negative lookbehind is what keeps this test from being exactly the kind
    of test-that-cannot-fail this ticket exists to replace.
    """
    anim = _js_block(_world_source(), "const ANIM = {")
    assert re.search(r"(?<!EASE\.)snap\(", anim), (
        "no quantiser snap() in the ANIM table - EASE.snap(p) (an easing "
        "curve, not this ticket's grid quantiser) does not count"
    )


@needs_node
def test_cell_derives_from_the_plate_and_falls_back_to_a_literal():
    """`snap`/`CELL` are the interface Tasks 7, 8 and 12 build on top of
    (`drawCandles`, `applyGlow`, the seated trader). `world/monitors.py`
    already owns its own `CELL` for a different surface, so this one must
    read the plate's measurement rather than mint a third number, and must
    not throw when there is no manifest (`PLATE` is `null`). Declared at
    top-level script scope, not inside `boot()`, so every cast helper can
    reach it.
    """
    body = _world_source()
    cell_line = _js_const(body, "CELL")
    assert "PLATE.cell" in cell_line
    assert "|| 4" in cell_line
    boot = function_source("boot.js", "boot")
    assert "const CELL" not in boot
    assert "function snap(" not in boot


@needs_node
def test_the_renderer_disables_antialiasing_globally():
    """Step 3: `antialias` is a single global PixiJS renderer setting, so
    turning it off also changes the procedural fallback room - the on-air
    surface whenever the plate fails to load (KI-045/KI-047). Deliberate,
    not a side effect: pinned here so a revert reads as a revert.
    """
    boot = function_source("boot.js", "boot")
    assert "antialias: false" in boot
    assert "antialias: true" not in boot


@needs_node
def test_chars_and_props_layers_get_round_pixels():
    """`roundPixels` is what stops PixiJS compositing the cast and the props
    layer at sub-pixel offsets - the plate and the vignette stay off this
    list on purpose, they are painted art and a soft falloff, not the grid.
    """
    boot = function_source("boot.js", "boot")
    assert "layers.chars.roundPixels = true;" in boot
    assert "layers.props.roundPixels = true;" in boot


@needs_node
def test_the_pillar_fill_is_a_stack_of_blocks_not_a_smooth_rect():
    """Step 3b, decided 2026-08-25 from the reference image: the tube fill is
    a column of discrete cells, not a single smooth `roundRect`. Sprint 15
    (C1 Step 3b) kept the stacked cells on purpose: they are the texture that
    makes the fill read as volume."""
    draw_pillars = function_source("room.js", "drawPillars")
    assert (
        "roundRect(geo.x, geo.baseY - geo.height, geo.width, geo.height"
        not in draw_pillars
    ), "the tube fill is still one smooth rounded rect"
    assert re.search(r"for\s*\(let b = 0", draw_pillars), "the fill is not a block loop"
    # Code only: a `// ... whole CELLs` comment must not satisfy the pin, or a
    # change of the `CELL` token to a bare number would stay green.
    code = _without_comments(draw_pillars)
    assert re.search(r"\bCELL\b", code) and "snap(" in code


@needs_node
def test_the_tube_fill_is_capped_with_an_ellipse():
    """KI-055: the tubes are painted cylinders seen slightly from above, so
    the surface of whatever fills them is an ellipse - a `roundRect` cap is
    why they read as progress bars. `boreRy` (pillarGeometry's own measured
    field, see test_a_pillar_is_drawn_inside_the_tube_the_plate_painted) is
    what stands in for the guessed constant a comment-only check could not
    tell apart from the real fix."""
    draw_pillars = function_source("room.js", "drawPillars")
    assert "roundRect(geo.x - 4" not in draw_pillars, (
        "the cap is still a flat roundRect"
    )
    assert "ellipse(" in draw_pillars
    assert "geo.boreRy" in draw_pillars, "the cap's squash must be the measured one"


@needs_node
def test_the_tube_fill_has_a_base_ellipse_too():
    """Review round 2, mutation M-B: the brief's Step 4 required the tube's
    BASE - its own floor, always visible under the fill - to get the same
    elliptical treatment as the cap, but nothing pinned it: deleting the
    base ellipse and keeping only the cap left 15 tests green.
    `test_the_tube_fill_is_capped_with_an_ellipse` above is satisfied by
    either ellipse alone, so it cannot tell one from two. `drawPillars` must
    draw exactly two ellipses per tube."""
    draw_pillars = function_source("room.js", "drawPillars")
    assert draw_pillars.count("ellipse(") == 2, (
        "drawPillars must draw exactly two ellipses per tube - the cap AND "
        "the base"
    )


@needs_node
def test_drawPillars_reads_the_ramp_through_rampLevel_not_raw():
    """Review round 2, mutation M-C: swapping `rampLevel("lit")` for the
    banned raw `LIGHT.ramp.lit` inside `drawPillars` left 20 tests green.
    `rampLevel()` exists so a missing/malformed ramp degrades to 0 (the
    volume's own flat colour, via `shade()`) instead of throwing
    (world.html:249's rule) - a raw `LIGHT.ramp.*` read here is exactly the
    class of inline read that rule exists to prevent, just inside a
    per-poll draw cycle instead of at top level. Scoped to `drawPillars`'s
    own source slice, not the whole file, because the rule's comment block
    legitimately mentions `LIGHT.ramp.lit` in prose."""
    draw_pillars = function_source("room.js", "drawPillars")
    assert "LIGHT.ramp" not in draw_pillars, (
        "drawPillars reads LIGHT.ramp directly instead of through rampLevel()"
    )
    assert draw_pillars.count("rampLevel(") == 2, (
        "drawPillars must read both the lit and shaded rungs through "
        "rampLevel()"
    )


_PILLAR_LIGHT_JS = '''
class FakeGraphics {
  constructor() {
    this.fills = []; this.strokes = []; this.alpha = 1;
    this.shapes = []; this.pending = [];
  }
  rect(x, y, w, h) { this.pending.push([x, y, w, h]); return this; }
  roundRect(x, y, w, h) { this.pending.push([x, y, w, h]); return this; }
  circle() { return this; }
  poly() { return this; }
  ellipse() { return this; }
  fill(f) {
    this.fills.push(f);
    this.shapes.push(this.pending); this.pending = [];
    return this;
  }
  stroke(s) { this.strokes.push(s); return this; }
}
class FakeContainer {
  constructor() { this.children = []; this.alpha = 1; this.filters = null; }
  addChild(...c) { this.children.push(...c); return c[0]; }
}
class FakeAlphaFilter { constructor(o) { this.alpha = o.alpha; } }
setPixi({ Graphics: FakeGraphics, Container: FakeContainer, AlphaFilter: FakeAlphaFilter });
const { layers } = need(await W("boot.js"), "layers");
layers.props = new FakeContainer();
layers.props.removeChildren = function () { this.children = []; };
const { drawPillars } = need(await W("room.js"), "drawPillars");
const { MOOD_COLOR } = need(await W("palette.js"), "MOOD_COLOR");
const { shade, rampLevel, KEY_AXIS, BAND_INSET, moodFill } = need(
  await W("shading.js"), "shade", "rampLevel", "KEY_AXIS", "BAND_INSET", "moodFill");
const state = { symbols: {
  BTCUSDT: { pressure: 0.6, mood: "__MOOD__" },
  ETHUSDT: { pressure: -0.4, mood: "__MOOD__" },
} };
drawPillars(state);
const firstFilter = layers.props.children[0].filters;
drawPillars(state);
const glass = layers.props.children[0];
const graphics = glass.children.filter((c) => c instanceof FakeGraphics);
const colourOf = (f) => (typeof f === "number" ? f : f && f.color);
const masks = new Set(graphics.map((g) => g.mask).filter(Boolean));
const drawn = graphics.filter((g) => !masks.has(g));
const base = moodFill("__MOOD__");
const rungs = ["shade", "base", "lit"].map((r) => shade(base, rampLevel(r)));
console.log(JSON.stringify({
  propsChildren: layers.props.children.length,
  glassAlpha: glass.alpha,
  filters: (glass.filters || []).map((f) => f.alpha),
  sameFilter: firstFilter && glass.filters
    && firstFilter[0] === glass.filters[0],
  masked: graphics.filter((g) => g.mask).length,
  masksInTree: [...masks].every((m) => glass.children.includes(m)),
  colours: drawn.map((g) => g.fills.map(colourOf)),
  fillAlphas: drawn.flatMap((g) => g.fills)
    .map((f) => (f && typeof f === "object" && "alpha" in f ? f.alpha : 1)),
  strokes: drawn.reduce((n, g) => n + g.strokes.length, 0),
  rungs,
  raw: parseInt(MOOD_COLOR["__MOOD__"].slice(1), 16),
  neutral: moodFill("__no_such_mood__"),
  litSide: Math.sign(-KEY_AXIS[0]),
  litShare: 1 - BAND_INSET.lit,
  columns: graphics.filter((g) => g.mask).map((g) => ({
    bands: g.shapes.map((s) => s[0]),
    cells: g.mask.shapes.flat(),
  })),
}));
'''  # noqa: E501


def _pillar_light_driver(mood: str, direction: list | None = None) -> str:
    """The page's real `drawPillars` over its real `paint`/`litColumn` and
    `moodFill`, on the shipped plate, with only PIXI faked. The fakes record
    every fill and stroke, so what is graded is what the draw handed the GPU -
    not a reading of its source. #42: the modules are imported under node;
    a lamp `direction` goes in through the served config, because KEY_AXIS is
    derived from it when shading.js loads."""
    config = {}
    if direction:
        config["light"] = {**served_config()["light"], "direction": direction}
    return world_driver(
        "await boot();\n" + _PILLAR_LIGHT_JS.replace("__MOOD__", mood),
        config=config,
    )


@needs_node
@pytest.mark.parametrize("mood", ["bullish", "bearish", "calm", "panicked"])
def test_the_pillars_are_lit_like_the_cast(mood):
    """KI-062: the pillars filled with `color(mood)` — the raw identity colour,
    one flat tone at alpha 0.85 — beside a cast lit in three bands and painted
    in the contrast-lifted body colour. Decided 2026-09-26: the furniture joins
    the light model.

    The rule, independent of where a tube stands or how full it is: every
    colour a pillar draws is one of the three rungs `paint()` gives the cast's
    own body colour (`moodFill`) for that mood, the column uses all three, and
    nothing is outlined. The moods are the four `world.state._mood()` hands a
    symbol, so a mood missing from `BODY_TINT` (which would quietly paint the
    pillar the neutral grey) fails here by name.
    """
    emitted = _run_node(_pillar_light_driver(mood))
    rungs = emitted["rungs"]
    assert emitted["neutral"] not in rungs, (
        f"{mood!r} has no BODY_TINT; the pillar would paint neutral grey"
    )
    assert emitted["colours"], "drawPillars drew nothing"
    for colours in emitted["colours"]:
        assert colours and set(colours) <= set(rungs), (
            f"pillar colours {colours} are not the lit rungs {rungs} of "
            f"moodFill({mood!r}) — raw identity colour is "
            f"{emitted['raw']}"
        )
    columns = [c for c in emitted["colours"] if len(c) == 3]
    assert len(columns) == 2, "each tube's column is one three-band volume"
    for colours in columns:
        assert len(set(colours)) == 3, "the column is flat, not lit"
    assert emitted["strokes"] == 0, "the liquid is outlined inside its glass"


@needs_node
@pytest.mark.parametrize("direction", [None, [0.55, 0.84]])
def test_a_pillar_is_lit_as_an_upright_cylinder(direction):
    """A cylinder's surface turns only across its width, so its light does
    too: every band spans the whole column top to bottom, stays inside it,
    and the lit band hugs the lamp's side. `litRect` put a 30%-by-30% lit
    block in the column's upper corner instead — a flat grey slab on the
    first frame (KI-062), which every colour-only assertion passed.

    Run twice, the second time with the lamp mirrored to the other side: the
    lit band must follow it, so a side baked into the drawing fails here.
    """
    emitted = _run_node(
        _pillar_light_driver("bullish", direction)
    )
    side = emitted["litSide"]
    assert side == (1 if direction is None else -1), "control did not flip"
    assert len(emitted["columns"]) == 2
    for column in emitted["columns"]:
        cells = column["cells"]
        left = min(c[0] for c in cells)
        right = max(c[0] + c[2] for c in cells)
        top = min(c[1] for c in cells)
        bottom = max(c[1] + c[3] for c in cells)
        shade_band, base_band, lit_band = column["bands"]
        for x, y, w, h in column["bands"]:
            assert (y, y + h) == (top, bottom), (
                f"band y {y}..{y + h} does not span the column {top}..{bottom}"
            )
            assert left <= x and x + w <= right, "a band leaves its column"
        assert shade_band[2] > base_band[2] > lit_band[2], "bands do not narrow"
        # A cylinder's normal sweeps every horizontal direction, so the lit
        # share is BAND_INSET's alone — the lamp's lean must not narrow it.
        assert lit_band[2] == pytest.approx(
            (right - left) * emitted["litShare"], abs=1 / 64
        ), "the lit strip's width depends on how far the lamp leans"
        lit_edge = lit_band[0] + lit_band[2] if side > 0 else lit_band[0]
        column_edge = right if side > 0 else left
        assert lit_edge == pytest.approx(column_edge), (
            "the lit band is not on the lamp's side of the column"
        )


@needs_node
def test_the_pillar_translucency_is_one_fade_over_the_whole_group():
    """Three opaque bands at a per-fill 0.85 composite to ~0.997 where they
    overlap: the lit column would go opaque with a seam at each band edge. The
    0.85 is one AlphaFilter over a pillars-only container — the SAME filter
    across draws, since `drawPillars` runs every state update — and the cells
    that cut the column are masks inside that container, so they sway with
    it."""
    emitted = _run_node(_pillar_light_driver("bullish"))
    assert emitted["propsChildren"] == 1, "pillars go into one container"
    assert emitted["filters"] == [0.85]
    assert emitted["glassAlpha"] == 1, "alpha on the container is per-primitive"
    assert emitted["sameFilter"] is True, "a new AlphaFilter per draw leaks"
    assert set(emitted["fillAlphas"]) == {1}, "a fill carries its own alpha"
    assert emitted["masked"] == 2, "each column is cut into cells by a mask"
    assert emitted["masksInTree"] is True, "a mask outside the tree won't sway"


@needs_node
def test_animation_displacement_actually_quantises_to_the_grid():
    """`test_animation_displacement_is_snapped_too` only proves the text
    `snap(` sits inside the ANIM table - not that the pixel a viewer's screen
    receives is on any grid at all. This runs the real `ANIM` table (the code
    `playAnimation` hands off to, via `advanceCharacters`) against a character
    whose rest position is deliberately fractional (583.37, not a 4px
    multiple), and checks the WRITTEN container/head offset in SCREEN space.

    Review round 1, Finding 1: `layers.chars.scale.set(CAST_SCALE)` sits
    between every `snap()` call in this table and the screen, so a local value
    landing on a 4px multiple proves nothing about what a viewer sees -
    that was this test's bug before the fix, and it stayed green through it.
    The rendered cell is `CELL * CAST_SCALE`; it must itself be a whole number
    of screen pixels (the ruling: CAST_SCALE = 1.5 makes it exactly 6) or
    `roundPixels` rounds each frame to a DIFFERENT nearby integer depending on
    phase - a jittering step, worse than a fixed off-grid one. Every snapped
    local coordinate, multiplied by CAST_SCALE, must land on an exact
    multiple of that rendered cell.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + _js_block(source, "const EASE = {")
        + ";\n"
        + _js_const(source, "HEAD_TRAVEL")
        + function_source("character.js", "gesture")
        + "\n"
        + _js_block(source, "const ANIM = {")
        + ";\n"
        + """
        function run(name, p, a) {
          const c = {
            baseY: 583.37, baseX: 917.53, headBaseY: -138.25, style: "bars",
            accents: [],
            container: { y: 0, x: 0, rotation: 0, alpha: 1, scale: { set() {} } },
            head: { y: 0, rotation: 0 },
            mouth: { scale: { y: 1 } },
          };
          ANIM[name](c, p, a);
          return { y: c.container.y, x: c.container.x, headY: c.head.y };
        }
        console.log(JSON.stringify({
          cell: CELL,
          castScale: CAST_SCALE,
          idle: run("idle", 0.37, 1),
          jolt: run("jolt", 0.05, 2.3),
          shake: run("shake", 0.6, 1.7),
          hop: run("hop", 0.1, 1.4),
          slump: run("slump", 0.8, 2.1),
          cheer: run("cheer", 0.25, 1.9),
          step: run("step", 0.5, 1.3),
          pan: run("pan", 0.33, 1.1),
        }));
        """
    )
    emitted = _run_node(driver)
    cell = emitted["cell"]
    cast_scale = emitted["castScale"]
    assert cell == 4, "no plate in this driver, so CELL must fall back to the literal"

    # The rendered cell has to be a whole number of screen pixels, or the
    # step PixiJS actually draws jitters between two integers by phase - the
    # exact failure a CAST_SCALE of 1.35 (5.4px) produces.
    rendered_cell = cell * cast_scale
    assert rendered_cell == int(rendered_cell), (
        f"CELL * CAST_SCALE = {rendered_cell} is not a whole number of screen "
        "pixels - the rendered step size will jitter under roundPixels"
    )

    def on_grid(screen_value: float) -> bool:
        remainder = screen_value % rendered_cell
        return remainder < 1e-6 or rendered_cell - remainder < 1e-6

    # baseY/baseX are deliberately not multiples of 4, so a LOCAL value that
    # lands on the grid anyway proves snap() ran on the final assignment. But
    # the claim this ticket makes is about the screen, not the layer: multiply
    # by CAST_SCALE (what layers.chars.scale actually does before anything is
    # composited) before checking it lands on the rendered cell.
    checked = {
        "idle": "y", "jolt": "y", "shake": "x", "hop": "y",
        "slump": "y", "cheer": "y", "step": "x", "pan": "x",
    }
    for name, axis in checked.items():
        local_value = emitted[name][axis]
        screen_value = local_value * cast_scale
        assert on_grid(screen_value), (
            f"{name}.{axis}: local {local_value} * CAST_SCALE {cast_scale} = "
            f"{screen_value}, not a multiple of the {rendered_cell}px rendered "
            "cell - snapped in the wrong coordinate space"
        )
    head_screen = emitted["slump"]["headY"] * cast_scale
    assert on_grid(head_screen), "slump's head offset is unsnapped in screen space"


@needs_node
def test_the_idle_glance_is_snapped_too():
    """Review round 1, Finding 2: `setGaze` (fed by IDLE_ACTIONS.glance and by
    `watchTick`'s deliberate look) writes a continuous per-frame `dx`/
    `headShift` through a sin() ease - unsnapped, that is the exact sub-pixel
    crawl this ticket exists to remove, and `watchTick`'s amplitude (4) is
    exactly one CELL. Runs the real `setGaze` against fractional inputs and
    checks the WRITTEN eye/head offset in SCREEN space (local value *
    CAST_SCALE), for the same reason test 7 had to stop checking local space
    only: `layers.chars.scale` sits between this function and the screen.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + function_source("animation.js", "setGaze")
        + "\n"
        + """
        function run(dx, rot, headShift) {
          const c = {
            eyeL: { x: 0 }, eyeR: { x: 0 }, head: { rotation: 0, x: 0 },
          };
          setGaze(c, dx, rot, headShift);
          return { eyeX: c.eyeL.x, headX: c.head.x };
        }
        console.log(JSON.stringify({
          cell: CELL,
          castScale: CAST_SCALE,
          // Fractional and not a multiple of 4, the way a live sin() ease
          // actually lands - the same reason 583.37 was picked in test 7.
          glance: run(2.5 * 0.6173, 0.05 * 0.6173, 0),
          watch: run(4 * 0.8412, 0.12 * 0.8412, 3 * 0.8412),
        }));
        """
    )
    emitted = _run_node(driver)
    cell = emitted["cell"]
    cast_scale = emitted["castScale"]
    rendered_cell = cell * cast_scale
    assert rendered_cell == int(rendered_cell), (
        f"CELL * CAST_SCALE = {rendered_cell} is not a whole number of screen "
        "pixels - the rendered step size will jitter under roundPixels"
    )

    def on_grid(screen_value: float) -> bool:
        remainder = screen_value % rendered_cell
        return remainder < 1e-6 or rendered_cell - remainder < 1e-6

    for name in ("glance", "watch"):
        for axis in ("eyeX", "headX"):
            local_value = emitted[name][axis]
            screen_value = local_value * cast_scale
            assert on_grid(screen_value), (
                f"{name}.{axis}: local {local_value} * CAST_SCALE {cast_scale} "
                f"= {screen_value}, not a multiple of the {rendered_cell}px "
                "rendered cell - the idle glance is still sub-pixel"
            )
