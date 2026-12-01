"""World page checks: The keyline (increment 15).

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import math
import re
from pathlib import Path

import pytest
from _wp_helpers import (
    _geometry_driver,
    _hand_webs,
    _inside_convex,
    _inside_round_rect,
    _js_block,
    _js_const,
    _manifest,
    _profile_head_run,
    _relative_luminance,
    _rig_bone_driver,
    _run_node,
    _seated_rig_run,
    _without_comments,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
    run_world,
)

# --- The keyline (increment 15) -------------------------------------------


def _keyline_fragment(source: str) -> str:
    match = re.search(r"const KEYLINE_FRAGMENT = `(.*?)`;", source, re.S)
    assert match, "the page no longer declares KEYLINE_FRAGMENT as a template literal"
    return match.group(1)


def test_the_keyline_shader_declares_shared_uniforms_at_the_vertex_precision():
    """The bug the keyline's probe caught on its first frame, pinned.

    PixiJS's default filter vertex declares `uInputSize` (and its siblings)
    with no qualifier, so they are `highp`; a fragment shader defaults to
    `mediump`. GLSL refuses to LINK a program whose shared uniform differs in
    precision between stages -- "Precisions of uniform 'uInputSize' differ" --
    and Pixi reports that as a console error and draws nothing. The probe
    turned that into an unoutlined trader instead of an invisible one, but
    the keyline was silently off. Every uniform the vendored vertex declares
    must be `highp` if the fragment declares it too.
    """
    pixi = (
        Path(__file__).resolve().parents[3] / "api" / "static" / "pixi-8.19.0.min.js"
    ).read_text()
    vertex_at = pixi.index("in vec2 aPosition;")
    vertex = pixi[vertex_at : pixi.index("`", vertex_at)]
    shared = set(re.findall(r"uniform\s+vec\d\s+(\w+);", vertex))
    assert "uInputSize" in shared, "could not read the vendored filter vertex"

    fragment = _keyline_fragment(_world_source())
    declared = re.findall(
        r"uniform\s+(highp\s+|mediump\s+|lowp\s+)?\w+\s+(\w+);", fragment
    )
    checked = [name for _, name in declared if name in shared]
    assert checked, (
        "the fragment reads no uniform the vertex shares; this test graded nothing"
    )
    for qualifier, name in declared:
        if name in shared:
            assert qualifier.strip() == "highp", (
                f"`{name}` is declared {qualifier.strip() or 'without a precision'} "
                "in the keyline fragment and highp in Pixi's filter vertex: the "
                "program will not link and the trader loses his outline."
            )


def _keyline_driver(source: str, scenario: str) -> str:
    """`keylineFilter` against a stub renderer, one scenario per process
    (the page caches the outcome in a module-level `let`)."""
    return (
        "const LIGHT = { warmth: '#f0a848', direction: [-0.55, 0.84] };\n"
        + _js_block(source, "const KEYLINE = {") + ";\n"
        + function_source("keyline.js", "rimFromLight") + "\n"
        + "const RIM = rimFromLight(LIGHT);\n"
        + function_source("keyline.js", "rimAmount") + "\n"
        + "const PROBE_GREY = 0x40;\n"
        + "const KEYLINE_FRAGMENT = '';\n"
        + "let keylineCache;\n"
        + function_source("keyline.js", "keylineFilter") + "\n"
        + function_source("keyline.js", "keylineProves") + "\n"
        + """
        const window = {};
        const scenario = %s;
        // A 32x32 target the stub "renders" into. The page draws a grey
        // square at 11..22; a working shader snaps it onto the global 2px grid
        // (10..23), rims its outer cell (toward the lamp's warmth, more on the
        // side facing the key) and puts the keyline one cell outside (8..25).
        // `passthrough` returns the square untouched; `bounds` is the shimmer
        // bug -- a grid anchored at the odd bounds origin, so the square lands
        // on 11..24 with its keyline at 9..10 and column 10 is keyline, not
        // rim. `norim` outlines on the right grid and draws no rim (KI-058's
        // failure); `undirected` rims every edge by `floor` alone;
        // `facingonly` rims only the edges that face the key.
        function frame(works) {
          const px = new Uint8Array(32 * 32 * 4);
          const k = KEYLINE.color;
          const g = PROBE_GREY;
          const rimmed = works || ["bounds", "undirected", "facingonly"].includes(scenario);
          const outlined = rimmed || scenario === "norim";
          const [lo, hi, rlo, rhi] = scenario === "bounds" ? [11, 25, 9, 27]
            : scenario === "passthrough" ? [11, 23, 11, 23] : [10, 24, 8, 26];
          for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
            const i = (y * 32 + x) * 4;
            const inside = x >= lo && x < hi && y >= lo && y < hi;
            const ring = x >= rlo && x < rhi && y >= rlo && y < rhi;
            if (inside && (outlined || scenario === "passthrough")) {
              const nx = (x >= hi - 2 ? 1 : 0) - (x < lo + 2 ? 1 : 0);
              const ny = (y >= hi - 2 ? 1 : 0) - (y < lo + 2 ? 1 : 0);
              const edge = rimmed && (nx || ny);
              const facingOnly = scenario === "facingonly" && rimAmount(nx, ny) === RIM.floor;
              const m = !edge || facingOnly ? 0
                : scenario === "undirected" ? RIM.floor : rimAmount(nx, ny);
              px.set([...RIM.color.map((c) => Math.round(g + (c * 255 - g) * m)), 255], i);
            } else if (outlined && ring) px.set([(k >> 16) & 255, (k >> 8) & 255, k & 255, 255], i);
          }
          return px;
        }
        class Filter { constructor(o) {
          if (scenario === "throws") throw new Error("no program");
          this.opts = o; } }
        const PIXI = {
          RendererType: { WEBGL: 1, WEBGPU: 2 },
          Filter, defaultFilterVert: "",
          GlProgram: { from: (o) => o },
          Container: class { addChild() {} destroy() {} },
          Graphics: class { rect() { return this; } fill() { return this; } },
          RenderTexture: { create: () => ({ destroy() {} }) },
        };
        const app = { renderer: {
          type: scenario === "webgpu" ? 2 : 1,
          render() {},
          extract: { pixels: () => ({ pixels: frame(scenario === "works"), width: 32 }) },
        } };
        const got = keylineFilter();
        console.log(JSON.stringify({ attached: !!got, state: window.__keyline,
                                     cachedTwice: keylineFilter() === got }));
        """ % json.dumps(scenario)  # noqa: E501
    )


@needs_node
@pytest.mark.parametrize(
    "scenario",
    [
        "webgpu",
        "throws",
        "blank",
        "passthrough",
        "bounds",
        "norim",
        "undirected",
        "facingonly",
    ],
)
def test_a_keyline_that_cannot_be_proven_is_not_worn(scenario):
    """No WebGL, a throw, or a shader that draws nothing: the trader goes on
    air unoutlined -- never invisible. The failure path, written first.

    `blank` is the one that matters: a shader that fails to compile does NOT
    throw in PixiJS, it logs and draws transparent pixels, which is how the
    precision bug above presented. Only reading the pixels back catches it.
    `passthrough` keeps the square and draws no ring -- a probe that checked
    only the inside would wear a filter that pixelates and never outlines.
    `bounds` outlines correctly but on a grid anchored to the filter's own
    bounds, which shimmers as the figure breathes (measured, increment 15).
    `norim` outlines on the right grid but draws no light edge -- the KI-058
    trader, whose dark keyline is 1.4:1 on the dark room -- and `undirected`
    draws a rim that ignores where the lamp is. `facingonly` lights just the
    edges that face the key: his shoes and shins face the floor, and those are
    the edges below 3:1, so a rim that skips them fixes nothing.
    """
    out = _run_node(_keyline_driver(_world_source(), scenario))
    assert not out["attached"], f"the keyline was attached in the {scenario!r} case"
    assert out["state"].startswith("off"), out["state"]
    assert out["cachedTwice"], "the outcome is not cached; every figure would re-probe"


@needs_node
def test_a_keyline_that_draws_the_proof_is_worn():
    """The same probe passes a shader that does its job, so the three refusals
    above are the probe discriminating, not the probe always saying no."""
    out = _run_node(_keyline_driver(_world_source(), "works"))
    assert out["attached"] and out["state"] == "on", out


@needs_node
def test_only_the_seated_rig_wears_the_keyline_and_never_its_labels():
    """On `rig`, inside the seated branch; never on `container`.

    `container` also holds the name tag, the stat line and the mood tag, and
    a keyline round type is a sticker. The machine keeps its own rim -- it is
    a glyph -- so the filter is the person's alone.
    """
    body = _without_comments(function_source("character.js", "character"))
    guard = re.search(
        r'const keyline = container\.pose === "seated" \? keylineFilter\(\) : null;'
        r"\s*if \(keyline\) rig\.filters = \[keyline\];",
        body,
    )
    assert guard, "the keyline is no longer attached to the rig under the seated guard"
    assert "container.filters" not in body, (
        "a filter on `container` outlines the labels"
    )
    assert body.count("keylineFilter(") == 1


@needs_node
def test_both_shoes_sit_between_the_floor_and_the_jeans():
    """Floor < shoe < jeans: a shoe LIGHTER than the floor, darker than the leg.

    Reverses increment 16's "darker than the floor" (user, 2026-09-24,
    "try to lighten up shoes"). Darker did not read either: the plate floor
    under the feet is `#1e222e`, the figure's own soft shadow takes it to
    ~`#191c27` round the shoes, and a `#181a22` shoe on that is ratio ~1.0 --
    the shins simply stopped. The reference lights its shoe at ~2.25x its
    floor (`#233444` on `#1a202c`) and keeps it bluer than the floor, so it
    reads as a shoe rather than a patch of the same floor; increment 16's
    refused `#2a2e3c` was a GREY the floor's own hue, which is what read as a
    puddle. And the shoe stays the darkest thing on the leg, below the jeans.

    Every drawn volume nearest `HUMAN.shoes` in the palette is a shoe, near
    and far alike; each one's base rung, rendered through the page's own
    `shade`, is held against the median plate floor in the band
    `measure_floor_band` measures where the feet land, and against the jeans.
    """
    from PIL import Image

    from tools.measure_chair import PLATE_PNG, measure_floor_band

    emitted = _seated_rig_run()
    palette = emitted["HUMAN"]

    def rgb(c: int) -> tuple:
        return ((c >> 16) & 255, (c >> 8) & 255, c & 255)

    def nearest(c: int) -> str:
        return min(
            # `hem` and `contact` are near the new, lighter shoe in value.
            ("sweater", "jeans", "skin", "shoes", "crease", "hem", "contact"),
            key=lambda k: sum((a - b) ** 2 for a, b in zip(rgb(c), rgb(palette[k]))),
        )

    shoes = sorted(
        {d["fill"] for d in emitted["drawn"] if nearest(d["fill"]) == "shoes"}
    )
    assert len(shoes) == 2, f"expected a near and a far shoe colour, found {shoes}"
    source = _world_source()
    rendered = _run_node(
        "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + function_source("shading.js", "mixHex")
        + "\n"
        + function_source("shading.js", "shade")
        + "\n"
        + function_source("shading.js", "rampLevel")
        + "\n"
        + f"console.log(JSON.stringify({json.dumps(shoes)}"
        ".map((c) => shade(c, rampLevel('base')))));"
    )
    far, near = measure_floor_band()
    hips = _manifest()["cast"]["trader"]["sit_anchor"]
    plate = Image.open(PLATE_PNG).convert("RGB")
    floor = sorted(
        _relative_luminance((p[0] << 16) | (p[1] << 8) | p[2])
        for x in range(hips["x"] - 200, hips["x"] - 60)
        for y in range(far, near)
        for p in [plate.getpixel((x, y))]
    )
    floor = floor[len(floor) // 2]
    # How blue the floor is, as the median of blue-minus-red over the same
    # pixels: the shoe has to be bluer than THAT, not than grey.
    blues = sorted(
        p[2] - p[0]
        for x in range(hips["x"] - 200, hips["x"] - 60)
        for y in range(far, near)
        for p in [plate.getpixel((x, y))]
    )
    floor_blue = blues[len(blues) // 2]
    jeans = _relative_luminance(palette["jeans"])
    for authored, shaded in zip(shoes, rendered):
        ratio = _relative_luminance(shaded) / floor
        # 1.3, not the reference's 2.25: the shoe must part from the shin
        # too, and `#233246` (1.9x) merged into the jeans on the frame.
        assert ratio >= 1.3, (
            f"a shoe authored {authored:#08x} renders {shaded:#08x}, "
            f"{ratio:.2f}x the floor's luminance: dark on dark, the shin just stops"
        )
        assert _relative_luminance(shaded) < jeans, (
            f"a shoe renders {shaded:#08x}, no darker than the jeans: the foot "
            "reads as more trouser leg"
        )
        r, g, b = rgb(shaded)
        assert b - r >= floor_blue + 8, (
            f"a shoe renders {shaded:#08x} (blue-red {b - r}) against a floor "
            f"at {floor_blue}: a shoe in the floor's own hue is the puddle "
            "increment 16 refused (`#2a2e3c`, 18); the reference's is 33"
        )


@needs_node
def test_no_path_band_leaves_its_outline():
    """Every `litPath` outline graded here is CONVEX, and every band `paint`
    draws inside it stays inside it. (The concave one, the splayed hand, is
    banded on its hull and cut back; it is graded in
    `test_the_splayed_hand_keeps_its_light_patch`.)

    Increment 18 drew the face and fringe as outlines rather than rects
    ("natural, without blocks"). A band is the outline shrunk about its
    centroid and slid toward the lamp; that is contained only while the
    outline is convex — shrink a concave one and the band pokes out through
    the notch, the rounded-corner leak `bandInside` was written to stop. So
    both halves are graded: the shape, and the page's own banding of it,
    for both sides the profile can face.
    """
    source = _world_source()
    P = _profile_head_run()["P"]
    # Each outline with the two ways the page places it: the head mirrors
    # about x = 0 by `side`. The hand is not here since Sprint 17 #7: its
    # splayed fingers make it concave on purpose, so its bands are graded by
    # area in `test_the_splayed_hand_keeps_its_light_patch`.
    placements = {
        "face": [[[s * x, y] for x, y in P["face"]] for s in (-1, 1)],
        "fringe": [[[s * x, y] for x, y in P["fringe"]] for s in (-1, 1)],
        # The torso (increment 19) mirrors with the chair's facing.
        "torso": [[[s * x, y] for x, y in _torso_outline()] for s in (-1, 1)],
        # The neck (2026-09-25) is a path now, not a rounded rect, and it
        # mirrors with the torso.
        "neck": [[[s * x, y] for x, y in _neck_outline()] for s in (-1, 1)],
    }
    # The limbs (increment 20) are built at runtime from the pose, so they
    # come off the rig itself: one outline per side, both chains.
    rig = _run_node(_rig_bone_driver(source))
    for name, index in (("thigh", 0), ("shin", 1)):
        placements[name] = [
            rig["bones"][index]["outline"],
            rig["bones"][index + 3]["outline"],
        ]
    placements["upper arm"] = [a["outline"] for a in rig["arms"]]
    placements["forearm"] = [a["foreOutline"] for a in rig["arms"]]
    for name, both in placements.items():
        for side, mirrored in zip((-1, 1), both):
            n = len(mirrored)
            turns = [
                (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                for a, b, c in (
                    (mirrored[i], mirrored[(i + 1) % n], mirrored[(i + 2) % n])
                    for i in range(n)
                )
            ]
            assert all(t > 0 for t in turns) or all(t < 0 for t in turns), (
                f"the {name} outline is not convex (turns {turns}); its bands "
                "would leak through the concavity"
            )
            driver = _geometry_driver(
                source,
                f"const PTS = {json.dumps(mirrored)};\n"
                + """
                const bands = [];
                const g = { poly(flat) { bands.push(flat); return this; },
                            fill() { return this; }, stroke() { return this; } };
                const vol = litPath(PTS);
                for (const band of Object.values(BAND_INSET)) vol.band(g, band);
                console.log(JSON.stringify({ bands, inset: BAND_INSET }));
                """,
            )
            emitted = _run_node(driver)
            assert len(emitted["bands"]) == len(emitted["inset"])
            outline = [tuple(p) for p in mirrored]
            for flat in emitted["bands"]:
                for px, py in zip(flat[0::2], flat[1::2]):
                    # One quantum of slack: band vertices land on 1/64.
                    inside = _inside_convex(outline, px, py) or any(
                        _inside_convex(outline, px + dx, py + dy)
                        for dx in (-1 / 64, 1 / 64) for dy in (-1 / 64, 1 / 64)
                    )
                    assert inside, (
                        f"facing {side:+d}, a band of the {name} leaves its "
                        f"outline at ({px}, {py})"
                    )


def _inside_concave(pts, px, py) -> bool:
    """Is (px, py) inside the simple polygon `pts`, convex or not (even-odd)?
    The concave counterpart of `_inside_convex`, for outlines with notches."""
    inside = False
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if (ay > py) != (by > py) and px < ax + (bx - ax) * (py - ay) / (by - ay):
            inside = not inside
    return inside


def _outline_distance(pts, px, py) -> float:
    """How far (px, py) is from the nearest point of the closed outline `pts`."""
    best = math.inf
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        t = (
            0.0
            if span < 1e-12
            else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
        )
        best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
    return best


def _shoelace(pts) -> float:
    """The area `pts` encloses. A zero-width seam traced out and back adds 0."""
    edges = zip(pts, pts[1:] + pts[:1])
    return abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in edges)) / 2


# The share of the hand's area its LIT band must cover. The convex hand
# before Sprint 17 #7 measured 0.26 under the same `litPath`; the splayed hand,
# banded on its hull and cut back to its outline, measures 0.29. The flat
# painting #7 first shipped measured 0 (its lit band was a zero-area triangle).
HAND_LIT_SHARE_MIN = 0.15


@needs_node
def test_the_splayed_hand_keeps_its_light_patch():
    """The splayed hand is lit like every other volume: a lit patch toward
    the lamp, inside a base band, inside the whole hand, none of it out
    through a notch between two fingers.

    Sprint 17 #7 splayed the fingers, which makes `HAND_OUTLINE` concave, and
    `litPath` then painted a concave outline flat: shade and base bands were
    the outline, the lit band was empty. The lighter patch near the cuff went
    and the user asked for it back. Banding a concave outline the convex way
    (shrink about the centroid) leaks through the notches, so the page bands
    the outline's convex hull and cuts each band back to the outline.

    Graded on both ways `seatedRig` places the hand, and by AREA rather than
    by vertex: a band over a notch can have every vertex on the hand and
    still paint the gap between two fingers, so each band is sampled on a
    grid and every sample inside it must be on the hand.
    """
    source = _world_source()
    hand = json.loads(
        _js_const(source, "HAND_OUTLINE").split("=", 1)[1].strip().rstrip(";")
    )
    assert _hand_webs(hand), "the hand is convex: this test grades a concave outline"
    across = max(x for x, _ in hand)
    for label, placed in (
        ("flare on +x", hand),
        ("flare on -x", [[across - x, y] for x, y in hand]),
    ):
        driver = _geometry_driver(
            source,
            f"const PTS = {json.dumps(placed)};\n"
            + """
            const bands = [];
            const g = { poly(flat) { bands.push(flat); return this; },
                        fill() { return this; }, stroke() { return this; } };
            const vol = litPath(PTS);
            for (const band of [BAND_INSET.shade, BAND_INSET.base, BAND_INSET.lit]) {
              vol.band(g, band);
            }
            console.log(JSON.stringify({ bands, key: KEY_AXIS }));
            """,
        )
        emitted = _run_node(driver)
        outline = [tuple(p) for p in placed]
        polys = [list(zip(f[0::2], f[1::2])) for f in emitted["bands"]]
        assert len(polys) == 3, f"{label}: {len(polys)} band(s)"
        whole = _shoelace(outline)
        shade, base, lit = (_shoelace(p) for p in polys)
        assert abs(shade - whole) <= 0.02 * whole, (
            f"{label}: the shade band covers {shade:.1f} of the hand's {whole:.1f}"
        )
        assert lit >= HAND_LIT_SHARE_MIN * whole, (
            f"{label}: the lit band covers {lit / whole:.1%} of the hand (needs "
            f"{HAND_LIT_SHARE_MIN:.0%}): the hand is painted flat, no light patch"
        )
        assert shade > base > lit, (
            f"{label}: band areas {shade:.1f}/{base:.1f}/{lit:.1f}"
        )
        step = 0.25
        lit_samples = []
        for name, poly in zip(("shade", "base", "lit"), polys):
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            for i in range(int((max(ys) - min(ys)) / step) + 1):
                py = min(ys) + (i + 0.5) * step
                for j in range(int((max(xs) - min(xs)) / step) + 1):
                    px = min(xs) + (j + 0.5) * step
                    if not _inside_concave(poly, px, py):
                        continue
                    assert (_inside_concave(outline, px, py)
                            or _outline_distance(outline, px, py) <= 1 / 64), (
                        f"{label}: the {name} band paints ({px:.2f}, {py:.2f}), "
                        "off the hand (through a notch?)"
                    )
                    if name == "lit":
                        lit_samples.append((px, py))
        # Toward the lamp: the lit patch's centre sits on the lamp's side of
        # the hand's (the band slides along -KEY_AXIS, as on a convex path).
        kx, ky = emitted["key"]
        x_lo, y_lo = min(x for x, _ in outline), min(y for _, y in outline)
        x_hi, y_hi = max(x for x, _ in outline), max(y for _, y in outline)
        hand_samples = [
            (x_lo + (i + 0.5) * step, y_lo + (j + 0.5) * step)
            for i in range(int((x_hi - x_lo) / step) + 1)
            for j in range(int((y_hi - y_lo) / step) + 1)
            if _inside_concave(
                outline, x_lo + (i + 0.5) * step, y_lo + (j + 0.5) * step
            )
        ]
        hx = sum(x for x, _ in hand_samples) / len(hand_samples)
        hy = sum(y for _, y in hand_samples) / len(hand_samples)
        lx = sum(x for x, _ in lit_samples) / len(lit_samples)
        ly = sum(y for _, y in lit_samples) / len(lit_samples)
        assert (lx - hx) * -kx + (ly - hy) * -ky > 0.5, (
            f"{label}: the lit patch centre ({lx:.1f}, {ly:.1f}) is not toward the "
            f"lamp (KEY_AXIS {kx:.2f}, {ky:.2f}) from the hand's ({hx:.1f}, {hy:.1f})"
        )


@needs_node
def test_a_clip_that_applies_no_edge_leaves_the_empty_band():
    """`clipToConvex` cuts the subject by one half-plane per clip edge and
    skips an edge shorter than 1e-9. When EVERY edge is skipped (a clip of
    coincident points, or no clip at all) nothing was cut, and it returned
    `subject` itself, quantised, as if that were the band: the whole concave
    outline painted as a band no clip had approved. Sprint 18 #50. It is
    latent (`litPath` only reaches it with a hull band, which is never
    degenerate for the hand), so this pins the function, not a render.

    "Nothing left" has one spelling here, the subject's first vertex three
    times (a zero-area triangle that fills nothing, what the flat rule
    painted), and a clip that applied no edge must say it the same way. The
    controls keep the fix honest from the other side: an applied clip still
    cuts, and a degenerate edge among real ones is skipped, not fatal.
    """
    got = run_world(
        'const { clipToConvex } = need(await W("shading.js"), "clipToConvex");'
        # A concave L whose first vertex is not the origin, so an empty band
        # of zeros (or of nothing) cannot pass for [s0, s0, s0].
        "const L = [[2, 3], [6, 3], [6, 4], [3, 4], [3, 7], [2, 7]];"
        "const out = {"
        "  L,"
        "  empty: clipToConvex(L, []),"
        "  point: clipToConvex(L, [[4, 5]]),"
        "  coincident: clipToConvex(L, [[4, 5], [4, 5], [4, 5]]),"
        # Every edge under the 1e-9 test, though no two points are equal.
        "  near: clipToConvex(L, [[4, 5], [4 + 1e-10, 5], [4, 5 + 1e-10]]),"
        "  off: clipToConvex(L, [[20, 20], [30, 20], [30, 30], [20, 30]]),"
        "  covering: clipToConvex(L, [[0, 0], [10, 0], [10, 10], [0, 10]]),"
        "  coveringCw: clipToConvex(L, [[0, 10], [10, 10], [10, 0], [0, 0]]),"
        "  cut: clipToConvex(L, [[0, 0], [4, 0], [4, 10], [0, 10]]),"
        # The same cut with one skipped edge among the applied ones.
        "  cutWithSkipped: clipToConvex(L, [[0, 0], [0, 0], [4, 0], [4, 10], [0, 10]]),"
        "};"
        "console.log(JSON.stringify(out));"
    )
    s0 = got["L"][0]
    nothing = [s0, s0, s0]
    for case in ("empty", "point", "coincident", "near", "off"):
        assert got[case] == nothing, (
            f"{case}: {got[case]} - a clip that applied no edge (or left "
            f"nothing) is the empty band {nothing}, never the subject"
        )
    assert got["covering"] == got["L"], got["covering"]
    assert got["coveringCw"] == got["L"], got["coveringCw"]
    cut = [[2, 3], [4, 3], [4, 4], [3, 4], [3, 7], [2, 7]]
    assert got["cut"] == cut, got["cut"]
    assert got["cutWithSkipped"] == cut, got["cutWithSkipped"]


@needs_node
def test_the_profile_face_is_in_thirds():
    """Hairline to brow, brow to nose base, nose base to chin: three roughly
    equal thirds, and the eye within a few units of halfway down the head.

    The user's catch (increment 18) was "his forehead is nonexistent": the
    fringe came down to -12 and the brow sat at -12, so the top third was
    zero and the nose alone took 14 of the head's 46 units. Pose-free and
    art-free — it reads the builder's data, so any redraw answers to it.
    """
    run = _profile_head_run(1)
    P = run["P"]
    hairline = max(y for _, y in P["fringe"])
    brow = P["brow"][1]
    nose_base = max(y for _, y in P["nose"])
    chin = run["head"]["chin"]
    thirds = [brow - hairline, nose_base - brow, chin - nose_base]
    assert min(thirds) > 0, f"the thirds {thirds} are out of order"
    assert max(thirds) <= 1.35 * min(thirds), (
        f"hairline→brow, brow→nose, nose→chin measure {thirds}: one third "
        "dwarfs another (the old head's forehead measured 0)"
    )
    nose_len = nose_base - min(y for _, y in P["nose"])
    assert nose_len <= (chin - hairline) / 3, (
        f"the nose is {nose_len} units long on a {chin - hairline}-unit face; "
        "a nose longer than the middle third starts above the eyes"
    )
    crown = run["head"]["crown"]
    eye_y = run["head"]["eye"][1]
    assert abs(eye_y - (crown + chin) / 2) <= 4, (
        f"the eye sits at {eye_y} on a head from {crown} to {chin}; an eye is "
        "about halfway down a head, not up in the hairline"
    )


@needs_node
def test_only_a_sideburn_of_hair_shows_in_front_of_the_ear():
    """In front of the ear and below the temple, the cheek is SKIN: the one
    hair allowed there is the sideburn, at most 2 units wide and ending
    above mid-ear.

    The complement of `test_no_hair_shows_below_the_ear`. The old face was a
    rect whose back edge stopped 8 units short of the ear, so a column of
    hair ran from the fringe to the jaw in front of it — "too much hair on
    the left of the ear" (the user's catch, increment 18). Graded by painting
    order over the volumes, both sides; the sideburn is a flat feature and is
    graded on its own numbers.
    """
    for side in (-1, 1):
        run = _profile_head_run(side)
        P, hair = run["P"], run["HUMAN"]["hair"]
        ex, ey, ew, eh = P["ear"]
        # The ear's front edge, facing +x, and the band of cheek in front of
        # it from ear top to ear bottom: in front means up to the nose.
        front = ex + ew
        tufts = []
        for i in range(0, 17):
            px = side * (front + i / 2)
            for j in range(0, eh * 2 + 1):
                py = ey + j / 2
                top = None
                for v in reversed(run["volumes"]):
                    g = v["geom"]
                    if v["kind"] == "circle":
                        hit = math.hypot(px - g[0], py - g[1]) <= g[2]
                    elif v["kind"] == "path":
                        hit = _inside_convex(list(zip(g[0::2], g[1::2])), px, py)
                    else:
                        hit = _inside_round_rect(
                            px, py, g[:4], g[4] if len(g) > 4 else 0, slack=0
                        )
                    if hit:
                        top = v
                        break
                if top is not None and top["fill"] == hair:
                    tufts.append((px, py))
        assert not tufts, (
            f"facing {side:+d}, hair shows on the cheek in front of the ear at "
            f"{len(tufts)} points, e.g. {tufts[:4]}"
        )
        sx, sy, sw, sh = P["sideburn"]
        assert sw <= 2, (
            f"the sideburn is {sw} wide; a taper leaves a line, not a column"
        )
        assert sy + sh <= ey + eh / 2, "the sideburn runs past mid-ear toward the jaw"
        assert abs(sx + sw - front) <= 4, "the sideburn is not in front of the ear"


def _neck_outline() -> list[list[float]]:
    """The skin column `seatedRig` paints between jaw and collar, rig-local."""
    run = _seated_rig_run()
    neck = [
        d for d in run["drawn"]
        if d["host"] == "body" and d["fill"] == run["HUMAN"]["skin"] and d["pts"]
    ]
    assert len(neck) == 1, (
        f"expected the neck as ONE skin path on the body, found {len(neck)}"
    )
    return neck[0]["pts"]


def _torso_outline() -> list[list[float]]:
    """The sweater outline `seatedRig` paints onto `body`, rig-local."""
    run = _seated_rig_run()
    torso = [
        d for d in run["drawn"]
        if d["host"] == "body" and d["fill"] == run["HUMAN"]["sweater"] and d["pts"]
    ]
    assert len(torso) == 1, (
        f"expected the torso as ONE outline on the body, found {len(torso)} "
        "sweater paths — a rounded rect is the slab increment 19 replaced"
    )
    return torso[0]["pts"]


@needs_node
def test_the_torso_is_an_outline_not_a_slab():
    """The torso is a shaped outline — shoulders that fall away from a flat
    neckline, a chest wider than the hips — not a rounded rect.

    The user's brief, again: "natural, without blocks". A rounded slab has
    its full width at its top corners; a person's shoulders slope off the
    neck. Graded as rules, not as today's points: the neckline is narrower
    than the chest, the widest span sits BELOW the neckline, and the hips
    still carry most of that width so the thighs have somewhere to hang
    from (the r18 slab hung them off a point). The three measured budgets —
    top at -72 for the neck, ±24 for the seat — hold too.
    """
    pts = _torso_outline()
    xs = [x for x, _ in pts]
    ys = [y for _, y in pts]
    width = max(xs) - min(xs)
    top = min(ys)
    assert top == -72, f"the torso tops out at {top}, the neck test's -72 moved"
    assert max(abs(x) for x in xs) <= 24, "the torso overran the seat budget"

    neckline = [x for x, y in pts if y == top]
    assert max(neckline) - min(neckline) <= 0.6 * width, (
        f"the neckline spans {max(neckline) - min(neckline)} of {width}: "
        "the shoulders do not fall away, it is a slab"
    )
    for extreme in (min(xs), max(xs)):
        y_at = min(y for x, y in pts if x == extreme)
        assert y_at >= top + 8, (
            f"the torso is widest at y {y_at}, within 8 of the neckline: "
            "square shoulders"
        )
    bottom = max(ys)
    hips = [x for x, y in pts if y == bottom]
    assert max(hips) - min(hips) >= 0.6 * width, (
        "the hips narrowed to a point — the legs hang off nothing"
    )


def _luma(rgb: int) -> float:
    r, g, b = (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@needs_node
def test_the_sweater_ends_in_a_hem():
    """Where the sweater meets the jeans there is a HEM: a band along the
    torso's bottom edge, darker than both garments, so the waist reads as a
    line rather than as one blue-grey mass running from the shoulder into
    the lap (increment 21 — "I don't like how the torso connects to the
    ass"). Sweater `#3f5a70` against jeans `#34495c` is too close in value
    to draw that line by itself.

    Graded as rules on the drawn volumes: a volume on `body` (so it breathes
    with the torso rather than sliding over it) whose bottom IS the torso's
    bottom, that lies inside the torso outline, runs at least 80% of the
    torso's width there, is no taller than two CELLs (a band, not a second
    garment), and is darker than both the sweater and the jeans.
    """
    run = _seated_rig_run()
    human, cell = run["HUMAN"], run["CELL"]
    torso = _torso_outline()
    bottom = max(y for _, y in torso)
    base = [x for x, y in torso if y == bottom]
    base_w = max(base) - min(base)
    hems = []
    for d in run["drawn"]:
        if d["host"] != "body" or d["fill"] in (human["sweater"], human["skin"]):
            continue
        pts = d["pts"] or []
        if not pts or max(y for _, y in pts) != bottom:
            continue
        hems.append(d)
    assert hems, "nothing on the torso sits along its bottom edge: no hem"
    hem = hems[0]
    pts = hem["pts"]
    for px, py in pts:
        assert _inside_convex(torso, px, py), (
            f"the hem pokes out of the torso at {px},{py}"
        )
    at_bottom = [x for x, y in pts if y == bottom]
    assert max(at_bottom) - min(at_bottom) >= 0.8 * base_w, (
        "the hem is a patch, not a band round the waist"
    )
    height = bottom - min(y for _, y in pts)
    assert 0 < height <= 2 * cell, f"the hem is {height} tall: a second garment"
    for name in ("sweater", "jeans"):
        assert _luma(hem["fill"]) < _luma(human[name]), (
            f"the hem is no darker than the {name}: no line at the waist"
        )


@needs_node
def test_the_profile_eye_is_tired():
    """A slight shadow under the eye (the user's ask, increment 19): below
    the eye box, across it, inside the face, and lighter than the mouth's
    shade so it reads as tired rather than bruised. Both mirrors."""
    for side in (-1, 1):
        run = _profile_head_run(side)
        P = run["P"]
        ex0, ey0, ew, eh = P["eye"]
        if side < 0:
            ex0 = -(ex0 + ew)
        white = [f for f in run["features"] if f["kind"] == "ellipse"
                 and f["geom"][:2] == [ex0 + ew / 2, ey0 + eh / 2]]
        assert white, "the eye white moved off `P.eye`"
        order = run["features"].index(white[0])
        below = [f for f in run["features"][:order] if f["kind"] == "ellipse"]
        bags = [f for f in below
                if f["geom"][1] + f["geom"][3] >= ey0 + eh + 2
                and abs(f["geom"][0] - (ex0 + ew / 2)) <= ew / 2]
        assert bags, f"facing {side:+d}: no shadow drawn under (and before) the eye"
        cx, cy, rx, ry = bags[0]["geom"]
        assert cy - ry <= ey0 + eh, "the shadow does not meet the eye — a smudge"
        face = [[side * x, y] for x, y in P["face"]]
        for px, py in ((cx - rx, cy), (cx + rx, cy), (cx, cy + ry)):
            assert _inside_convex(face, px, py), (
                f"facing {side:+d}: the shadow leaves the face at ({px}, {py})"
            )
        mouth = [f for f in run["features"] if f["kind"] == "rect"
                 and f["geom"][1] == P["mouth"][1]]
        assert mouth, "the mouth moved off `P.mouth`"
        # The nose is filled with the skin's own base value.
        nose = [f for f in run["features"] if f["kind"] == "poly"]
        assert nose, "the nose is no longer a poly"
        def lum(c):
            return _relative_luminance(c)

        assert lum(mouth[0]["fill"]) < lum(bags[0]["fill"]) < lum(nose[0]["fill"]), (
            "the under-eye shadow must sit between the mouth's shade and the "
            "skin — at the mouth's value it is a bruise"
        )
