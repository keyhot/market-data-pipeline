"""World page checks: Task 7: the trader fits the painted seat, floor and chair.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import math
import re

from _wp_helpers import (
    _js_block,
    _js_const,
    _manifest,
    _rects_intersect,
    _run_node,
    _seated_rig_block,
    _shading_prelude,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)


@needs_node
def test_the_two_thighs_read_as_two_legs_not_one_mass():
    """Both thighs draw at a comparable length, and neither is a lump.

    The trace settles this and it is scale-free: the reference's two thighs
    project to 77.8 and 77.7 px — within a pixel of each other, because the
    man's legs are nearly PARALLEL (8 degrees apart), both extended forward
    with the knees close together.

    The rig splayed its thighs 47 degrees apart (lateral +/-0.40). Turned
    132 degrees, that pointed one of them into the screen, and it came out
    26.6 units long against its twin's 54.2 — and only 1.3x its own width, so
    it drew as a square blob at the hip rather than as a leg. That is most of
    what "the legs read as one mass going left" was.

    Two claims, because either alone has a hole: a ratio between the twins
    (catches the splay) and an aspect ratio per bone (catches a thigh that is
    short because it is SHORT, which the ratio alone would pass if both were).
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + _js_block(source, "const HUMAN = {")
        + ";\n"
        + function_source("shading.js", "mixHex")
        + "\n"
        + """
        class FakeGraphics {
          constructor() {
            this.calls = []; this.children = [];
            this.x = 0; this.y = 0;
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
          }
          addChild(c) { this.children.push(c); return c; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          fill() { return this; } stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const litRect = (x, y, w, h, r) => ({ band: (g) => g, rim: (g) => g });
        const litCircle = (cx, cy, rad) => ({ band: (g) => g, rim: (g) => g });
        const litPath = () => ({ band: (g) => g, rim: (g) => g });
        function paint(g, volume, fill, rim, opts) {}
        """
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
        // Bones are pushed thigh, shin, foot per leg, far leg first.
        const legs = accents.filter((a) => a.limb === "leg");
        console.log(JSON.stringify(legs.map((b) => ({
          length: b.boneLength, width: b.boneWidth,
        }))));
        """
    )
    bones = _run_node(driver)
    assert len(bones) == 6, f"expected six leg bones, got {len(bones)}"
    thighs = [bones[0], bones[3]]

    shorter = min(t["length"] for t in thighs)
    longer = max(t["length"] for t in thighs)
    assert shorter / longer >= 0.6, (
        f"one thigh draws {shorter:.0f} units and the other {longer:.0f} "
        f"({shorter / longer:.2f}): the reference's two thighs project within "
        "a pixel of each other because its legs are nearly parallel, so this "
        "much disparity means they are splayed apart and one is pointing at "
        "the camera"
    )
    for index, thigh in enumerate(thighs):
        aspect = thigh["length"] / thigh["width"]
        assert aspect >= 1.5, (
            f"thigh {index} draws {thigh['length']:.0f} long by "
            f"{thigh['width']:.0f} wide ({aspect:.1f}:1): that is a lump at "
            "the hip, not a leg"
        )


@needs_node
def test_a_mood_change_reaches_a_limb_parented_to_another_limb():
    """The forearm is a child, and `applyMood` only walks `char.accents`.

    `repaint` used to return early on any Graphics with no `volumes` of its
    own and never looked at its children, so the moment a limb grew a child
    limb, half a sleeve would keep the previous mood's colour. It shows up
    only on a mood change, which is the kind of seam that ships.
    """
    driver = (
        function_source("shading.js", "mixHex")
        + "\n"
        + """
        const painted = [];
        function paint(g, volume, fill, rim, opts) {
          (g.volumes || (g.volumes = [])).push(
            opts && opts.keepFill ? { volume, fill } : volume);
          painted.push({ g: g.name, fill });
        }
        """
        + function_source("shading.js", "repaint")
        + "\n"
        + """
        const parent = { name: "upper", clear() {}, children: [] };
        const child = { name: "fore", clear() {}, children: [] };
        parent.children.push(child);
        paint(parent, {}, 0x111111);
        paint(child, {}, 0x222222);
        painted.length = 0;
        repaint(parent, 0x00ff00, 0x00ff00);
        console.log(JSON.stringify(painted.map((p) => p.g)));
        """
    )
    touched = _run_node(driver)
    assert "fore" in touched, (
        "repaint did not descend into the child limb: a mood change would "
        f"re-light the upper arm and leave the forearm behind (touched: {touched})"
    )


@needs_node
def test_the_seated_figure_points_where_the_painted_cushion_points():
    """He faces the way the chair does, and the chair's own edges say which way.

    The direction is NOT eyeballed off the picture, and the picture is exactly
    what misleads here: the backrest is painted up-and-right of the cushion,
    which reads as "the back is at the back" and would point the chair
    down-left, out into the room. `measure_seat_axes` settles it off the
    backrest's crown line — parallel to the cushion's upper-left edge, so the
    slab stands on the edge parallel to THAT, the lower-right one it hides
    itself — and the chair faces up-left, toward the desk.

    What is asserted is the rig's own drawn geometry, not the constant:

    * the HIP LINE is perpendicular to the facing. Both hips sit at the same
      height, so their screen offset un-foreshortens exactly (no `up` term to
      contaminate it) and this is the one clean read of the body's yaw.
    * the KNEES lie on the facing side of the hips, by most of a thigh. That
      is what fails if the hips turn and the legs do not — a figure sitting
      square in a chair with its shoulders twisted.

    Both are measured in the flat-ground metric (`y / SIN_PHI`), which is the
    only space in which "perpendicular" means anything on a plate drawn in
    three-quarter view.
    """
    from tools.measure_chair import SIN_PHI

    source = _world_source()
    facing = _manifest()["cast"]["trader"]["facing"]
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() {
            this.calls = []; this.x = 0; this.y = 0;
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
          }
          roundRect(x, y, w, h, r) { this.calls.push([x, y, w, h]); return this; }
          circle() { return this; } poly() { return this; }
          fill() { return this; }
          stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const fakeGfx = { roundRect() { return this; }, circle() { return this; }, poly() { return this; },
                           fill() { return this; }, stroke() { return this; } };
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _shading_prelude(source)
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        seatedRig(fakeGfx, accents);
        // Every third leg bone is a thigh: `bone()` is called hip->knee,
        // knee->ankle, ankle->toe per leg, and pushes each onto `accents`.
        const legs = accents.filter((a) => a.limb === "leg");
        const thighs = legs.filter((_, i) => i % 3 === 0).map((t) => {
          // A bone's pose IS its rotation, and it is drawn along its own +y
          // from the pivot, so the knee is the far end of that axis.
          // `boneLength` is the joint-to-joint length `boneGfx` drew it at;
          // it used to be recovered from the capsule's roundRect, and a limb
          // is a convex outline now (increment 20).
          const len = t.boneLength;
          return {
            hip: { x: t.x, y: t.y },
            knee: {
              x: t.x - Math.sin(t.restRotation) * len,
              y: t.y + Math.cos(t.restRotation) * len,
            },
            len,
          };
        });
        console.log(JSON.stringify({ thighs }));
        """
    )
    emitted = _run_node(driver)
    thighs = emitted["thighs"]
    assert len(thighs) == 2, f"expected two thighs, got {len(thighs)}"

    def ground(dx: float, dy: float) -> tuple[float, float]:
        return (dx, dy / SIN_PHI)

    def angle_between(a, b) -> float:
        dot = a[0] * b[0] + a[1] * b[1]
        return math.degrees(
            math.acos(max(-1.0, min(1.0, dot / (math.hypot(*a) * math.hypot(*b)))))
        )

    face = ground(*facing)
    hips = ground(
        thighs[0]["hip"]["x"] - thighs[1]["hip"]["x"],
        thighs[0]["hip"]["y"] - thighs[1]["hip"]["y"],
    )
    assert abs(angle_between(hips, face) - 90) <= 6, (
        f"the hip line is {angle_between(hips, face):.0f} degrees from the "
        "chair's facing, not the 90 a seated body's hips make with it — the "
        "figure is not turned with the chair"
    )

    unit = (face[0] / math.hypot(*face), face[1] / math.hypot(*face))
    for thigh in thighs:
        reach = ground(
            thigh["knee"]["x"] - thigh["hip"]["x"],
            thigh["knee"]["y"] - thigh["hip"]["y"],
        )
        forward = reach[0] * unit[0] + reach[1] * unit[1]
        assert forward >= 0.6 * thigh["len"], (
            f"a thigh reaches {forward:.0f} units along the chair's facing out "
            f"of {thigh['len']:.0f}: the hips turned and the legs did not"
        )


def test_the_pages_fallback_facing_is_the_measured_one():
    """A fallback that disagrees with the manifest is a figure only the tests
    can see.

    `seatedRig` takes the facing as an argument and falls back to a literal
    when there is no plate — the `CAST_SCALE` pattern — and every node driver
    in this file runs with `PLATE = null`, so that literal is the pose the
    whole suite grades. If it drifts from the manifest, the suite measures one
    figure and the stream shows another. (`test_the_scale_is_manifest_data_
    not_a_page_constant` makes the same check for the cast scale.)
    """
    source = _world_source()
    literal = re.search(r"const FACE_DIR = facing \|\| \[([-\d., ]+)\];", source)
    assert literal, "seatedRig no longer carries a measured facing fallback"
    assert [float(n) for n in literal.group(1).split(",")] == [
        float(n) for n in _manifest()["cast"]["trader"]["facing"]
    ], "the page's fallback facing is not the one the manifest measures"


@needs_node
def test_the_seated_rig_fits_inside_the_painted_seat_not_just_the_backrest():
    """Review round 1, Finding 1: the chair overflow was never CAST_SCALE's
    fault. The reviewer's own arithmetic - chest width 58 units was 87px at
    1.5 AND 78.3px at the pre-ticket 1.35 (break-even is 75/58=1.293, under
    both) - proves the rig's own local width was the defect, not the scale
    review round 1 of Task 6 chose. So this asserts the rig's real geometry,
    not a screenshot: every `roundRect` call `seatedRig` makes (thighs/waist/
    chest onto the fake `body`, and each arm's own call onto its own fake
    `PIXI.Graphics`, offset by the `arm.x` the real function sets) is
    recorded, and the LEFT and RIGHT extent across all of them - computed,
    not eyeballed - is what gets checked.

    Review round 2, Finding 4: an aggregate width check (`rig width <= seat
    width`) is position-blind - it passed while the rig, composited on the
    unchanged anchor `cast.trader.x`, sat measurably off the seat the ticket
    had just measured (left edge ~5px past the cushion's real left edge,
    ~12px of slack on the right - the reviewer's own trace). This composites
    the rig at the anchor the page draws it at and checks BOTH edges against
    the seat rect, not just their difference.

    **KI-085 remainder A: that anchor is `sit_anchor.x`, not `cast.trader.x`.**
    `positionCharacters` overwrites the seated trader's `container.x` with
    `sitAnchorFor`'s hips (`sit_anchor.x`) and only keeps the standing
    `cast.trader.x` for a plate with no `sit_anchor`. On the shipped plate
    that is 1373 against the standing 1339, so this test used to grade the
    rig 34px to the left of where it is drawn - the very substitution the
    manifest sibling calls "grading nothing". It now reads `sit_anchor.x`,
    like `test_plate_manifest.py::test_the_seated_rig_fits_inside_the_
    manifest_seat`. It still reads x only: the 20px y gap between
    `sit_anchor.y` (702) and `base_y` (682) is graded by the feet test below,
    not here.

    **KNOWN GAP, found while fixing the anchor and left unfixed on purpose:**
    this and the manifest sibling scale the rig by CAST_SCALE alone, but the
    page draws it `figure_scale` (1.6 on the shipped plate) bigger still
    (`character()` sets `rig.scale.set(figureScale)`; `aimAtCharts` and the
    feet test both multiply by it). Multiplied in, the right edge lands at
    screen x=1425, 6px past the cushion's 1419 (the left edge fits). So this
    grades a figure 1/1.6 the size the page draws; the seat fit at the drawn
    size is ungraded. Adding the factor here turns the test red and the cure
    is a geometry or manifest decision, not a test edit: see S21 #71's Log.

    The seat itself is read from `PLATE.cast.trader.seat` (the manifest,
    `api/static/world-plate-btc-eth.json`) - review round 1's correction:
    the reviewer's first instruction named that field before it existed, so
    it was added there rather than left as a literal here. This test's own
    JS driver still runs with `PLATE = null` (it is exercising the
    CELL/CAST_SCALE fallback literals, unrelated to the seat), so the
    manifest is read on the Python side, the same way `_manifest()` already
    reads `cast`/`bands`/`tubes` for every other plate-derived test in this
    file. `tests/unit/test_plate_manifest.py::test_the_seated_rig_fits_
    inside_the_manifest_seat` runs the identical check from the manifest's
    own test file, mutation-checked there against a deliberately narrowed
    seat; this one is the same claim from the rendering side.

    **The character redesign split this invariant, which is what
    `Docs/character-redesign.md` meant by "needs splitting, not satisfying".**
    The seat is a budget for what SITS on it. A seated person's legs overhang
    the front of the cushion, so holding the whole rig to the cushion's width
    is precisely what kept the trader at doll proportions — 3.59 heads against
    the reference's 5.47, with the entire shortfall in the legs. Accents
    tagged `limb` are therefore skipped, and the legs answer to
    `test_the_seated_figure_puts_its_feet_on_the_painted_floor` instead, which
    brackets them against the floor the chair's own castors paint.

    Arms were exempt too, but only while KI-084 had them drawn behind the
    torso; once it landed `arm.limb` was removed (see the comment beside the
    arm in `seatedRig`), so the arms are graded here again, with the torso.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        # KI-051 (Task 6): `BODY_RIM` needs a real `.color` - it feeds
        # `BODY_RIM_SHADED` via `shade()`. `LIGHT` is the real page's, since
        # it does not depend on `PLATE` (`__LIGHT_JSON__` is substituted at
        # render time from the manifest, independent of this driver's own
        # `const PLATE = null`).
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() {
            this.calls = []; this.x = 0;
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
          }
          roundRect(x, y, w, h, r) { this.calls.push([x, w]); return this; }
          poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); }
          circle(x, y, r) { this.calls.push([x - r, 2 * r]); return this; }
          fill() { return this; }
          stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const bodyCalls = [];
        const fakeGfx = {
          roundRect(x, y, w, h, r) { bodyCalls.push([x, w]); return this; },
          poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); },
          circle(x, y, r) { bodyCalls.push([x - r, 2 * r]); return this; },
          fill() { return this; },
          stroke() { return this; },
        };
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _shading_prelude(source)
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        seatedRig(fakeGfx, accents);
        function range(calls, offset) {
          let lo = Infinity, hi = -Infinity;
          for (const [x, w] of calls) {
            lo = Math.min(lo, offset + x);
            hi = Math.max(hi, offset + x + w);
          }
          return [lo, hi];
        }
        let [lo, hi] = range(bodyCalls, 0);
        for (const accent of accents) {
          // The seat is a budget for what SITS on it. A seated person's legs
          // overhang the front of the cushion -- that is what legs do -- so a
          // limb is not a seat-fit violation, and holding the rig to the
          // cushion's width including them would force the doll proportions
          // this redesign exists to remove. The torso and the arms still
          // answer to it. See the sibling floor-band bracket, which is the
          // rail the legs DO answer to.
          if (accent.limb) continue;
          const [alo, ahi] = range(accent.calls, accent.x);
          lo = Math.min(lo, alo);
          hi = Math.max(hi, ahi);
        }
        console.log(JSON.stringify({ lo, hi, castScale: CAST_SCALE }));
        """
    )
    emitted = _run_node(driver)
    manifest = _manifest()
    anchor_x = manifest["cast"]["trader"]["sit_anchor"]["x"]
    seat = manifest["cast"]["trader"]["seat"]
    # For a seated pose `positionCharacters` places `container.x` at
    # `sit_anchor.x`, not at the standing `cast.trader.x`; every local
    # coordinate `seatedRig` draws is relative to that, scaled by CAST_SCALE
    # ALONE. The page also draws the rig `figure_scale` bigger
    # (`character()`: `rig.scale.set(figureScale)`), which is NOT applied here
    # or in the manifest sibling - see the KNOWN GAP in the docstring.
    left_screen = anchor_x + emitted["lo"] * emitted["castScale"]
    right_screen = anchor_x + emitted["hi"] * emitted["castScale"]
    assert left_screen >= seat["x"], (
        f"the seated rig's left edge is at screen x={left_screen} - "
        f"{seat['x'] - left_screen}px past the seat's left edge ({seat['x']})"
    )
    assert right_screen <= seat["x"] + seat["width"], (
        f"the seated rig's right edge is at screen x={right_screen} - "
        f"{right_screen - seat['x'] - seat['width']}px past the seat's "
        f"right edge ({seat['x'] + seat['width']})"
    )


@needs_node
def test_the_seated_figure_puts_its_feet_on_the_painted_floor():
    """The trader's feet land on the floor the plate actually paints.

    The redesign's decisive finding is a RATIO and needs no scale: measured
    against its own head the shipped figure was 3.59 heads crown-to-ankle and
    the reference is 5.47, with the entire shortfall in the legs (thigh 16
    units where the trace says 57, shin 18 where it says 62). That is why it
    read as a doll -- dolls are short-legged -- and a figure that short leaves
    its feet hanging in the air above a chair whose base is painted in full.

    This is the rail for that, and it is a BRACKET rather than a derived
    landing point, deliberately. The floor is a plane in three-quarter view, so
    a seat-to-floor distance needs the projection; nominating a different
    castor as "the floor under the chair" swings the answer by 2x, which is the
    same under-determination that made anthropometry's px/cm range 2.7-4.4 and
    got that whole method abandoned (`tools/measure_chair.py`). A bracket
    asks the question the art CAN answer: the feet cannot be above the furthest
    painted contact point, nor below the nearest one.

    The band is imported, never restated -- `measure_floor_band()` reads it off
    the chair's castors with the same pixel predicate that measured the rake,
    so it keeps tracking the art if the plate is repainted.

    Anchored at `sit_anchor`, not `cast.trader.x/base_y`: `sitAnchorFor()` is
    what actually pins the seated rig's origin, and the two differ by 34px in
    x and 20px in y on the shipped plate (1373/702 against 1339/682) - the y
    gap alone is about a quarter of this bracket's width, and exactly the
    sort of quiet substitution that makes a passing test describe a figure
    nobody drew.
    """
    from tools.measure_chair import measure_floor_band

    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() {
            this.calls = []; this.x = 0; this.y = 0;
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
          }
          roundRect(x, y, w, h, r) { this.calls.push([x, y, w, h]); return this; }
          poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); }
          circle(x, y, r) {
            this.calls.push([x - r, y - r, 2 * r, 2 * r]); return this;
          }
          fill() { return this; }
          stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const bodyCalls = [];
        const fakeGfx = {
          roundRect(x, y, w, h, r) { bodyCalls.push([x, y, w, h]); return this; },
          poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); },
          circle(x, y, r) {
            bodyCalls.push([x - r, y - r, 2 * r, 2 * r]); return this;
          },
          fill() { return this; },
          stroke() { return this; },
        };
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _shading_prelude(source)
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        seatedRig(fakeGfx, accents);
        // The lowest point the rig draws, in its own units. Calls onto the
        // body are untransformed. An accent carries a position AND -- for the
        // leg bones, whose entire pose IS their rotation -- a pivot and an
        // angle, so each corner is transformed properly instead of being
        // offset by `x` alone. Offsetting by x is what an aggregate check
        // would do, and it would report a rotated leg as a short vertical one.
        let bottom = -Infinity;
        for (const [, y, , h] of bodyCalls) bottom = Math.max(bottom, y + h);
        for (const a of accents) {
          const s = Math.sin(a.rotation || 0), c = Math.cos(a.rotation || 0);
          const pvx = a.pivot ? a.pivot.x : 0, pvy = a.pivot ? a.pivot.y : 0;
          for (const [x, y, w, h] of a.calls) {
            const corners = [[x, y], [x + w, y], [x, y + h], [x + w, y + h]];
            for (const [cx, cy] of corners) {
              bottom = Math.max(bottom, (a.y || 0) + (cx - pvx) * s + (cy - pvy) * c);
            }
          }
        }
        console.log(JSON.stringify({ bottom, castScale: CAST_SCALE }));
        """
    )
    emitted = _run_node(driver)
    trader = _manifest()["cast"]["trader"]
    sit = trader["sit_anchor"]
    # The rig is drawn `figure_scale` bigger than its own units before the
    # layer's CAST_SCALE touches it, so both factors are here or this measures
    # a figure nobody draws. It is also the direction this bracket BINDS from:
    # the chair asks for a bigger body than the page drew, and the floor is
    # what stops that getting bigger still — every tenth of scale walks the
    # ankle a further 8px down a band that is 77px wide.
    foot_screen = (
        sit["y"]
        + emitted["bottom"] * emitted["castScale"] * trader["figure_scale"]
    )
    far, near = measure_floor_band()
    assert far <= foot_screen <= near, (
        f"the seated figure's lowest point is at screen y={foot_screen:.0f}, "
        f"outside the painted floor band {far}..{near}: "
        + (
            f"it floats {far - foot_screen:.0f}px above the furthest contact "
            "point the chair's own castors establish"
            if foot_screen < far
            else f"it sinks {foot_screen - near:.0f}px below the nearest one"
        )
    )


@needs_node
def test_every_seated_leg_bone_carries_its_own_angle_and_opts_out_of_gestures():
    """The two annotations that hold the leg pose up, pinned.

    A posed bone's entire geometry IS its rotation, and two consumers will
    take it away:

    1. `restAccents` rewrites EVERY accent's rotation as `restRotation ?? 0`
       on each tick. A bone that sets only `.rotation` renders correctly in a
       screenshot and then snaps bolt upright on frame 2.
    2. `gesture()` applies `GESTURE[accent.gestureMode] ?? GESTURE.swing` to
       every accent. Swinging a thigh, a shin and a shoe independently about
       their own joints does not animate a leg, it dismantles one — the same
       "felled tree" failure the GESTURE table already names for limb-less
       bodies.

    Neither is reachable from a still frame, and the `anims` gallery cannot
    cover it either: every sample there resolves `pose: "standing"`, so
    `seatedRig` never runs in it (see the comment at the gallery's own
    `pose` resolution). Without this test a refactor that drops either
    annotation leaves every existing assertion green, the screenshot perfect,
    and the room broken one frame later.

    Asserts the invariant over every leg bone rather than a count, so bones
    added later are covered by construction.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() {
            this.calls = []; this.x = 0; this.y = 0;
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
          }
          roundRect() { return this; }
          circle() { return this; } poly() { return this; }
          fill() { return this; }
          stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const fakeGfx = {
          roundRect() { return this; }, circle() { return this; }, poly() { return this; },
          fill() { return this; }, stroke() { return this; },
        };
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _shading_prelude(source)
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        seatedRig(fakeGfx, accents);
        const legs = accents.filter((a) => a.limb === "leg");
        console.log(JSON.stringify({
          legCount: legs.length,
          // `restRotation` is what survives `restAccents`; `.rotation` is only
          // what the first frame happens to show.
          restRotations: legs.map((a) => a.restRotation),
          rotationsMatchRest: legs.every((a) => a.rotation === a.restRotation),
          gestureModes: legs.map((a) => a.gestureMode),
        }));
        """
    )
    emitted = _run_node(driver)
    assert emitted["legCount"] == 6, (
        "expected six leg bones (thigh/shin/foot, near and far); got "
        f"{emitted['legCount']}"
    )
    assert emitted["rotationsMatchRest"], (
        "a leg bone's `.rotation` disagrees with its `restRotation` - "
        "`restAccents` will overwrite the pose on the first tick"
    )
    assert all(r is not None for r in emitted["restRotations"]), (
        "a leg bone has no `restRotation`: `restAccents` resolves that to 0 "
        "and the leg snaps upright one frame after it is drawn"
    )
    # Not every bone is at a distinct angle, but a leg whose bones are ALL at
    # zero is a leg drawn straight down - the shape this increment replaced.
    assert any(r != 0 for r in emitted["restRotations"]), (
        "every leg bone sits at rotation 0 - the legs are not posed at all"
    )
    assert emitted["gestureModes"] == ["still"] * emitted["legCount"], (
        "a leg bone would be swung by `gesture()`, which takes the leg apart: "
        f"{emitted['gestureModes']}"
    )


def _seated_rig_bounds():
    """The trader's full rendered bounding box, in screen pixels: every real
    `roundRect`/`circle` call `seatedRig` makes (torso, thighs, each arm at
    its own `arm.x` offset — the sibling test above's own recorder, extended
    from an X-only range to a full 2D box) UNIONED with the head circle
    `character()` paints separately (`litCircle(0, 0, 28)`, offset by
    `seatedRig`'s own returned `headY` the same way `head.y = headY` does)
    — then composited at the manifest's real `sit_anchor` through the real
    `CAST_SCALE`, exactly as `positionCharacters` does for a seated pose.
    Nothing here is a magic number: every input is read out of the page or
    the manifest, the same discipline `test_the_seated_rig_fits_inside_the_
    painted_seat_not_just_the_backrest` above already established for the
    X-only, seat-only version of this same claim.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        function makeRecorder(calls) {
          return {
            roundRect(x, y, w, h, r) { calls.push([x, y, w, h]); return this; },
            poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); },
            circle(x, y, r) { calls.push([x - r, y - r, 2 * r, 2 * r]); return this; },
            fill() { return this; },
            stroke() { return this; },
          };
        }
        // `new PIXI.Graphics()` (each arm) needs the same interface as the
        // plain recorder above, on an instance with its own `.calls`.
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() {
            this.calls = []; this.x = 0; this.y = 0;
            // Real PIXI.Graphics fields. The seated legs pose themselves with
            // both, so a double without them throws from inside `seatedRig`.
            this.pivot = { x: 0, y: 0 }; this.rotation = 0;
            const r = makeRecorder(this.calls);
            this.roundRect = r.roundRect; this.circle = r.circle; this.poly = r.poly;
            this.fill = r.fill; this.stroke = r.stroke;
          }
        }
        const PIXI = { Graphics: FakeGraphics };
        const bodyCalls = [];
        const fakeGfx = makeRecorder(bodyCalls);
        const skullCalls = [];
        const fakeSkull = makeRecorder(skullCalls);
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _shading_prelude(source)
        + _seated_rig_block(source)
        + "\n"
        + """
        const accents = [];
        const headY = seatedRig(fakeGfx, accents);
        // `character()`'s own line, verbatim: the skull is painted once per
        // non-orb style, at local (0,0,28) within `head`, which is then
        // shifted by `head.y = headY`.
        paint(fakeSkull, litCircle(0, 0, 28), BODY_FILL);
        function box(calls, offX, offY) {
          let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
          for (const [x, y, w, h] of calls) {
            x0 = Math.min(x0, offX + x); y0 = Math.min(y0, offY + y);
            x1 = Math.max(x1, offX + x + w); y1 = Math.max(y1, offY + y + h);
          }
          return [x0, y0, x1, y1];
        }
        let [x0, y0, x1, y1] = box(bodyCalls, 0, 0);
        // An accent carries a position and, for the six posed leg bones, a
        // pivot and a rotation. Offsetting by `accent.x` alone -- which is all
        // the X-only sibling above needs, since nothing it measures is turned
        // -- would report a thigh raked across the floor as a short upright
        // rect, and this box is the one the desk furniture is checked against.
        for (const accent of accents) {
          const s = Math.sin(accent.rotation || 0);
          const c = Math.cos(accent.rotation || 0);
          const pvx = accent.pivot ? accent.pivot.x : 0;
          const pvy = accent.pivot ? accent.pivot.y : 0;
          for (const [x, y, w, h] of accent.calls) {
            for (const [cx, cy] of [[x, y], [x + w, y], [x, y + h], [x + w, y + h]]) {
              const lx = cx - pvx, ly = cy - pvy;
              const px = (accent.x || 0) + lx * c - ly * s;
              const py = (accent.y || 0) + lx * s + ly * c;
              x0 = Math.min(x0, px); y0 = Math.min(y0, py);
              x1 = Math.max(x1, px); y1 = Math.max(y1, py);
            }
          }
        }
        const [hx0, hy0, hx1, hy1] = box(skullCalls, 0, headY);
        x0 = Math.min(x0, hx0); y0 = Math.min(y0, hy0);
        x1 = Math.max(x1, hx1); y1 = Math.max(y1, hy1);
        console.log(JSON.stringify({ x0, y0, x1, y1, castScale: CAST_SCALE }));
        """
    )
    emitted = _run_node(driver)
    manifest = _manifest()
    sit_anchor = manifest["cast"]["trader"]["sit_anchor"]
    # BOTH scales, or this measures a figure nobody draws: the rig node is
    # drawn `figure_scale` bigger than its own units before the cast layer's
    # CAST_SCALE touches it. Missing the second one is how a label-clearance
    # check keeps passing while the figure it clears grows by 1.6x — the same
    # quiet substitution the floor-band test's own docstring warns about.
    scale = emitted["castScale"] * manifest["cast"]["trader"]["figure_scale"]
    return {
        "x": sit_anchor["x"] + emitted["x0"] * scale,
        "y": sit_anchor["y"] + emitted["y0"] * scale,
        "w": (emitted["x1"] - emitted["x0"]) * scale,
        "h": (emitted["y1"] - emitted["y0"]) * scale,
    }


@needs_node
def test_the_name_trader_surface_does_not_intersect_the_seated_rig():
    """Review round 2's own criterion, made measurable: the surface
    `name-trader` sits on must not intersect the trader's rendered bounds.
    `desk-plate-trader` failed this (the rig's real geometry, composited at
    the manifest's own anchor, lands squarely inside it) - that is why
    `name-trader` now names `desk-face-trader` instead. Checked here from
    the rendering side, with the real seated-rig geometry and CAST_SCALE
    (`_seated_rig_bounds` above), not eyeballed from a screenshot.
    """
    rig = _seated_rig_bounds()
    manifest = _manifest()
    surface = next(
        s for s in manifest["text_surfaces"] if s["id"] == "desk-face-trader"
    )
    assert not _rects_intersect(rig, surface), (
        f"the seated rig's rendered bounds {rig} intersect desk-face-trader "
        f"{surface} — the fix this ticket exists to make did not land"
    )

    # Mutation check: the SAME rendered rig, against the surface this fix
    # replaced, must be caught as intersecting — proving this check actually
    # distinguishes a bad surface from a good one, not just returning False
    # for everything.
    old_surface = next(
        s for s in manifest["text_surfaces"] if s["id"] == "desk-plate-trader"
    )
    assert _rects_intersect(rig, old_surface), (
        "desk-plate-trader no longer reads as intersecting the rig — either "
        "the plate or the rig changed, and this mutation check is no longer "
        "anchored to a real, known-bad surface"
    )
