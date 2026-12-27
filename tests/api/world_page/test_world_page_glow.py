"""World page checks: Task 9: the glow goes additive.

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
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
    world_driver,
)

# --- Task 9: the glow goes additive -----------------------------------------
#
# Tinting a painted plate multiplies every pixel by the tint colour, so the
# hand-painted amber desk lamp comes out teal (the ticket's own framing). The
# fix has to live in the room's own additive layer, not in world/visuals.py's
# shared ramp — retuning that would silently retune both OBS overlays too
# (KI-019's family; see tests/unit/test_visuals_ramp_is_shared.py).
#
# Fix round 1 (coordinator review): `applyGlow` now takes the EASED
# `ambient.light.lift`, not a raw tier (Finding 1), and the glow `Graphics`
# are built once, when the plate becomes ready, rather than every tick
# (Finding 2) — see `buildGlows`/`applyGlow` in api/templates/world.html.


@needs_node
def test_the_glow_is_additive_and_never_tints_the_plate():
    """Tinting a pixel-art texture turns the amber desk lamp teal, and the
    lamp is exactly the detail that makes the room feel inhabited.

    The plan's own draft of this test asserted `"ADD" in swell or "add" in
    swell` — the word "additive" alone (in a comment, with no blend mode ever
    set) satisfies that. Strengthened to the actual PIXI blend-mode
    assignment. Fix round 1 moved the allocation (and so the `blendMode`
    assignment) out of `applyGlow` into `buildGlows` (Finding 2), so
    this checks the function that actually sets it now, not the one that
    merely mentions "additive" in a comment.
    """
    body = _world_source()
    assert "function buildGlows(" in body
    build = function_source("ambient.js", "buildGlows")
    assert re.search(r'\.blendMode\s*=\s*["\']add["\']', build), (
        "buildGlows must set PIXI's additive blend mode, not just "
        "mention the word 'additive' — a bare substring check can't fail here"
    )
    assert ".tint" not in build, "the glow must brighten with alpha, not tint"
    apply_glow = function_source("ambient.js", "applyGlow")
    assert ".tint" not in apply_glow
    assert "layers.plate.tint" not in body


@needs_node
def test_the_glow_layer_sits_above_the_room_and_below_monitors_props_and_chars():
    """Additive light must land on the room but never over the cast's faces
    — so `layers.glow` sits above `layers.room` and below `layers.chars` —
    and, because M2's live chart candles live in their OWN layer
    (`layers.monitors`, a stage sibling with a build-once/never-wiped
    contract — deliberately not sharing `layers.props`, whose contract is
    per-cycle wipe-and-rebuild), the glow layer must sit below that layer
    too, or it would wash the candles out. `layers.nameplates` (Sprint 16
    Task 10) sits LAST — a name tag hidden behind the very figure it names
    (the trader's seated head covered all but ~15px of `desk-plate-trader`
    at this cast scale, found by actually rendering the room — `name-trader`
    has since moved to `desk-face-trader`, review round 2, but the layer
    stays last regardless: it is what keeps a label from inheriting a
    reaction's shake/hop) is as much "text where it is not necessary" as
    hovering in mid-air was.
    """
    boot = function_source("boot.js", "boot")
    assert "layers.glow = new PIXI.Container();" in boot
    assert "layers.monitors = new PIXI.Container();" in boot
    match = re.search(r"app\.stage\.addChild\(([^)]*)\);", boot)
    assert match, "boot() no longer builds the stage in one addChild call"
    order = [name.strip() for name in match.group(1).split(",")]
    # `layers.foreground` is the painted furniture that stands in FRONT of
    # the cast (the trader's chair back) — so it belongs between `chars` and
    # `nameplates`, and the list below fixes both relations: above `chars` or
    # the chair cannot occlude anyone, below `nameplates` or the chair back
    # covers a character's name (depth order is the whole point of the layer).
    assert order == ["layers.plate", "layers.room", "layers.glow",
                      "layers.monitors", "layers.props", "layers.chars",
                      "layers.foreground", "layers.nameplates"], order


_VIGNETTE_TICK_JS = """
await boot();
const { app } = need(await W("boot.js"), "app");
const { startAmbient, ambient } = need(
  await W("ambient.js"), "startAmbient", "ambient");
const room = need(await W("room.js"), "drawProceduralRoom", "plateReady");
const added = [];
app.ticker = { add(fn) { added.push(fn); } };
startAmbient();
if (added.length !== 1) throw new Error("expected one ticker: " + added.length);
// Under the default stubs the procedural room's vignette is the shared
// catch-all, which swallows every write. Draw the room once more with a
// container that keeps its properties; `room.vignette` is a live binding, so
// the ticker (which imports it) sees the new one.
class Recorder {
  constructor() {
    return new Proxy({}, {
      get: (t, k) => (k in t ? t[k] : fake),
      set: (t, k, v) => { t[k] = v; return true; },
    });
  }
}
if (!room.plateReady) {
  setPixi({ Container: Recorder });
  room.drawProceduralRoom();
}
let threw = null;
try { added[0]({ deltaMS: 16 }); } catch (e) { threw = String(e); }
console.log(JSON.stringify({
  plateReady: room.plateReady,
  vignetteBuilt: room.vignette !== undefined,
  threw,
  alpha: room.vignette && typeof room.vignette.alpha === "number"
    ? room.vignette.alpha : null,
  eased: ambient.light.vignette,
}));
"""


@needs_node
def test_the_ambient_vignette_is_guarded_for_the_plate_path():
    """`vignette` (the Container) only exists on the procedural path —
    `drawProceduralRoom` is the only place that builds one; `drawPlate`'s
    success path never does. Setting `vignette.alpha` unconditionally inside
    the per-frame ticker throws the moment a plate loads, since the ticker
    runs every frame regardless of which room got drawn — this was the
    crash hiding at the brief's stale `world.html:357`. Graded by running
    the page's own ticker callback under node on both paths: with a plate
    the vignette does not exist and a tick must not throw; on the procedural
    room a tick writes the eased vignette alpha onto it. (This used to slice
    the guard's source text; the callback is now captured from the real
    `startAmbient`, one tick being cheap against the faked PIXI.)
    """
    ambient = function_source("ambient.js", "startAmbient")
    assert "if (!plateReady)" in ambient
    plate = _run_node(world_driver(_VIGNETTE_TICK_JS))
    assert plate["plateReady"] is True and plate["vignetteBuilt"] is False
    assert plate["threw"] is None, (
        "the per-frame ticker touches the vignette on the plate path, "
        f"where there is none: {plate['threw']}"
    )
    procedural = _run_node(world_driver(_VIGNETTE_TICK_JS, plate_loads=False))
    assert procedural["plateReady"] is False and procedural["vignetteBuilt"] is True
    assert procedural["threw"] is None, procedural["threw"]
    assert procedural["alpha"] is not None and (
        procedural["alpha"] == procedural["eased"]
    ), "on the procedural room the ticker must set vignette.alpha to the eased light"
    assert ambient.index("if (!plateReady)") < ambient.index(
        "applyGlow(ambient.light.lift)"
    )


@needs_node
def test_the_glow_builds_its_graphics_once_not_inside_the_ticker():
    """Finding 2 (coordinator, fix round 1): the old `applyGlow` allocated
    `new PIXI.Graphics()` * len(PLATE.glow) every tick — rebuilding geometry
    ~60x/sec, on a box that also encodes 1080p, with no `destroy()` anywhere
    in the file. `ambient.drift`'s dots and the vignette already show the
    right shape for this ticker (build once, mutate a property per tick);
    the glow's own `Graphics` now follow it: allocated once in `drawPlate`'s
    success path (`buildGlows`), mutated (only `.alpha`) inside the ticker.
    """
    draw_plate = function_source("room.js", "drawPlate")
    assert "buildGlows();" in draw_plate, (
        "buildGlows must be called once, when the plate becomes ready"
    )
    ticker = _ambient_ticker_source()
    assert "new PIXI.Graphics()" not in ticker, (
        "a Graphics allocation inside the per-frame ticker rebuilds "
        "geometry ~60x/sec"
    )
    assert "buildGlows(" not in ticker, (
        "buildGlows must not be called from inside the ticker"
    )
    assert "new PIXI.Sprite(" not in ticker, (
        "a glow Sprite allocated inside the per-frame ticker"
    )
    apply_glow = function_source("ambient.js", "applyGlow")
    assert "new PIXI.Sprite(" not in apply_glow
    assert "new PIXI.Graphics()" not in apply_glow, (
        "applyGlow must only mutate .alpha on the pre-built glows"
    )
    assert "buildGlows(" not in apply_glow, (
        "applyGlow must not call buildGlows() itself either — that "
        "would rebuild the geometry every tick just as surely as inlining "
        "the allocation would"
    )


def test_glow_color_matches_the_shared_accent():
    """Finding 3 (coordinator, fix round 1): `GLOW_COLOR` is a fixed,
    room-local accent — deliberately NOT injected from `world/visuals.py`
    (Override 1: the fewer things this canvas reads out of the shared theme
    module, the smaller the KI-019 surface it can retune by accident). But
    it was chosen to match `PALETTE["accent"]` by eye, and nothing enforced
    that beyond a comment — exactly the "loose lighting constant in a
    template" shape `world/visuals.py`'s own module docstring warns about.

    Decision: pin the equality with a test rather than inject the palette
    value, because injecting it would add a new placeholder to
    `api/templating.py`'s `_THEME_REPLACEMENTS` (the shared injection surface
    Override 1 says to keep changes out of) for a value that is deliberately
    room-local — the glow's own comment is explicit that it must NOT track
    `light.warmth`'s colour temperature, i.e. it is meant to be independent
    of the shared theme at runtime. A test pin gets the same drift
    protection (a retune of either constant without the other fails here,
    loudly, in the file a developer is already looking at) without adding a
    third page/overlay dependency on a value nothing else needs.
    """
    from world.visuals import PALETTE

    source = _world_source()
    match = re.search(r"const GLOW_COLOR = (0x[0-9a-fA-F]+);", source)
    assert match, "GLOW_COLOR is no longer a one-line hex const"
    glow_color = int(match.group(1), 16)
    accent = int(PALETTE["accent"].lstrip("#"), 16)
    assert glow_color == accent, (
        f"GLOW_COLOR 0x{glow_color:06x} no longer matches "
        f"PALETTE['accent'] {PALETTE['accent']}"
    )


def test_no_placeholder_shaped_token_hides_in_a_comment():
    """Finding 4 (coordinator, fix round 1): `_render_template` (api/templating.py)
    is a blind whole-document `.replace()` — every occurrence of a
    placeholder's literal string is substituted, not just its own declared
    site. Task 9 shipped exactly this defect once already: a comment reading
    "...never __THEME_VARS__ or..." reused a REAL key's exact string and was
    silently rewritten mid-sentence with the injected CSS block — caught only
    because the result happened to break JS syntax
    (`test_the_rendered_page_is_valid_javascript`).

    `test_no_unsubstituted_placeholders_remain` (this file) checks the
    RENDERED page for `__[A-Z_]+__`-shaped leftovers, but a token that
    collides with a REAL key doesn't leave one — the collision IS what gets
    substituted away, so nothing placeholder-shaped survives to be found
    there. Empirically confirmed against this exact bug before fixing it:
    the buggy revision passed `test_no_unsubstituted_placeholders_remain`.
    The only check that can catch a collision, by construction, has to run
    on the RAW template before substitution — and since several placeholders
    legitimately appear more than once in this page (`__ROOM_LIGHT_JSON__`
    seeds both the `const ROOM_LIGHT` declaration and `ambient.light`'s
    initial value), "exactly once" isn't a safe invariant either. What IS
    always true: a substitution site is code (an assignment, a JSON
    injection point) — never English prose inside a comment.

    Final review pass: `_render_template` (api/templating.py) is not `world.html`'s
    alone — `overlay_signals.html`, `overlay_events.html`, `dashboard.html`,
    `chart.html`, `charts.html` and `standby.html` all go through the same
    blind whole-document `.replace()`, so the collision this test exists to
    catch is exactly as live in any of them. And these templates lean on CSS
    `/* ... */` block comments at least as much as `//` line comments (every
    one of them has at least one `/* */`, several have five or more) — a
    scan that only ever looked at text after `//` was blind to a placeholder-
    shaped token sitting inside a `<style>` block. Both gaps are closed here:
    every `api/templates/*.html` file, and both comment syntaxes.
    """
    templates_dir = Path(__file__).resolve().parents[3] / "api" / "templates"
    paths = sorted(templates_dir.glob("*.html"))
    assert paths, "no templates found under api/templates/ — this test would be vacuous"

    token = re.compile(r"__[A-Z_]+__")

    for path in paths:
        source = path.read_text()

        # Block comments span lines and are not anchored to line starts the
        # way the // scan below is, so they're checked as their own pass.
        for block in re.finditer(r"/\*.*?\*/", source, re.S):
            found = token.search(block.group(0))
            assert not found, (
                f"{path.name}: block comment contains a placeholder-shaped "
                f"token {found.group(0)!r} — _render_template's blind "
                "whole-document .replace() will silently rewrite it if it "
                "matches a real placeholder key"
            )

        for lineno, line in enumerate(source.splitlines(), start=1):
            idx = line.find("//")
            if idx == -1:
                continue
            found = token.search(line[idx:])
            assert not found, (
                f"{path.name}:{lineno}: comment contains a placeholder-shaped "
                f"token {found.group(0)!r} — _render_template's blind "
                "whole-document .replace() will silently rewrite it if it "
                "matches a real placeholder key"
            )


def _glow_driver(*, plate_ready: bool) -> str:
    """The page's own `buildGlows`/`applyGlow`, run against the real
    manifest's `glow` rects — only `PIXI.Graphics` and `layers.glow` are
    stubbed, and the stub records what was actually drawn/mutated rather
    than asserting on source text.
    """
    source = _world_source()
    manifest = _manifest()
    plate = {k: manifest.get(k, []) for k in ("glow", "tubes", "spare_tubes")}
    return (
        f"const PLATE = {json.dumps(plate)};\n"
        f"const plateReady = {str(plate_ready).lower()};\n"
        # KI-089: the glow is a Sprite over a canvas-drawn falloff texture.
        # The fake canvas records every gradient's colour stops, so the
        # texture's edges can be read as numbers rather than trusted.
        "const gradients = [];\n"
        "const document = { createElement() { return { width: 0, height: 0,\n"
        "  getContext() { return { fillRect() {}, globalCompositeOperation: '',\n"
        "    createLinearGradient(x0, y0, x1, y1) {\n"
        "      const g = { axis: [x1 - x0, y1 - y0], stops: [],\n"
        "        addColorStop(o, c) { this.stops.push([o, c]); } };\n"
        "      gradients.push(g); return g; } }; } }; } };\n"
        "let textures = 0;\n"
        "class FakeSprite {\n"
        "  constructor(texture) {\n"
        "    this.texture = texture; this.blendMode = null; this.alpha = 1;\n"
        "    this.width = 0; this.height = 0; this.x = 0; this.y = 0;\n"
        "    this.anchor = { set: (a) => { this.anchorAt = a; } };\n"
        "    this.position = { set: (x, y) => { this.x = x; this.y = y; } };\n"
        "  }\n"
        "}\n"
        "const PIXI = { Sprite: FakeSprite,\n"
        "  Texture: { from: (canvas) => ({ id: ++textures, canvas }) } };\n"
        "const layers = { glow: { children: [],\n"
        "  removeChildren() { this.children = []; },\n"
        "  addChild(c) { this.children.push(c); } } };\n"
        "let glows = [];\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "GLOW_COLOR")
        + "\n"
        + _js_const(source, "GLOW_LIFT_TO_ALPHA")
        + "\n"
        # T10: the rule moved to rules.js, shared with the three.js room.
        + function_source("rules.js", "glowAlpha")
        + "\n"
        + function_source("rules.js", "easeLight")
        + "\n"
        + _js_const(source, "GLOW_SPREAD")
        + "\n"
        + "let glowTexture = null;\n"
        + function_source("ambient.js", "glowLightTexture")
        + "\n"
        + function_source("ambient.js", "glowShapes")
        + "\n"
        + function_source("ambient.js", "buildGlows")
        + "\n"
        + function_source("ambient.js", "applyGlow")
        + "\n"
    )


@needs_node
def test_the_glow_brightens_monotonically_across_all_four_tiers():
    """Override 4's acceptance question: a real tier-3 event still has to
    read as a moment even inside a richer, painted room. Once the room has
    fully settled at a tier (the EASE itself is tested separately, in
    `test_the_glow_eases_in_step_with_the_rest_of_the_room_not_a_frame`),
    the final brightness at each tier must be strictly higher than the
    last. Feeds `applyGlow` each tier's own settled `lift` (from the real
    `room_light` ramp) and checks what it actually painted — not a claim
    about the source text.
    """
    from world.visuals import room_light

    glow = _manifest()["glow"]
    assert glow, "no glow rects in the manifest — this test would be vacuous"

    driver = _glow_driver(plate_ready=True) + (
        "buildGlows();\n"
        f"const lifts = {json.dumps([room_light(t)['lift'] for t in range(4)])};\n"
        "const out = [];\n"
        "for (const lift of lifts) {\n"
        "  applyGlow(lift);\n"
        "  out.push(layers.glow.children.map((c) => ({\n"
        "    alpha: c.alpha, texture: c.texture.id, blend: c.blendMode,\n"
        "  })));\n"
        "}\n"
        "console.log(JSON.stringify(out));\n"
    )
    emitted = _run_node(driver)
    assert len(emitted) == 4
    for per_tier in emitted:
        assert per_tier, "buildGlows built nothing to light"
        for rect in per_tier:
            assert rect["blend"] == "add"

    # Monotonic per rect: the SETTLED alpha painted over the SAME glow rect
    # must rise with tier, never fall or flatten — the ramp's own
    # monotonicity (test_visuals_ramp_is_shared.py) is necessary but not
    # sufficient; this is the proof that applyGlow actually passes it
    # through.
    for i in range(len(emitted[0])):
        alphas = [emitted[tier][i]["alpha"] for tier in range(4)]
        assert alphas == sorted(alphas), (i, alphas)
        assert len(set(alphas)) > 1, f"glow rect {i} never brightens at all"

    # Colour must not drift with tier: brightening has to come from alpha,
    # not hue, or the "desk lamp stays amber at every tier" claim is false.
    # The colour is baked into ONE texture (KI-089), so "never changes
    # colour" is "never changes texture".
    for i in range(len(emitted[0])):
        textures = {emitted[tier][i]["texture"] for tier in range(4)}
        assert len(textures) == 1, f"glow {i} changes texture across tiers: {textures}"


@needs_node
def test_build_glows_is_idempotent():
    """Only one caller today (drawPlate's try block, once) — but the review
    that moved `plateReady` below the builders also asked for this: a second
    call, whether from a future retry path or from a throw that unwinds and
    gets attempted again, must REPLACE the glows in `layers.glow`, not stack
    a second set behind the first at double the intended brightness."""
    driver = _glow_driver(plate_ready=True) + (
        "buildGlows();\n"
        "const once = layers.glow.children.length;\n"
        "buildGlows();\n"
        "console.log(JSON.stringify([once, layers.glow.children.length]));\n"
    )
    once, twice = _run_node(driver)
    assert once > 0
    assert twice == once, (
        "a second buildGlows() call left the first call's glows behind "
        "instead of clearing layers.glow first"
    )


@needs_node
def test_each_painted_tube_glows_on_its_own_bore():
    """KI-089: one flat amber rect per tube PAIR read as a UI highlight box
    on air. Light off a glass tube lives on the tube. Every painted tube —
    assigned or spare — gets its own glow centred on its measured bore, and
    no glow leaves the manifest rect the chart-overlap validator
    (`glow_chart_overlaps`) cleared it for."""
    manifest = _manifest()
    tubes = manifest["tubes"] + manifest["spare_tubes"]
    driver = _glow_driver(plate_ready=True) + (
        "buildGlows();\n"
        "console.log(JSON.stringify(layers.glow.children.map((c) => (\n"
        "  { x: c.x, y: c.y, w: c.width, h: c.height, a: c.anchorAt }))));\n"
    )
    glows = _run_node(driver)
    assert sorted(g["x"] for g in glows) == sorted(t["x"] for t in tubes)
    slack = 0.5
    for g in glows:
        assert g["a"] == 0.5
        left, right = g["x"] - g["w"] / 2, g["x"] + g["w"] / 2
        top, bottom = g["y"] - g["h"] / 2, g["y"] + g["h"] / 2
        assert any(
            left >= r["x"] - slack and right <= r["x"] + r["w"] + slack
            and top >= r["y"] - slack and bottom <= r["y"] + r["h"] + slack
            for r in manifest["glow"]
        ), g
        tube = next(t for t in tubes if t["x"] == g["x"])
        # Fitted to the tube, not the pair: narrower than the rect, wider
        # than the glass, and spanning the tube's own height.
        assert tube["width"] < g["w"] < 2.5 * tube["width"], (g, tube)
        assert top <= tube["base_y"] - tube["height"] + slack
        assert bottom >= tube["base_y"] - slack


@needs_node
def test_the_glow_has_no_straight_edges():
    """KI-089, the rule rather than the instance: whatever the glow's size,
    its light falls to NOTHING at every edge of what it draws, on both axes.
    A texture that stays lit at its border is a rectangle again, just a
    smaller one."""
    driver = _glow_driver(plate_ready=True) + (
        "buildGlows();\n"
        "console.log(JSON.stringify(gradients));\n"
    )
    gradients = _run_node(driver)
    axes = {("x" if g["axis"][1] == 0 else "y") for g in gradients}
    assert axes == {"x", "y"}, gradients

    def alpha(css):
        return float(css.rsplit(",", 1)[1].rstrip(")"))

    for g in gradients:
        stops = sorted(g["stops"])
        assert stops[0][0] == 0 and stops[-1][0] == 1, g
        assert alpha(stops[0][1]) == 0 and alpha(stops[-1][1]) == 0, g
        assert max(alpha(c) for _, c in stops) == 1, g


@needs_node
def test_the_no_plate_path_never_populates_the_glow_layer():
    """Override 2: with no plate, `buildGlows` is never invoked at all
    (`drawPlate`'s `!PLATE_SRC`/catch branches call `drawProceduralRoom`
    instead, and never reach the `plateReady = true; buildGlows();`
    pair), so `layers.glow` never gets a child to light in the first place.

    Final review pass: this test's own driver does NOT establish that
    `applyGlow` is a no-op regardless of what it's fed — with `glows` empty
    throughout (buildGlows was never called), the `for (const glow of
    glows)` loop is a no-op whether or not the `if (!plateReady) return;`
    guard even exists. That broader claim is the separate
    `test_apply_glow_stays_dark_when_the_plate_is_not_ready_even_if_built`
    below, which builds glows UNCONDITIONALLY first so there is something
    for the guard to actually stop. This one just pins the realistic call
    pattern: with no plate, the layer stays empty."""
    driver = _glow_driver(plate_ready=False) + (
        "const out = [];\n"
        "for (const lift of [0, 0.05, 0.12, 0.22]) {\n"
        "  applyGlow(lift);\n"
        "  out.push(layers.glow.children.length);\n"
        "}\n"
        "console.log(JSON.stringify(out));\n"
    )
    emitted = _run_node(driver)
    assert emitted == [0, 0, 0, 0]


@needs_node
def test_apply_glow_stays_dark_when_the_plate_is_not_ready_even_if_built():
    """The realistic no-plate path never calls `buildGlows` at all
    (see the test above), so on its own that leaves `applyGlow`'s
    `if (!plateReady) return;` guard unreachable — a `glows` array
    that already had children in it (say, from a future edit that calls
    `buildGlows` somewhere it shouldn't) would otherwise get lit up by
    `applyGlow` regardless of `plateReady`, since the guard is the only
    thing standing between "no plate" and "light it anyway". Builds the
    glows UNCONDITIONALLY here — deliberately bypassing the real call
    pattern — so the guard itself, not just today's caller discipline, is
    what this test is pinning.
    """
    driver = _glow_driver(plate_ready=False) + (
        "buildGlows();\n"
        "const before = layers.glow.children.map((c) => c.alpha);\n"
        "applyGlow(0.22);\n"
        "const after = layers.glow.children.map((c) => c.alpha);\n"
        "console.log(JSON.stringify({ before, after }));\n"
    )
    result = _run_node(driver)
    assert result["before"], "buildGlows built nothing to test the guard against"
    assert result["before"] == result["after"], (
        "applyGlow must leave the glows exactly as buildGlows left "
        "them when plateReady is false — it changed them instead"
    )


def _tick_snippet(source: str) -> str:
    """The ticker's own contiguous tier/ease/`applyGlow` call — sliced
    verbatim between two anchors rather than restated, so a mutated CALL
    SITE (not just a mutated `applyGlow`) shows up here. Not brace-delimited
    (it's a `const`, a `for` block, a dead `if` block, then a bare call), so
    plain string slicing between the real first and last lines does the job
    `_js_block` does for a single construct.
    """
    start = source.index(
        "const tier = Math.max(0, Math.min(3, Math.round(ambient.tier)));"
    )
    end_marker = "applyGlow(ambient.light.lift);"
    end = source.index(end_marker, start) + len(end_marker)
    return source[start:end]


@needs_node
def test_the_glow_eases_in_step_with_the_rest_of_the_room_not_a_frame():
    """Finding 1 (coordinator, fix round 1): `applyGlow` used to read
    `ROOM_LIGHT[tier].lift` directly — the ramp's raw TARGET — while the
    very same ticker block eases `ambient.light.lift` toward that target
    over ~4s ("a swell you can watch arrive, not a cut"). `ambient.tier`
    jumps discretely (`readAmbient` takes the symbols' current max each
    poll), so the old code snapped the glow to full tier-3 alpha in ONE
    FRAME while the vignette/warmth/background dimming beside it kept
    easing for four more seconds — two speeds for one swell, which the
    sprint's acceptance criterion (a tier-3 event reads as a MOMENT, not a
    flash) can't survive as a pop.

    Runs the REAL ticker call site verbatim (`_tick_snippet` — the tier
    lookup, the ease loop, and the actual `applyGlow(ambient.light.lift)`
    call, not a restatement of any of it) beside the real
    `applyGlow`/`buildGlows`, simulating a hard tier-0-to-tier-3 jump
    one 1/60s frame at a time and checking what got written each frame. A
    regression at the CALL SITE (reverting to `applyGlow(want.lift)`, say)
    would be invisible to a test that only re-ran the ease arithmetic
    itself; this runs the line that actually calls it.
    """
    from world.visuals import room_light

    source = _world_source()
    match = re.search(r"const GLOW_LIFT_TO_ALPHA = ([\d.]+);", source)
    assert match, "GLOW_LIFT_TO_ALPHA is no longer a one-line numeric const"
    glow_lift_to_alpha = float(match.group(1))

    driver = (
        _glow_driver(plate_ready=True)
        + f"const ROOM_LIGHT = {json.dumps([room_light(t) for t in range(4)])};\n"
        + "buildGlows();\n"
        # `ambient.tier = 3` forces the tick snippet's own tier/want lookup
        # to a hard jump straight to tier 3; `.light` starts at the calm end,
        # same as the real `ambient` object's own initializer
        # (`light: { ...ROOM_LIGHT[0] }`).
        + "const ambient = { tier: 3, light: { ...ROOM_LIGHT[0] } };\n"
        + "const dt = 1 / 60;\n"
        + "const alphas = [];\n"
        + "for (let frame = 0; frame < 1800; frame++) {\n"
        + _tick_snippet(source)
        + "\n"
        + "  alphas.push(layers.glow.children[0].alpha);\n"
        + "}\n"
        + "console.log(JSON.stringify({\n"
        + "  first: alphas[0], early: alphas[5], mid: alphas[15], last: alphas[1799],\n"
        + "}));\n"
    )
    result = _run_node(driver)
    settled = min(1, room_light(3)["lift"] * glow_lift_to_alpha)

    # Frame 0 must not already be near the settled brightness — a one-frame
    # jump to (near) `settled` IS the pop this test exists to catch.
    assert result["first"] < settled * 0.5, (
        f"frame 0 alpha {result['first']} is already within striking "
        f"distance of the settled value {settled} — the glow is popping, "
        "not easing"
    )
    # Still climbing well into the window — not flat, not already arrived.
    assert result["first"] < result["early"] < result["mid"], result
    # And it has to actually GET somewhere: settle near the real target
    # within the simulated window (30s of frames at 60fps is many time
    # constants past the ~4s ease).
    assert abs(result["last"] - settled) < 0.02, (result["last"], settled)
