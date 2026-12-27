"""World page checks: Task 14: the painted city's window lights blink.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import re
from pathlib import Path

from _wp_helpers import (
    _ambient_ticker_source,
    _js_const,
    _manifest,
    _run_node,
    _served_config,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)

from api.templating import world_page_source

# --- Task 14 (STRETCH): the painted city's window lights blink -------------
#
# The plate already paints a skyline of window lights outside the room's own
# window; this animates what is there rather than inventing anything new.
# Ruling 2 (controller pre-flight): the brief's own two tests were substring
# checks over the whole page source - `"phase" in body` passes on an English
# sentence, and the `plateReady` check passes on a comment describing a
# MISSING guard. These run the real `buildAmbientLights`/`tickAmbientLights`
# in node, the same way `_glow_driver`'s tests run the real
# `buildGlows`/`applyGlow` above - against the manifest's own `ambient_lights`
# rects, with only `PIXI.Graphics` and `layers.plate` stubbed.


def _ambient_lights_driver(*, plate_ready: bool, lights: list | None = None) -> str:
    """The page's own `buildAmbientLights`/`tickAmbientLights`, run against
    the real manifest's `ambient_lights` rects - only `PIXI.Graphics` and
    `layers.plate` are stubbed, and the stub records what was actually
    drawn/mutated rather than asserting on source text. Mirrors
    `_glow_driver` above: additive light laid ON TOP of the plate's own
    painted lights, not a substitute for them - an opaque fill at alpha 1
    would flatten the painted sign's own detail into a solid block the
    moment a light reached peak brightness, which is the opposite of what
    "the city already has the lights, animate them" asks for.
    """
    source = _world_source()
    ambient_lights = lights if lights is not None else _manifest()["ambient_lights"]
    return (
        f"const PLATE = {json.dumps({'ambient_lights': ambient_lights})};\n"
        f"const plateReady = {str(plate_ready).lower()};\n"
        "class FakeGraphics {\n"
        "  addChild(c) { (this.children || (this.children = [])).push(c); return c; }\n"
        "  constructor() {\n"
        "    this.rects = []; this.fills = []; this.blendMode = null; this.alpha = 1;\n"
        "  }\n"
        "  rect(x, y, w, h) { this.rects.push([x, y, w, h]); return this; }\n"
        "  fill(opts) { this.fills.push(opts); return this; }\n"
        "}\n"
        "const PIXI = { Graphics: FakeGraphics };\n"
        "const layers = { plate: { children: [],\n"
        "  addChild(c) { this.children.push(c); } } };\n"
        "let ambientLightSprites = [];\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + function_source("rules.js", "rng32")
        + "\n"
        + function_source("rules.js", "ambientLightValid")
        + function_source("rules.js", "ambientLightPeriod")
        + function_source("rules.js", "ambientLightPhase")
        + function_source("rules.js", "ambientLightAlpha")
        + "\n"
        + _js_const(source, "AMBIENT_LIGHTS")
        + "\n"
        + _js_const(source, "AMBIENT_LIGHT_MIN_ALPHA")
        + "\n"
        + function_source("ambient.js", "buildAmbientLights")
        + "\n"
        + function_source("ambient.js", "tickAmbientLights")
        + "\n"
    )


@needs_node
def test_ambient_lights_use_additive_blend_so_the_paint_survives():
    """An opaque fill at high alpha replaces the pixels underneath rather
    than lighting them - the exact failure a sighted check caught: light G
    (the 39x25 sign at 1659,402) paints a small arrow/icon inside its red
    field, and an opaque rect at alpha~1 flattens that into a featureless
    block, which is the opposite of "the city already has the lights,
    animate them". `buildGlows` (just above this ticket's own code) already
    solves the identical problem the identical way - `glow.blendMode =
    "add"` - so each light must match it.
    """
    driver = _ambient_lights_driver(plate_ready=True) + (
        "buildAmbientLights();\n"
        "console.log(JSON.stringify("
        "ambientLightSprites.map((l) => l.graphics.blendMode)));\n"
    )
    blends = _run_node(driver)
    lights = _manifest()["ambient_lights"]
    assert len(blends) == len(lights)
    assert all(b == "add" for b in blends), (
        "every ambient light must blend additively, or it paints over the "
        "plate's own detail instead of lighting it"
    )


@needs_node
def test_ambient_lights_snap_position_but_draw_the_measured_size():
    """KI-075: `snap()` on the SIZE turned the manifest's measured 6x5 into
    8x4 (+33% / -20%), bleeding additive lamp colour off a 6px sign onto the
    wall — and a measured 1 or 2 snapped to 0, an invisible light that still
    passed the builder's `w > 0` filter. The rule `drawPillars` states: snap
    the POSITION, never the size. Graded on every manifest light plus two
    small ones the manifest may one day hold."""
    lights = _manifest()["ambient_lights"] + [
        {"x": 101, "y": 203, "w": 1, "h": 2, "colour": "#ff0000", "period": 3},
        {"x": 7, "y": 9, "w": 6, "h": 5, "colour": "#00ff00", "period": 3},
    ]
    driver = _ambient_lights_driver(plate_ready=True, lights=lights) + (
        "buildAmbientLights();\n"
        "console.log(JSON.stringify("
        "ambientLightSprites.map((l) => l.graphics.rects[0])));\n"
    )
    drawn = _run_node(driver)
    assert len(drawn) == len(lights)
    for light, (x, y, w, h) in zip(lights, drawn):
        assert (w, h) == (light["w"], light["h"]), (
            f"the {light['w']}x{light['h']} light at ({light['x']}, "
            f"{light['y']}) was drawn {w}x{h}"
        )
        assert x % 4 == 0 and y % 4 == 0, (
            f"the light's position ({x}, {y}) is off the CELL grid"
        )


@needs_node
def test_the_window_lights_blink_on_independent_cycles():
    """A shared phase makes the whole skyline pulse in unison, which reads
    as a fault rather than as a city - the same "vary AND offset" rule
    `char.phaseOffset`/`char.breath` already follow for the cast, just above
    this ticket's own code. Runs the real builder/ticker and checks what got
    painted at three different instants, not a claim about the source text.
    """
    lights = _manifest()["ambient_lights"]
    assert len(lights) >= 2, "not enough lights in the manifest to prove independence"

    driver = _ambient_lights_driver(plate_ready=True) + (
        "buildAmbientLights();\n"
        "const phases = ambientLightSprites.map((l) => l.phase);\n"
        "const snapshots = [0, 1.3, 4.7].map((t) => {\n"
        "  tickAmbientLights(t);\n"
        "  return ambientLightSprites.map((l) => l.graphics.alpha);\n"
        "});\n"
        "console.log(JSON.stringify({ phases, snapshots }));\n"
    )
    emitted = _run_node(driver)

    assert len(emitted["phases"]) == len(lights)
    assert len(set(emitted["phases"])) == len(emitted["phases"]), (
        "every light must carry its own phase, not a shared clock"
    )

    # At any single instant the lights must not all read the same
    # brightness - that is what "independent phase" has to mean in practice.
    for snapshot in emitted["snapshots"]:
        assert len(set(snapshot)) > 1, (
            "every light reported the same alpha at one instant - "
            "the skyline pulsed in unison"
        )

    # And each light must actually move between two different instants - a
    # phase that never advances is a fixed dim window, not a blink.
    for i in range(len(lights)):
        trace = [snapshot[i] for snapshot in emitted["snapshots"]]
        assert len(set(trace)) > 1, f"light {i} never changes brightness over time"


@needs_node
def test_ambient_life_is_guarded_for_the_no_plate_path():
    """The KI-050 shape, exactly: an ambient ticker that writes to something
    only the plate path creates kills the renderer on every load. Two claims,
    both run rather than pattern-matched: (1) the realistic no-plate call
    pattern never builds anything to tick in the first place, and (2) even if
    something HAD been built (a future edit, a stale call), `tickAmbientLights`
    must still refuse to touch it while `plateReady` is false - so the
    guard's own behaviour is pinned, not just its presence in a comment.
    """
    # Realistic pattern: buildAmbientLights is never called without a plate
    # (see the drawPlate wiring test below), so there is nothing to tick.
    realistic = _run_node(
        _ambient_lights_driver(plate_ready=False)
        + (
            "tickAmbientLights(3.0);\n"
            "console.log(JSON.stringify(ambientLightSprites.length));\n"
        )
    )
    assert realistic == 0

    # Adversarial: build unconditionally, then prove the GUARD - not just
    # caller discipline - is what stops tickAmbientLights from touching it.
    result = _run_node(
        _ambient_lights_driver(plate_ready=False)
        + (
            "buildAmbientLights();\n"
            "const before = ambientLightSprites.map((l) => l.graphics.alpha);\n"
            "tickAmbientLights(3.0);\n"
            "const after = ambientLightSprites.map((l) => l.graphics.alpha);\n"
            "console.log(JSON.stringify({ before, after }));\n"
        )
    )
    assert result["before"], (
        "buildAmbientLights built nothing to test the guard against"
    )
    assert result["before"] == result["after"], (
        "tickAmbientLights must leave the lights exactly as buildAmbientLights "
        "left them when plateReady is false - it changed them instead"
    )


@needs_node
def test_ambient_lights_build_their_graphics_once_not_inside_the_ticker():
    """RULING 3 (controller pre-flight): this file already carries the scar -
    `buildMonitorGraphics`'s own comment records that rebuilding `Graphics`
    every tick "is exactly what B2 warned would cost the stream frames on a
    box that also encodes 1080p", and Task 12's central ruling was a
    per-poll `Graphics` leak caught before it shipped. Ambient lights tick
    far more often than either. Built once (`buildAmbientLights`, called from
    `drawPlate`'s success path alongside `buildGlows`/`buildMonitorGraphics`);
    the ticker (`tickAmbientLights`, called from `startAmbient`'s
    `app.ticker.add`) only mutates `.alpha`.
    """
    draw_plate = function_source("room.js", "drawPlate")
    assert "buildAmbientLights();" in draw_plate, (
        "buildAmbientLights must be called once, when the plate becomes ready"
    )

    ticker = _ambient_ticker_source()
    assert "tickAmbientLights(" in ticker, (
        "the per-frame ticker must actually drive the lights"
    )
    assert "new PIXI.Graphics()" not in ticker, (
        "a Graphics allocation inside the per-frame ticker rebuilds "
        "geometry ~60x/sec"
    )
    assert "buildAmbientLights(" not in ticker, (
        "buildAmbientLights must not be called from inside the ticker"
    )

    tick_fn = function_source("ambient.js", "tickAmbientLights")
    assert "new PIXI.Graphics()" not in tick_fn, (
        "tickAmbientLights must only mutate .alpha on the pre-built lights"
    )
    assert "buildAmbientLights(" not in tick_fn, (
        "tickAmbientLights must not call buildAmbientLights() itself either - "
        "that would rebuild the geometry every tick just as surely as "
        "inlining the allocation would"
    )


def test_the_manifest_carries_a_small_list_of_ambient_lights():
    """Schema-level pin: `ambient_lights` is a small list of rects measured
    over painted windows, each with its own colour and blink period - the
    shape `buildAmbientLights`/the node drivers above assume."""
    lights = _manifest()["ambient_lights"]
    assert 2 <= len(lights) <= 12, "expected a SMALL list, not a new effect"
    canvas_w, canvas_h = _manifest()["canvas"]
    for light in lights:
        for key in ("x", "y", "w", "h", "colour", "period"):
            assert key in light, f"ambient light missing {key!r}: {light}"
        assert 0 <= light["x"] <= canvas_w
        assert 0 <= light["y"] <= canvas_h
        assert light["w"] > 0 and light["h"] > 0
        assert re.match(r"^#[0-9a-fA-F]{6}$", light["colour"])
        assert light["period"] > 0


@needs_node
def test_a_malformed_ambient_light_degrades_that_one_light_not_the_room():
    """Every degrade path on this page has a test, because it is what runs
    unattended at 3am. `buildAmbientLights` runs inside `drawPlate`'s try
    block, so an uncaught throw here would degrade the ENTIRE room to
    procedural over one bad manifest entry - the same shape
    `buildMonitorGraphics`'s `if (screen.quad)` guard exists to prevent for
    a missing quad. A hand-edited manifest with no `colour` on one entry
    must lose only that light, not crash the builder.
    """
    lights = [
        {"x": 100, "y": 100, "w": 8, "h": 8, "period": 3.0},   # no colour
        {"x": 200, "y": 200, "w": 8, "h": 8, "colour": "#ff3b30", "period": 3.0},
    ]
    emitted = _run_node(
        _ambient_lights_driver(plate_ready=True, lights=lights)
        + (
            "buildAmbientLights();\n"
            "console.log(JSON.stringify(ambientLightSprites.length));\n"
        )
    )
    assert emitted == 1, (
        "the malformed entry must be skipped, and the well-formed one "
        "still built"
    )


@needs_node
def test_a_zero_or_negative_period_falls_back_to_the_default_floor():
    """`buildAmbientLights`'s `period: light.period > 0 ? light.period : 4`
    is a defensive floor against a hand-edited manifest entry with a
    `period` of `0` or negative - either would otherwise reach
    `tickAmbientLights`'s `t / light.period`, producing a division by zero
    (a light that is either always mid-fade or, for `0`, NaN-locked) or a
    sign flip that runs the sine backwards. The malformed-entry test above
    (which checks `colour`) does not exercise this guard at all.

    A fourth entry omits `period` entirely - covered rather than declared
    out of scope, because `undefined > 0` is also `false`: a missing or
    non-numeric period takes the exact same floor branch as `0` and `-2.5`,
    so proving it costs nothing beyond one more list entry.

    Runs the real builder and reads the `period` it actually stored, not
    the source text of the ternary - then ticks once so the `period: 0`
    light's `alpha` is checked for the actual 3am symptom (an un-floored
    zero divides `t` by zero, `Math.sin(Infinity)` is `NaN`, and
    `JSON.stringify` serializes `NaN` as `null`), not just the stored
    number.
    """
    lights = [
        {"x": 100, "y": 100, "w": 8, "h": 8, "colour": "#ff3b30", "period": 0},
        {"x": 200, "y": 200, "w": 8, "h": 8, "colour": "#ff3b30", "period": -2.5},
        {"x": 300, "y": 300, "w": 8, "h": 8, "colour": "#ff3b30", "period": 6},
        {"x": 400, "y": 400, "w": 8, "h": 8, "colour": "#ff3b30"},  # no period key
    ]
    result = _run_node(
        _ambient_lights_driver(plate_ready=True, lights=lights)
        + (
            "buildAmbientLights();\n"
            "const periods = ambientLightSprites.map((l) => l.period);\n"
            "tickAmbientLights(1.0);\n"
            "const alphas = ambientLightSprites.map((l) => l.graphics.alpha);\n"
            "console.log(JSON.stringify({ periods, alphas }));\n"
        )
    )
    assert result["periods"] == [4, 4, 6, 4], (
        "a period of 0, a negative number, or a missing/non-numeric period "
        "must all fall back to the default floor of 4; a positive period "
        "must pass through unchanged"
    )
    assert all(alpha is not None for alpha in result["alphas"]), (
        "an un-floored period of 0 reaches tickAmbientLights's t/period "
        "division, producing Infinity -> NaN alpha (NaN serializes as JSON "
        "null) - the exact failure the floor exists to prevent"
    )


TEMPLATE = Path(__file__).resolve().parents[3] / "api" / "templates" / "world.html"


def test_the_body_tint_fallback_clears_the_silhouette_floor():
    """KI-060: the one colour that never passed KI-028's contrast check was the
    fallback. Every *named* mood reaches the page through `visuals.body_tints()`,
    which lifts it to `SILHOUETTE_MIN_CONTRAST` — that lift IS the KI-028 fix.
    The page's own `NEUTRAL` literal never went through it, and measured 3.05:1
    against the room against a 4.5 floor (and WCAG's 3:1 for non-text graphics).

    So a figure whose mood the world emits but the cast cannot name rendered
    *below the floor the fix exists to hold* — precisely the case the fallback
    is there to protect. `character()` builds every figure at mood "neutral",
    which `MOOD_COLORS` does not claim, so this is the live path, not a
    hypothetical.
    """
    from world import visuals

    body = _world_source()
    assert "const NEUTRAL_TINT = WORLD_CONFIG.neutral_tint;" in body
    assert _served_config(body)["neutral_tint"] == int(
        visuals.neutral_body_tint()[1:], 16
    ), (
        "the page's neutral body tint is not visuals.neutral_body_tint()"
    )
    assert visuals.neutral_body_contrast() >= visuals.SILHOUETTE_MIN_CONTRAST


def test_the_template_states_no_colour_of_its_own():
    """The other half, and the half a rendered-page test cannot see: an injected
    value and a hand-typed one that happen to agree look identical in the
    output. KI-060 was exactly that — `PALETTE['neutral']` copied into the page
    as `0x787b86`, correct as an identity colour and wrong as a body tint,
    with nothing to keep the copy honest."""
    source = world_page_source()
    assert "const NEUTRAL_TINT = WORLD_CONFIG.neutral_tint;" in source
    assert "const NEUTRAL = WORLD_CONFIG.neutral_color;" in source
    assert "0x787b86" not in source, (
        "world.html hand-copies PALETTE['neutral'] again — inject it"
    )
