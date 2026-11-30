"""World page checks: The MODEL: the machine's body and its box head (increments 11 and
13).

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import re

import pytest
from _wp_helpers import (
    CELL_U,
    _js_block,
    _js_const,
    _manifest,
    _rects_intersect,
    _run_node,
    _without_comments,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)

# --- The MODEL: increment 11, the machine stops being a cluster of candles --
#
# The trader's ten increments all landed on `seatedRig`. This is the other
# half of the same user ask (2026-09-11): *"the model needs to be a robot"*,
# decided the same day as **a plated machine: panelled chassis, visible
# joints, antenna, glowing eyes — no candle glyphs**. That decision overrides
# the reference art, which builds the robot out of teal candlesticks.
#
# `BODIES.bars` is the body every frame of the stream has drawn for MODEL
# (`CAST.MODEL`). Unlike the trader's rig it is a plain function in a plain
# registry, so it runs in node exactly as the page defines it — which is why
# the body comes before the head: it can be GRADED, where the skull fork in
# `character()` is only reachable through the page.


def _machine_body_driver(source: str, run: bool = True) -> str:
    """`BODIES.bars` executed, with every volume and every accent recorded.

    The same shape as `_rig_bone_driver` pointed at the other half of the
    cast: `paint`/`litRect`/`litCircle` are stubs that record rather than
    draw, and `snap` is the page's own, so a volume reports both what the
    call site authored (`at`) and where the CELL grid actually puts it
    (`snapped`). Increment 10 is why both are kept — a separation authored
    3.9 units from its neighbour snaps onto it, and only the snapped rect
    says so.

    The accents come back carrying the fields the animation layer reads off
    them (`gestureMode`, `restRotation`, `shadeFactor`), because for a
    limb-less body those fields ARE the design: a chassis with nothing on
    `accents` is inert, and `gesture()` would have nothing to move.
    """
    return (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + _js_block(source, "const MACHINE = {")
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
            this.scale = { set() {} };
          }
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          fill() { return this; } stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        const drawn = [];
        const litRect = (x, y, w, h, r) => ({
          shape: "rect", at: [x, y, w, h], snapped: [snap(x), snap(y), w, h],
          // Alongside `at`/`snapped` rather than inside them: both are unpacked
          // positionally throughout this file, so a fifth element would
          // re-point every `x, y, w, h = ...` in it. Gradeable because the
          // corner is what domes a hand's finger end over.
          radius: r === undefined ? 0 : r,
          band: (g) => g, rim: (g) => g });
        const litCircle = (cx, cy, rad) => ({
          shape: "circle", at: [cx - rad, cy - rad, 2 * rad, 2 * rad],
          snapped: [snap(cx) - rad, snap(cy) - rad, 2 * rad, 2 * rad],
          band: (g) => g, rim: (g) => g });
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
            snapped: volume.snapped, fill, opts: opts || {},
            points: volume.points || null,
          });
        }
        """  # noqa: E501
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_block(source, "const BODIES = {")
        + ";\n"
        + ("\n" if not run else """
        const accents = [];
        const trunk = new FakeGraphics();
        const headY = BODIES.bars(trunk, accents);
        const limbs = accents.map((g, order) => ({
          gid: g.gid, order, x: g.x, y: g.y,
          // Rest is not zero, and `gesture` falls back to `swing` for an
          // untagged accent, so both are reported as the page RESOLVES them
          // rather than as the page happens to spell them.
          restRotation: g.restRotation ?? 0,
          gestureMode: g.gestureMode ?? "swing",
          shadeFactor: g.shadeFactor ?? 1,
        }));
        console.log(JSON.stringify({
          trunkGid: trunk.gid, headY, limbs, drawn, MACHINE, BODY_FILL,
        }));
        """)
    )


def _touching(a: list, b: list) -> bool:
    """Do two snapped rects share any area, or any edge?

    Abutting counts: two plates flush against each other render as one mass.
    A GAP does not — that is the picket fence.
    """
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax <= bx + bw and bx <= ax + aw and ay <= by + bh and by <= ay + ah


def _inside(inner: list, outer: list) -> bool:
    """Is `inner` wholly within `outer`? Both are snapped `x, y, w, h`."""
    ix, iy, iw, ih = inner
    ox, oy, ow, oh = outer
    return (
        ix >= ox - 1e-9
        and iy >= oy - 1e-9
        and ix + iw <= ox + ow + 1e-9
        and iy + ih <= oy + oh + 1e-9
    )


def _components(rects: list) -> list:
    """The rects grouped into connected masses, by `_touching`."""
    groups: list[list[int]] = []
    for i in range(len(rects)):
        joined = [g for g in groups if any(_touching(rects[i], rects[j]) for j in g)]
        merged = [i]
        for group in joined:
            merged.extend(group)
            groups.remove(group)
        groups.append(merged)
    return groups


@needs_node
def test_the_machine_is_one_connected_chassis_not_a_cluster_of_bars():
    """The MODEL's body is a single mass, not five free-standing columns.

    Shipped, `BODIES.bars` paints five candlestick rects 18 units apart with
    6 units of clear room between them, plus a stem. At 1:1 that reads as a
    lollipop over a picket fence — a head on a stick above a row of bars that
    touch neither each other nor it. No amount of shading fixes a silhouette
    that is not connected.

    The rule is connectivity of the SNAPPED rects, not a count of volumes or
    a list of part names: a chassis can be authored out of any number of
    plates, and what makes it one machine is that every plate meets another.
    That is pose-independent, and it is what the defect actually is. Abutting
    counts — two plates flush against each other render as one mass — so this
    fails only on a real gap.
    """
    emitted = _run_node(_machine_body_driver(_world_source()))
    trunk = [
        d["snapped"] for d in emitted["drawn"] if d["gid"] == emitted["trunkGid"]
    ]
    assert len(trunk) >= 4, (
        f"the machine's body paints {len(trunk)} volumes on its trunk; a "
        "chassis with a pelvis and two legs is at least four"
    )
    groups = _components(trunk)
    assert len(groups) == 1, (
        f"the machine's trunk falls into {len(groups)} disconnected masses "
        f"{[sorted(g) for g in groups]} — a body whose parts do not touch is "
        "the candle cluster this increment replaces, not a machine"
    )


@needs_node
def test_the_machines_arms_hang_from_shoulders_and_swing():
    """Two arms on `accents`, swinging from a joint near the top of the body.

    This is the constraint that can invalidate the whole redesign, and it is
    not a matter of looks. `gesture()` only ever moves what is on `accents`;
    the candle cluster put five bars there and let the ripple BE the gesture
    (`gestureMode: "pump"`). A plated chassis has no ripple, so if nothing
    replaces those five entries the robot goes inert for every one of `ANIM`'s
    animations — the exact failure the redesign's "detail vs. animation"
    constraint exists to prevent.

    So the arms are the gesture, and they have to be real arms: hung from the
    top of the body rather than rooted at its feet (`GESTURE.swing` rotates an
    accent about its own origin — a bar rooted at the floor swings like a
    felled tree, which is why the cluster pumped instead), mirrored, and not
    dead-symmetrical.
    """
    emitted = _run_node(_machine_body_driver(_world_source()))
    limbs = emitted["limbs"]
    assert len(limbs) == 2, (
        f"the machine puts {len(limbs)} accents on the gesture layer; a "
        "plated robot gestures with two arms"
    )
    trunk = [
        d["snapped"] for d in emitted["drawn"] if d["gid"] == emitted["trunkGid"]
    ]
    top = min(r[1] for r in trunk)
    bottom = max(r[1] + r[3] for r in trunk)
    shoulder_floor = top + (bottom - top) / 2

    for limb in limbs:
        assert limb["gestureMode"] == "swing", (
            f"arm {limb['order']} gestures by {limb['gestureMode']!r}. What "
            "hangs from a joint swings; pump and shift are for bodies that "
            "have no joint to hang from"
        )
        assert limb["y"] < shoulder_floor, (
            f"arm {limb['order']} pivots at y {limb['y']:.0f}, in the lower "
            f"half of a body spanning {top:.0f}..{bottom:.0f}. An accent "
            "rotates about its own origin, so an arm rooted low swings the "
            "whole limb like a felled tree"
        )
        assert limb["shadeFactor"] > 1, (
            f"arm {limb['order']} is painted at the chassis's own value, so a "
            "resting robot reads as one slab and its arms appear only "
            "mid-animation"
        )
        assert any(d["gid"] == limb["gid"] for d in emitted["drawn"]), (
            f"arm {limb['order']} is on the gesture layer with nothing "
            "painted into it"
        )

    left, right = sorted(limbs, key=lambda limb: limb["x"])
    assert left["x"] < 0 < right["x"], (
        f"both arms hang on the same side of the body ({left['x']}, "
        f"{right['x']})"
    )
    assert abs(abs(left["x"]) - abs(right["x"])) < 1e-9, (
        "the shoulders are not mirrored, which reads as a body wearing one "
        "arm further out than the other"
    )
    assert left["restRotation"] != right["restRotation"], (
        "both arms rest at the same angle. Dead-symmetrical limbs read as a "
        "mannequin, and the asymmetry costs two numbers"
    )


@needs_node
def test_the_machines_plates_are_divided_by_cuts_that_keep_their_own_colour():
    """"Visible joints" and "panelled chassis" are CUTS, never small volumes.

    The joint cap is the standing precedent, and it is why this is a rule
    rather than a preference: `paint` lays three banded insets into every
    volume, and on a small shape those come out as a dark ring round a pale
    core — a bolt. Four finger volumes would have repeated it eight times per
    figure (increment 10), and a robot authored as a stack of little plates
    and pins would repeat it everywhere. One slab with the divisions cut into
    it keeps the bands reading as shading.

    A cut is `{ keepFill, matte }` for the reason `shod` and the hand's
    creases are: `shade` mixes an absolute 0.3 toward `LIGHT.warmth` on the
    lit rung, and a seam lifted toward the lamp reads as a scratch ON the
    plate rather than a gap BETWEEN two.

    And the complement, which is the one place the machine parts company with
    the trader: **the chassis itself stays on the mood fill.** A human cannot
    be recoloured and so stopped carrying mood in his body (increment 8), but
    a machine can, and the MODEL's mood is the live one — `react()` moods it
    from real model events, where `draw()` re-pins the trader to `idle` every
    update. So only the cuts are authored; every plate takes `BODY_FILL` and
    lets `repaint` carry the mood onto it.
    """
    emitted = _run_node(_machine_body_driver(_world_source()))
    seam_fill = emitted["MACHINE"]["seam"]
    cuts = [d for d in emitted["drawn"] if d["fill"] == seam_fill]
    plates = [d for d in emitted["drawn"] if d["fill"] != seam_fill]

    assert len(cuts) >= 4, (
        f"the machine cuts {len(cuts)} seams into itself. A panelled chassis "
        "plus a visible joint on each arm is at least four"
    )
    by_gid: dict[int, int] = {}
    for cut in cuts:
        by_gid[cut["gid"]] = by_gid.get(cut["gid"], 0) + 1
    assert emitted["trunkGid"] in by_gid, (
        "every seam is on a limb and none on the chassis, which is the volume "
        "the word 'panelled' is about"
    )
    for limb in emitted["limbs"]:
        assert by_gid.get(limb["gid"]), (
            f"arm {limb['order']} carries no joint cut, so it reads as one "
            "smooth tube — the mitten, one limb up"
        )

    for plate in plates:
        assert plate["fill"] == emitted["BODY_FILL"], (
            "a plate is painted in an authored colour. The machine's mood IS "
            "its body colour and that mood is live, so a plate takes "
            "BODY_FILL and lets `repaint` carry the mood onto it"
        )
        assert not plate["opts"].get("keepFill"), (
            "a plate is `keepFill`, which pins it to one colour for the life "
            "of the stream and takes its rim away. That is the TRADER's rule "
            "— a person is not outlined and cannot be recoloured — and a "
            "machine is neither"
        )

    for cut in cuts:
        assert cut["opts"].get("keepFill") and cut["opts"].get("matte"), (
            f"a seam at {cut['at']} is not `{{ keepFill, matte }}`: without "
            "keepFill it takes the mood and is outlined, and without matte "
            "its lit rung is mixed 0.3 toward the lamp's hue, which reads as "
            "a scratch on the plate instead of a gap between two"
        )
        host = next(
            (
                p
                for p in plates
                if p["gid"] == cut["gid"] and _inside(cut["snapped"], p["snapped"])
            ),
            None,
        )
        assert host, (
            f"a seam at {cut['snapped']} is not contained in any plate on its "
            "own Graphics: it is cut out of thin air rather than out of "
            "something"
        )
        cut_w, cut_h = cut["snapped"][2], cut["snapped"][3]
        host_w, host_h = host["snapped"][2], host["snapped"][3]
        assert min(cut_w, cut_h) < min(host_w, host_h), (
            f"a seam is {cut_w:.0f}x{cut_h:.0f} inside a "
            f"{host_w:.0f}x{host_h:.0f} plate. A seam is a LINE across a "
            "plate; one as thick as its host is a second plate wearing a "
            "seam's colour"
        )
        for axis, along in ((0, "across"), (1, "down")):
            offset = cut["at"][axis] - host["at"][axis]
            assert offset % CELL_U == pytest.approx(0, abs=1e-6), (
                f"a seam sits {offset:.2f} units {along} its plate, which is "
                f"not a whole {CELL_U}-unit CELL. `litRect` snaps both "
                "coordinates, so only a whole cell survives — an offset that "
                "happens to round correctly at this pose collapses two seams "
                "into one at the next, and nothing in the drawn output says so"
            )


# --- The MODEL's head (increment 13) ---------------------------------------
#
# The body went first because it could be graded and the head could not: the
# skull was built inline in `character()`. The box head is a builder in a
# style-keyed registry (`MACHINE_HEADS`, the shape of `BODIES`) precisely so it
# runs in node here, and its geometry lives in `MACHINE.head`, which both
# preludes already carry.
#
# The hazard the head was deferred over is WIRING, not looks: `machineFace`'s
# visor and `machineEyes` are separate Graphics authored against a 56-unit
# circle and added after the skull. A head of a different shape mis-registers
# them silently — nothing errors, the eyes just sit on the side of the box.


def _machine_head_driver(source: str) -> str:
    """The box head built, and the machine face swept over every mood.

    `machineFace` is run for valence -1..1 and arousal 0..1 — arousal 0 is
    also what a blink passes to `machineEyes` — with recorder doubles for the
    feature Graphics, so every rect and every mouth vertex the face can ever
    draw comes back in head-local units alongside the head's own volumes.
    """
    return (
        _machine_body_driver(source, run=False)
        + function_source("character.js", "lightenTint") + "\n"
        + function_source("character.js", "machineFace") + "\n"
        + function_source("character.js", "machineEyes") + "\n"
        + function_source("cast.js", "boxHead") + "\n"
        + _js_block(source, "const MACHINE_HEADS = {") + ";\n"
        + """
        function recorder() {
          const calls = [];
          return {
            calls,
            clear() { calls.length = 0; return this; },
            roundRect(x, y, w, h) { calls.push({ box: [x, y, w, h] }); return this; },
            poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); },
            moveTo(x, y) { calls.push({ pt: [x, y] }); return this; },
            lineTo(x, y) { calls.push({ pt: [x, y] }); return this; },
            fill() { return this; },
            stroke(s) { calls.push({ stroke: s.width }); return this; },
          };
        }
        const skull = new FakeGraphics();
        const beacon = recorder();
        const crown = MACHINE_HEADS.bars(skull, beacon);
        const features = [];
        function collect(g, part) {
          const width = (g.calls.find((c) => c.stroke) || { stroke: 0 }).stroke;
          for (const c of g.calls) {
            if (c.box) features.push({ part, box: c.box });
            if (c.pt) features.push({ part, box: [
              c.pt[0] - width / 2, c.pt[1] - width / 2, width, width] });
          }
        }
        for (const valence of [-1, -0.5, 0, 0.5, 1]) {
          for (const arousal of [0, 0.25, 0.5, 0.75, 1]) {
            const char = { style: "bars" };
            for (const k of ["visor", "eyeL", "eyeR", "mouth", "browL", "browR"]) {
              char[k] = recorder();
            }
            machineFace(char, valence, arousal, 0x4db6ac);
            for (const k of ["visor", "eyeL", "eyeR", "mouth", "browL", "browR"]) {
              collect(char[k], k);
            }
            machineEyes(char, 0);
            collect(char.eyeL, "eyeL"); collect(char.eyeR, "eyeR");
          }
        }
        const trunk = new FakeGraphics();
        BODIES.bars(trunk, []);
        console.log(JSON.stringify({
          skullGid: skull.gid, trunkGid: trunk.gid, crown, drawn, features,
          beacon: beacon.calls.filter((c) => c.box).map((c) => c.box),
          MACHINE, BODY_FILL, headStyles: Object.keys(MACHINE_HEADS),
        }));
        """  # noqa: E501
    )


def _snapped_rect(rect: list) -> list:
    x, y, w, h = rect
    return [round(x / CELL_U) * CELL_U, round(y / CELL_U) * CELL_U, w, h]


def _head_parts(emitted: dict) -> tuple[list, list]:
    """The head's plates and its seams, as drawn on the skull."""
    seam = emitted["MACHINE"]["seam"]
    mine = [d for d in emitted["drawn"] if d["gid"] == emitted["skullGid"]]
    return (
        [d for d in mine if d["fill"] != seam],
        [d for d in mine if d["fill"] == seam],
    )


@needs_node
def test_the_machines_head_is_a_box_not_the_shared_ball():
    """The MODEL's skull is plates, not `litCircle(0, 0, 28)`.

    Until increment 13 every machine style wore the same ball, which is what
    made the MODEL read as a figure with a bauble on it rather than as a robot.
    The reference's head is an extruded box; so is this one.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    plates, _ = _head_parts(emitted)
    assert plates, "the box head paints nothing onto the skull"
    shapes = {d["shape"] for d in plates}
    assert "circle" not in shapes, (
        f"the MODEL's head is built from {sorted(shapes)} — a machine head is "
        "plates, and a circle among them is the shared ball back again"
    )


@needs_node
def test_every_face_feature_lands_on_the_front_face():
    """The visor, the eyes and the mouth stay on the FACE of the box.

    The silhouette is the wrong thing to grade: a box with visible depth has
    a side and a top, and an eye that lands on the side strip is exactly the
    mis-registration this head was deferred over. So the features are graded
    against the front plate — `MACHINE.head`'s own rect, which must also be a
    plate the builder actually paints — at every mood the face can take,
    including the blink, and with the mouth's stroke width counted.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    head = emitted["MACHINE"]["head"]
    front = _snapped_rect([head["x"], head["y"], head["w"], head["h"]])
    plates, _ = _head_parts(emitted)
    assert any(d["snapped"] == front for d in plates), (
        f"`MACHINE.head` describes a front face at {front} that the builder "
        "never paints — the constant the face is graded against is not the "
        "head on screen"
    )
    stray = [
        f for f in emitted["features"] if not _inside(f["box"], front)
    ]
    assert not stray, (
        f"{len(stray)} face features fall off the front face {front}, e.g. "
        f"{stray[0]} — an eye or a visor on the side of the box"
    )


@needs_node
def test_the_head_shows_one_depth_on_its_top_and_one_side():
    """The box is extruded, and extruded ONE way.

    An oblique box shows its top and one side, by the same depth — two
    different depths is two boxes, and a back plate centred behind the front
    is a frame, not a solid. The reference's head shows its side face on the
    viewer's LEFT (`ref-model.png`, the same room and lamp), so the depth
    grows up and to the left.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    head = emitted["MACHINE"]["head"]
    front = _snapped_rect([head["x"], head["y"], head["w"], head["h"]])
    plates, _ = _head_parts(emitted)
    # The box is every plate but the antenna, which stands wholly above the
    # top face's back edge.
    rects = [
        d["snapped"] for d in plates
        if d["snapped"][1] + d["snapped"][3] > front[1] - head["depth"]
    ]
    assert len(rects) >= 2, (
        "the head paints no plate behind its face, so it has no depth at all"
    )
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    left, top = front[0] - x0, front[1] - y0
    right, bottom = x1 - (front[0] + front[2]), y1 - (front[1] + front[3])
    assert left > 0 and top > 0, (
        f"the head shows depth left {left} / top {top}: a box with no visible "
        "side is a flat plate, the ball traded for a tile"
    )
    assert left == top, (
        f"the head's side is {left} deep and its top {top}. One box has one "
        "depth"
    )
    assert right == 0 and bottom == 0, (
        f"the head also overhangs its face on the right ({right}) / bottom "
        f"({bottom}): a plate centred behind the face is a picture frame"
    )


@needs_node
def test_the_heads_depth_meets_its_face_at_the_corners():
    """The top and the side recede FROM the face's corners, on a diagonal.

    Increment 13 drew the depth as one rounded plate the face's size, offset
    up-left. That shows a top strip ending square a whole depth short of the
    face's top-right corner, and a side strip ending short of its bottom-left:
    two cards laid askew, not one box (the 2026-09-24 presentability pass).
    An oblique box's receding edges run from the face's own corners, so the
    top face must reach the face's top-RIGHT corner and the side face its
    bottom-LEFT one — which only a slanted face can do.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    head = emitted["MACHINE"]["head"]
    fx, fy, fw, fh = _snapped_rect([head["x"], head["y"], head["w"], head["h"]])
    d = head["depth"]
    plates, _ = _head_parts(emitted)
    faces = [p for p in plates if p["shape"] == "path" and p["points"]]
    corners = {tuple(pt) for p in faces for pt in p["points"]}
    for name, corner in {
        "top-right": (fx + fw, fy),
        "bottom-left": (fx, fy + fh),
        "top-right, receded": (fx + fw - d, fy - d),
        "bottom-left, receded": (fx - d, fy + fh - d),
    }.items():
        assert corner in corners, (
            f"no depth face has a vertex at the face's {name} corner {corner}: "
            "the extrusion steps instead of receding on a diagonal"
        )


@needs_node
def test_the_machines_mouth_is_small_on_its_visor():
    """The mouth is a small readout under the eyes, not a grin across the
    visor (user, 2026-09-24: "make his mouth smaller"). At its widest — full
    arousal, stroke counted — it spans at most half the visor, at every mood.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    visor = [f["box"] for f in emitted["features"] if f["part"] == "visor"][0]
    mouth = [f["box"] for f in emitted["features"] if f["part"] == "mouth"]
    assert mouth, "the machine face draws no mouth"
    span = max(b[0] + b[2] for b in mouth) - min(b[0] for b in mouth)
    assert span <= visor[2] / 2, (
        f"the mouth spans {span} units on a {visor[2]}-unit visor"
    )


@needs_node
def test_the_machine_stands_on_feet():
    """Each leg ends in a foot wider than the leg, flat on the floor.

    A leg that ends as a bare stick reads as a figure on stilts, not as a
    machine standing in the room. A foot is a trunk plate whose bottom is
    the floor (y 0), which overlaps a leg and is wider than it.
    """
    emitted = _run_node(_machine_body_driver(_world_source()))
    trunk = [
        d["snapped"] for d in emitted["drawn"]
        if d["gid"] == emitted["trunkGid"] and d["fill"] == emitted["BODY_FILL"]
    ]
    on_floor = [r for r in trunk if abs(r[1] + r[3]) < 1e-9]
    legs = [r for r in on_floor if r[3] > r[2]]
    assert len(legs) == 2, f"expected two legs on the floor, found {legs}"
    for leg in legs:
        feet = [
            r for r in on_floor
            if r[2] > leg[2] and r[3] < r[2] and _touching(r, leg)
            and r[0] < leg[0] + leg[2] and leg[0] < r[0] + r[2]
        ]
        assert feet, f"the leg at {leg} ends on the floor with no foot"


@needs_node
def test_the_heads_face_is_cut_from_its_depth():
    """A seam separates the face from the side and top it stands in front of.

    Both are `BODY_FILL`, and `paint` bands every volume toward the one lamp,
    so without a cut the side face comes out the same value as the front and
    the extrusion reads as a notched silhouette. The reference draws a dark
    gap there. Cuts follow the body's rule — `{ keepFill, matte }` in
    `MACHINE.seam` — and plates stay on the mood fill, because the MODEL's mood
    is the live one.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    head = emitted["MACHINE"]["head"]
    fx, fy, fw, fh = _snapped_rect([head["x"], head["y"], head["w"], head["h"]])
    plates, cuts = _head_parts(emitted)
    for plate in plates:
        assert plate["fill"] == emitted["BODY_FILL"] and not plate["opts"].get(
            "keepFill"
        ), f"a head plate at {plate['at']} is not on the mood fill"
    for cut in cuts:
        assert cut["opts"].get("keepFill") and cut["opts"].get("matte"), (
            f"a head seam at {cut['at']} is not `{{ keepFill, matte }}`"
        )
    edges = {"left": False, "top": False}
    for cut in cuts:
        cx, cy, cw, ch = cut["snapped"]
        if cx == fx and cw < ch and cy <= fy and cy + ch >= fy + fh:
            edges["left"] = True
        if cy == fy and ch < cw and cx <= fx and cx + cw >= fx + fw:
            edges["top"] = True
    assert all(edges.values()), (
        f"the face is not cut from its depth along {edges}: a seam must run "
        "the full length of the face's edge on each side the depth shows"
    )


@needs_node
def test_the_antenna_stands_on_the_head_and_the_beacon_on_the_antenna():
    """"Antenna" is in the user's own spec (2026-09-11), and it must be
    attached: the body's connectivity rule, one storey up. A mast that floats
    a cell above the crown is a second object, and a beacon off the mast's tip
    is a star behind the robot.

    The beacon is drawn on its own Graphics, not the skull, because `repaint`
    clears the skull on every mood change and replays only what `paint`
    recorded — a plain lit fill on the skull would vanish the first time the
    MODEL changed mood.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    plates, _ = _head_parts(emitted)
    beacon = [_snapped_rect(b) for b in emitted["beacon"]]
    assert beacon, "the head carries no beacon"
    rects = [d["snapped"] for d in plates] + beacon
    groups = _components(rects)
    assert len(groups) == 1, (
        f"the head, its antenna and its beacon fall into {len(groups)} "
        "separate masses"
    )
    crown = min(r[1] for r in rects)
    body = [d["snapped"] for d in plates]
    assert crown < min(r[1] for r in body[:2]), (
        "nothing stands above the box — the antenna is missing"
    )
    head = emitted["MACHINE"]["head"]
    top_mid = head["x"] - head["depth"] + head["w"] / 2
    above = [r for r in rects if r[1] + r[3] <= head["y"] - head["depth"]]
    for r in above:
        mid = r[0] + r[2] / 2
        assert abs(mid - top_mid) <= CELL_U / 2, (
            f"the antenna stands at x {mid} on a top face centred at "
            f"{top_mid} — off to one edge it reads as a handle, not a mast"
        )
    assert emitted["crown"] == crown, (
        f"the builder reports its crown at {emitted['crown']} but draws up to "
        f"{crown}; the mood tag is placed from that number"
    )


@needs_node
def test_the_machines_head_is_no_wider_than_its_chassis():
    """Width budget: the head's silhouette fits the chassis under it.

    The human rule from increment 1 ("a head wider than the shoulders is the
    loudest not-a-person cue"), turned for a machine: here the chassis, not
    the shoulders, is the budget, because the shoulders exist only to hang the
    arms from. Depth counts — the side face is part of the silhouette.
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    plates, _ = _head_parts(emitted)
    head = [d["snapped"] for d in plates]
    head_w = max(r[0] + r[2] for r in head) - min(r[0] for r in head)
    trunk = [
        d["snapped"]
        for d in emitted["drawn"]
        if d["gid"] == emitted["trunkGid"] and d["fill"] == emitted["BODY_FILL"]
    ]
    chassis_w = max(r[2] for r in trunk)
    assert head_w <= chassis_w, (
        f"the MODEL's head is {head_w} units across on a {chassis_w}-unit "
        "chassis"
    )


def _badge_box(badge: dict) -> list:
    """The rect a `MACHINE.badge` covers, in rig units: centred on its
    `x`/`y`, one `size` tall, and as wide as a monospace line at 0.62 of a
    glyph's size per character — the page draws it in `monospace`, which
    every stack in use advances at 0.60-0.62 em."""
    w = len(badge["text"]) * badge["size"] * 0.62
    return [badge["x"] - w / 2, badge["y"] - badge["size"] / 2, w, badge["size"]]


@needs_node
def test_the_model_wears_its_version_on_a_clean_plate():
    """"model v0.2" is stencilled on the MODEL, on ONE plate, crossing no seam.

    The user's call (2026-09-24), made with the floating MODEL/TRADER names
    coming off the room. Graded against the plates `BODIES.bars` actually
    draws, not a remembered pelvis rect: the lettering must sit wholly inside
    one body-coloured plate and touch no seam, so a chassis re-cut that runs
    a seam through it fails here rather than on the stream.
    """
    emitted = _run_node(_machine_body_driver(_world_source()))
    badge = emitted["MACHINE"]["badge"]
    assert badge["text"] == "model v0.2"
    box = _badge_box(badge)
    plates = [d["snapped"] for d in emitted["drawn"]
              if d["gid"] == emitted["trunkGid"] and d["fill"] == emitted["BODY_FILL"]]
    seams = [d["snapped"] for d in emitted["drawn"]
             if d["fill"] == emitted["MACHINE"]["seam"]]
    assert any(_inside(box, p) for p in plates), (
        f"the badge {box} overhangs every plate {plates}"
    )
    as_rect = lambda r: dict(zip("xywh", r))  # noqa: E731
    crossed = [s for s in seams if _rects_intersect(as_rect(box), as_rect(s))]
    assert not crossed, f"a seam {crossed} runs through the badge {box}"


@needs_node
def test_the_badge_moves_with_the_body_it_is_painted_on():
    """The badge is a sibling of `body`, not a child (a Pixi 8 Graphics is a
    leaf), so it must COPY the body's transform every frame. Several writers
    move `body` (breathe, lean, shift, slump); a badge parked at rest would
    slide off its plate on the first breath."""
    source = _world_source()
    emitted = _run_node(
        _js_block(source, "const MACHINE = {") + ";\n"
        + """
        class Node {
          constructor() { this.x = 0; this.y = 0; this.rotation = 0;
                          this.children = []; this.anchor = { set() {} }; }
          addChild(...c) { this.children.push(...c); return c[0]; }
        }
        const PIXI = { Container: Node, Text: class extends Node {
          constructor(o) { super(); this.text = o.text; this.style = o.style; } } };
        """
        + function_source("palette.js", "modelBadge") + "\n"
        + """
        const body = new Node();
        const badge = modelBadge(body);
        body.x = 4; body.y = -4; body.rotation = 0.16;
        badge.onRender();
        const text = badge.children[0];
        console.log(JSON.stringify({ x: badge.x, y: badge.y, r: badge.rotation,
                                     text: text.text, tx: text.x, ty: text.y }));
        """
    )
    assert (emitted["x"], emitted["y"], emitted["r"]) == (4, -4, 0.16)
    assert emitted["text"] == "model v0.2"
    body = _without_comments(function_source("character.js", "character"))
    assert re.search(r'style === "bars" \? modelBadge\(body\)', body), (
        "`character()` never stencils the MODEL's badge"
    )
    assert re.search(r"rig\.addChild\([^;]*\bbadge\b", body), (
        "the badge is built but never added to the rig"
    )


@needs_node
def test_the_room_names_nobody_in_the_air():
    """The MODEL/TRADER nameplates are gone (user, 2026-09-24): the trader's
    sat ~190px from him on the desk front, and the MODEL now wears its own
    name. Neither the manifest nor the page may bring one back."""
    ids = [t["id"] for t in _manifest()["text"]]
    assert not [i for i in ids if i.startswith("name-")], ids
    boot = _without_comments(function_source("boot.js", "boot"))
    assert "name-trader" not in boot and "name-model" not in boot


@needs_node
def test_only_the_model_wears_the_box_head():
    """`MACHINE_HEADS` forks the MODEL alone, and `character()` reads it.

    `FACE_KIND` puts candle and monolith on the machine face too, and they are
    gallery bodies with their own proportions; they keep the ball. The fork
    itself lives in `character()`, which node cannot run, so its call is
    pinned in the source — with comments stripped, because the comments
    around it name the registry too (increment 11's green-on-prose trap).
    """
    emitted = _run_node(_machine_head_driver(_world_source()))
    assert emitted["headStyles"] == ["bars"], (
        f"the box head is registered for {emitted['headStyles']}"
    )
    body = _without_comments(function_source("character.js", "character"))
    assert re.search(r"MACHINE_HEADS\[style\]\(skull, beacon\)", body), (
        "`character()` never builds a registered machine head"
    )
    assert "litCircle(0, 0, 28)" in body, (
        "the ball the other machine bodies wear is gone from `character()`"
    )
