"""World page checks: Task 7: the trader's head, profile and neck.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import math
import re

import pytest
from _wp_helpers import (
    _inside_convex,
    _inside_round_rect,
    _js_block,
    _js_const,
    _manifest,
    _painted_cast,
    _profile_head_run,
    _run_node,
    _seated_rig_run,
    _without_comments,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)


def _aim_run(head_y: float, side: int) -> dict:
    """`aimAtCharts` run on a fake trader whose head is `profileHead`'s, at
    the manifest's own hip anchor — the rotation the page parks on `aim`."""
    source = _world_source()
    plate = _manifest()
    trader = plate["cast"]["trader"]
    return _run_node(
        f"const PLATE = {json.dumps(plate)};\n"
        + f"const PAINTED_CAST = {json.dumps(_painted_cast(plate))};\n"
        + _js_const(source, "CAST_SCALE")
        + _js_const(source, "GAZE_MAX")
        + _js_const(source, "GAZE_HEAD_SHARE")
        + function_source("cast.js", "chartTarget")
        + "\n"
        + function_source("cast.js", "gazePitch")
        + "\n"
        + function_source("scene.js", "aimAtCharts")
        + "\n"
        + f"const EYE = {json.dumps(_profile_head_run(side)['head'])};\n"
        + f"""
        const char = {{ profile: {{ ...EYE, side: {int(side)} }}, figureScale: {trader["figure_scale"]},
                        headBaseY: {head_y}, aim: {{ rotation: 0 }} }};
        const anchor = {{ x: {trader["sit_anchor"]["x"]}, baseY: {trader["sit_anchor"]["y"]} }};
        aimAtCharts(char, anchor);
        console.log(JSON.stringify({{ rotation: char.aim.rotation }}));
        """  # noqa: E501
    )


def _extent(volume: dict) -> tuple[float, float, float, float]:
    """x0, y0, x1, y1 of a recorded head volume or feature, head-local."""
    g = volume["geom"]
    if volume["kind"] == "circle":
        cx, cy, r = g
        return cx - r, cy - r, cx + r, cy + r
    if volume["kind"] in ("poly", "path"):
        xs, ys = g[0::2], g[1::2]
        return min(xs), min(ys), max(xs), max(ys)
    if volume["kind"] == "ellipse":
        cx, cy, rx, ry = g
        return cx - rx, cy - ry, cx + rx, cy + ry
    if volume["kind"] != "rect":
        raise ValueError(f"no extent for a {volume['kind']!r}")
    x, y, w, h = g[:4]
    return x, y, x + w, y + h


def _mirrored(rect: list, side: int) -> list:
    """A `PROFILE_HEAD` rect as `mirrorRect` places it for `side`."""
    x, y, w, h = rect[:4]
    return [-(x + w) if side < 0 else x, y, w, h]


def _ray_hits_quad(origin, angle_up: float, side: int, quad) -> bool:
    """Does a ray from `origin`, pointing `side` in x and `angle_up` radians
    above level (screen y grows DOWN), cross the convex `quad`?"""
    ox, oy = origin
    dx, dy = side * math.cos(angle_up), -math.sin(angle_up)
    n = len(quad)
    for i in range(n):
        (ax, ay), (bx, by) = quad[i], quad[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        denom = dx * ey - dy * ex
        if abs(denom) < 1e-12:
            continue
        t = ((ax - ox) * ey - (ay - oy) * ex) / denom
        u = ((ax - ox) * dy - (ay - oy) * dx) / denom
        if t > 0 and 0 <= u <= 1:
            return True
    return False


@needs_node
def test_the_trader_turns_to_the_charts_side():
    """The profile faces the side the painted CHARTS are on, read off the
    manifest's `role: chart` screens rather than typed as "left" — and the
    nose is what says so: its tip stands proud of the face on that side.
    With no plate, the chair's own facing decides, and it is never 0.
    """
    emitted = _profile_head_run()
    trader = _manifest()["cast"]["trader"]
    assert emitted["target"], "no chart screen in the manifest to look at"
    expected = 1 if emitted["target"]["x"] > trader["x"] else -1
    assert emitted["side"] == expected
    assert emitted["noPlateSide"] == (1 if trader["facing"][0] > 0 else -1)
    assert emitted["noPlatePitch"] == 0
    for side in (-1, 1):
        run = _profile_head_run(side)
        nose = [f for f in run["features"] if f["kind"] == "poly"]
        assert len(nose) == 1, "the profile has no nose wedge"
        skin = [v for v in run["volumes"] if v["fill"] == run["HUMAN"]["skin"]]
        face_front = max(side * e for v in skin for e in _extent(v)[0::2])
        tip = max(side * x for x in nose[0]["geom"][0::2])
        assert tip > face_front, (
            f"facing {side:+d}, the nose tip reaches {tip} and the face "
            f"{face_front}: the nose is not the front of this head"
        )


@needs_node
def test_the_profile_eye_sits_in_the_front_of_the_head_above_the_nose_tip():
    """An eye behind the ear or below the nose is a face drawn on the back of
    a head. Graded for both sides from the builder's own output."""
    for side in (-1, 1):
        run = _profile_head_run(side)
        ex, ey = run["head"]["eye"]
        hair = [v for v in run["volumes"] if v["fill"] == run["HUMAN"]["hair"]]
        x0 = min(_extent(v)[0] for v in hair + run["volumes"])
        x1 = max(_extent(v)[2] for v in run["volumes"])
        centre = (x0 + x1) / 2
        assert side * (ex - centre) > 0, (
            f"facing {side:+d}, the eye is in the back half"
        )
        nose = next(f for f in run["features"] if f["kind"] == "poly")
        pts = list(zip(nose["geom"][0::2], nose["geom"][1::2]))
        tip = max(pts, key=lambda p: side * p[0])
        assert ey < tip[1], (
            f"facing {side:+d}, the eye ({ey}) is not above the nose tip ({tip[1]})"
        )


@needs_node
def test_the_profile_is_one_head_mirrored():
    """Facing left is facing right mirrored — every volume and every feature.
    A per-side hand edit is how the two drift apart."""
    left, right = _profile_head_run(-1), _profile_head_run(1)

    def mirrored(item):
        x0, y0, x1, y1 = _extent(item)
        return (item["kind"], item["fill"], -x1, y0, -x0, y1)

    def plain(item):
        return (item["kind"], item["fill"], *_extent(item))

    for key in ("volumes", "features"):
        assert [plain(v) for v in left[key]] == [mirrored(v) for v in right[key]], key
    assert left["head"]["eye"][0] == -right["head"]["eye"][0]


@needs_node
def test_no_hair_shows_below_the_ear():
    """The profile's hair stops at the ear: below the ear's bottom, whatever
    is painted last at a point is never hair.

    The skull is a circle, and a circle does not end on a line. With the nape
    laid UNDER it, the circle's lower arc hung a tuft of hair below the ear —
    down the jaw and the back of the neck, which reads as a sideburn gone
    wrong (the user's catch). Graded by painting order, both sides: the last
    volume covering each point is the one the viewer sees. "Under the ear" is
    the ear's own column and everything in front of it; the skull may still
    curve down BEHIND the ear, which is the back of a head, not a tuft.
    """
    for side in (-1, 1):
        run = _profile_head_run(side)
        hair = run["HUMAN"]["hair"]
        ear_bottom = run["P"]["ear"][1] + run["P"]["ear"][3]
        ear = _mirrored(run["P"]["ear"], side)
        ear_back = ear[0] if side > 0 else ear[0] + ear[2]

        def covers(v, px, py):
            g = v["geom"]
            if v["kind"] == "circle":
                return math.hypot(px - g[0], py - g[1]) <= g[2]
            if v["kind"] == "path":
                return _inside_convex(list(zip(g[0::2], g[1::2])), px, py)
            assert v["kind"] == "rect", v["kind"]
            return _inside_round_rect(px, py, g[:4], g[4] if len(g) > 4 else 0, slack=0)

        x0 = min(_extent(v)[0] for v in run["volumes"])
        x1 = max(_extent(v)[2] for v in run["volumes"])
        y1 = max(_extent(v)[3] for v in run["volumes"])
        tufts = []
        for i in range(int((x1 - x0) * 2) + 1):
            px = x0 + i / 2
            if side * (px - ear_back) < 0:
                continue   # behind the ear
            for j in range(int((y1 - ear_bottom) * 2) + 1):
                py = ear_bottom + j / 2
                top = next(
                    (v for v in reversed(run["volumes"]) if covers(v, px, py)), None
                )
                if top is not None and top["fill"] == hair:
                    tufts.append((px, py))
        assert not tufts, (
            f"facing {side:+d}, hair shows below the ear (bottom y {ear_bottom}) "
            f"at {len(tufts)} points, e.g. {tufts[:4]}"
        )


@needs_node
def test_the_hair_is_matte_whichever_way_the_head_faces():
    """Every head volume painted in `HUMAN.hair` carries `matte`; skin never.

    The lamp's band on a circle is a concentric disc; on a crown of dark hair
    a tan disc reads as a bald spot (increment 15). The profile is graded by
    RUNNING `profileHead`, both sides; the camera-facing head is still two
    inline calls in `character()`, graded off the source with comments
    stripped.
    """
    for side in (-1, 1):
        run = _profile_head_run(side)
        palette = run["HUMAN"]
        for v in run["volumes"]:
            if v["fill"] == palette["hair"]:
                assert v["opts"].get("matte"), f"a hair volume {v['geom']} is lit"
            elif v["fill"] == palette["skin"]:
                assert not v["opts"].get("matte"), f"a skin volume {v['geom']} is matte"
        assert any(v["fill"] == palette["hair"] for v in run["volumes"])
    body = _without_comments(function_source("character.js", "character"))
    facing = re.findall(
        r"paint\(skull, litCircle\([^)]*\), HUMAN\.(\w+),"
        r"[^;]*?matte: (true|false) \}\);",
        body,
    )
    assert sorted(facing) == [("hair", "true"), ("skin", "false")], facing


@needs_node
def test_the_trader_looks_at_a_chart():
    """The line of sight leaves the eye and lands on a painted chart screen.

    The eye's screen position is the manifest's hip anchor plus the head's
    own eye through the layer and figure scale — the same composition
    `aimAtCharts` does — and the look is `gazePitch` above level toward the
    profile's side. It must CROSS a `role: chart` quad. It must also be a
    look the page actually carries: the neck (`aim.rotation`) takes
    `GAZE_HEAD_SHARE` of it and the pupil sits in the eye white's front-upper
    corner for the rest.

    The level ray from the same eye misses every chart — asserted, so this
    test is known to be able to fail (a head that forgot to look up would).
    """
    plate = _manifest()
    trader = plate["cast"]["trader"]
    head_y = _seated_rig_run()["headY"]
    run = _profile_head_run()
    side = run["side"]
    k = run["CAST_SCALE"] * trader["figure_scale"]
    ex, ey = run["head"]["eye"]
    eye = (
        trader["sit_anchor"]["x"] + ex * k,
        trader["sit_anchor"]["y"] + (head_y + ey) * k,
    )
    target = run["target"]
    pitch = math.atan2(eye[1] - target["y"], side * (target["x"] - eye[0]))
    pitch = max(0.0, min(run["GAZE_MAX"], pitch))
    charts = [s["quad"] for s in plate["screens"] if s.get("role") == "chart"]

    assert any(_ray_hits_quad(eye, pitch, side, q) for q in charts), (
        f"from the eye at ({eye[0]:.0f}, {eye[1]:.0f}) "
        f"a look {math.degrees(pitch):.1f} "
        "degrees up misses every chart screen"
    )
    assert not any(_ray_hits_quad(eye, 0.0, side, q) for q in charts), (
        "a LEVEL look already hits a chart - this test cannot tell a head "
        "that looks up from one that does not"
    )
    rotation = _aim_run(head_y, side)["rotation"]
    assert rotation == pytest.approx(-side * pitch * run["GAZE_HEAD_SHARE"], abs=1e-6)
    assert 0 < run["GAZE_HEAD_SHARE"] < 1, "the eyes do none of the looking"
    rects = [f for f in run["features"] if f["kind"] == "rect"]
    pupil = next(f for f in rects if _mirrored(run["P"]["pupil"], side) == f["geom"])
    # The white is an oval inscribed in its box (increment 18), so it is
    # found by its extent rather than by its rect.
    ex0, ey0, ew, eh = _mirrored(run["P"]["eye"], side)
    eye_white = next(
        f for f in run["features"]
        if f["kind"] == "ellipse" and _extent(f) == (ex0, ey0, ex0 + ew, ey0 + eh)
    )
    assert pupil["fill"] != eye_white["fill"], "the pupil is the colour of the white"
    wx0, wy0, wx1, wy1 = _extent(eye_white)
    px0, py0, px1, py1 = _extent(pupil)
    assert side * ((px0 + px1) - (wx0 + wx1)) > 0, (
        "the pupil is not at the front of the eye"
    )
    assert (py0 + py1) < (wy0 + wy1), "the pupil is not raised toward the charts"



@needs_node
def test_only_the_far_shin_and_shoe_go_behind_the_seat():
    """The far leg below the knee is tagged to be hidden by the cushion;
    thighs and the near leg are not.

    Increment 22. The camera is behind the chair, so the cushion's front edge
    is its upper-left edge on screen and his far knee lands on it: the far
    shin hangs down BEHIND the seat and was painted over it ("I don't like
    that his right leg goes on top of chair"). A thigh lies ON the cushion
    and must stay in front of it. The near knee sits at the cushion's corner,
    beside it: masked, its shin lost a notch to the corner's tip.

    Structural, not a list of names: the far leg is the one drawn FIRST (the
    page orders legs by depth), and a bone is below its knee when it starts
    where another bone of the same leg ends.
    """
    legs = _seated_rig_run()["legs"]

    def starts_at_end_of(leg, other):
        return math.dist(leg["start"], other["end"]) < 1e-6

    thighs = [leg for leg in legs if not any(starts_at_end_of(leg, o) for o in legs)]
    assert len(thighs) == 2, "two legs, each one thigh"
    chain = [thighs[0]]
    while nxt := [leg for leg in legs if starts_at_end_of(leg, chain[-1])]:
        chain.append(nxt[0])
    far_below_knee = chain[1:]
    assert len(far_below_knee) == 2, "a shin and a shoe"

    assert [leg["behindSeat"] for leg in legs] == [
        any(leg is b for b in far_below_knee) for leg in legs
    ], (
        "only the FAR leg's shin and shoe go behind the seat - never a thigh, "
        "which sits on it, and never the near leg, which is beside its corner"
    )
    # And the tag is acted on - for the ROOM's trader, in `boot()`, and not in
    # `character()`, which also builds the animation sheet's seated samples in
    # grid cells nowhere near the chair. Comments stripped, so the prose
    # above the call cannot pass for it.
    boot = _without_comments(function_source("boot.js", "boot"))
    assert 'occludeBehindSeat("trader", trader.accents);' in boot
    assert "occludeBehindSeat(" not in _without_comments(
        function_source("character.js", "character")
    )


@needs_node
def test_the_seated_figure_has_a_neck():
    """There is skin between his collar and his jaw, and the trace says how much.

    A head resting straight on a collar is the loudest "this is not a person"
    signal a seated figure can send, and it was invisible to every check this
    suite had: total height, seat fit and the chair-proportion bracket all
    pass with the head sunk to the shoulders, because sinking it barely moves
    the figure's overall span.

    So this measures the one span that does move: the gap between the chin and
    the topmost SWEATER volume. Sweater, not torso — the collar is what would
    actually cover the neck, and a torso-top measurement would happily report
    a neck that a high collar swallows whole.

    The target is not typed here. `measure_chair.head_unit` derives it from the
    trace as `neck`->`head` minus the head RADIUS: the trace puts `head` at the
    head's centre, so that subtraction is what separates a bare neck from a
    neck-plus-half-a-head. It comes out ~0.17 heads, about 7 rig units.

    The bracket fails from both ends, because "more neck" is not the goal and a
    giraffe is as wrong as a mole. It reads about -13 on the figure that
    shipped through increment 5 — the collar stood 13 units ABOVE the chin.
    """
    from tools.measure_chair import head_unit, measure_plate_chair

    emitted = _seated_rig_run()
    drawn = emitted["drawn"]
    palette = emitted["HUMAN"]

    sweater = [d for d in drawn if d["fill"] == palette["sweater"]]
    assert sweater, "seatedRig paints no sweater volume at all"
    sweater_top = min(d["rect"][1] for d in sweater)
    chin = emitted["headY"] + _profile_head_run()["head"]["chin"]
    # Positive means skin shows: the collar stops BELOW the jaw.
    neck = sweater_top - chin

    target = head_unit(measure_plate_chair())["parts"][
        "visible neck (shoulder->chin)"
    ]["should_be_u"]

    assert 0.5 * target <= neck <= 1.8 * target, (
        f"the chin sits at {chin} and the collar tops out at {sweater_top}, "
        f"leaving {neck:.0f} units of neck where the reference trace asks for "
        f"{target:.0f} ({target / 44:.2f} heads): "
        + (
            "his head is sunk into his shoulders"
            if neck < 0.5 * target
            else "that is a giraffe, not a trader"
        )
    )

    # ...and something has to FILL that gap, or the neck is a hole with the
    # room showing through it. A skin volume, narrower than the collar, and
    # reaching from under the jaw down into the sweater.
    skin = [d for d in drawn if d["fill"] == palette["skin"]]
    collar_w = max(
        d["rect"][2] for d in sweater if d["rect"][1] <= sweater_top + 4
    )
    bridging = [
        d
        for d in skin
        if d["rect"][1] <= chin
        and d["rect"][1] + d["rect"][3] >= sweater_top
        and d["rect"][2] < collar_w
    ]
    assert bridging, (
        "nothing skin-coloured bridges the collar and the jaw: the neck gap "
        f"({chin} to {sweater_top}) would show the room through it. Skin "
        f"volumes drawn: {[d['rect'] for d in skin]}"
    )


def _inside_polygon(px, py, pts) -> bool:
    """Even-odd point-in-polygon; a point on an edge counts as inside."""
    inside = False
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if min(ay, by) <= py <= max(ay, by) and ay != by:
            x = ax + (py - ay) * (bx - ax) / (by - ay)
            if abs(x - px) < 1e-9:
                return True
            if x > px and py != max(ay, by):
                inside = not inside
    return inside


def test_the_neck_joins_the_head_across_its_whole_underside():
    """No row between the jaw and the collar shows the room beside the neck.

    The neck used to be a 12-wide pill with radius 6. It bridged jaw and
    collar, so the test above passed, but directly under the jaw a pill is a
    dome: the room showed on both sides of it, and the silhouette keyline
    wrapped the head's whole underside. On air the head read as a lollipop
    balanced on a knob (the user's catch, 2026-09-25).

    So this grades rows, not a bridge. At every height from the chin line
    down to the sweater, skin must cover the nape's BACK edge (where the back
    of the neck continues the back of the head) and the nod PIVOT under the
    jaw (the head rotates about it, so the throat stays joined at any gaze).
    """
    emitted = _seated_rig_run()
    drawn = emitted["drawn"]
    palette = emitted["HUMAN"]
    head = _profile_head_run()["head"]
    sweater_top = min(d["rect"][1] for d in drawn if d["fill"] == palette["sweater"])
    chin = emitted["headY"] + head["chin"]
    skin = [d for d in drawn if d["fill"] == palette["skin"] and d["host"] == "body"]

    def covered(x, y):
        for d in skin:
            if d["pts"]:
                if _inside_polygon(x, y, [tuple(p) for p in d["pts"]]):
                    return True
            elif _inside_round_rect(x, y, d["rect"], d["radius"], slack=0):
                return True
        return False

    # The source's own numbers: the nape rect's back edge and the pivot's
    # distance in front of the head's origin. The seated trader faces -x.
    nape_x, _, nape_w, _, _ = _run_node(
        _js_block(_world_source(), "const PROFILE_HEAD = {")
        + ";\nconsole.log(JSON.stringify(PROFILE_HEAD.nape));"
    )
    back = nape_x + nape_w - 0.5
    pivot = -abs(head["pivot"][0])
    y = chin
    while y <= sweater_top:
        for x, what in ((back, "back of the neck"), (pivot, "throat under the pivot")):
            assert covered(x, y), (
                f"at y={y} the {what} (x={x}) is bare: the room shows between "
                f"the jaw ({chin}) and the collar ({sweater_top})"
            )
        y += 0.5
