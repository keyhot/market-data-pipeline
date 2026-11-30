"""World page checks: Task 7: the trader's arms and hands.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import math

import pytest
from _wp_helpers import (
    CELL_U,
    _bone_capsule,
    _hand_webs,
    _js_block,
    _js_const,
    _js_range,
    _rig_bone_driver,
    _run_node,
    _seated_rig_block,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)


def _convex_span(pts, value, axis=1):
    """Where the line `coord[axis] == value` crosses a convex polygon: the
    (min, max) of the OTHER coordinate, or None if it misses.

    `axis=1` cuts across a bone at a height in its own frame (its width
    there); `axis=0` cuts a room outline at an x (its top and bottom).
    """
    other = 1 - axis
    hits = []
    for a, b in zip(pts, pts[1:] + pts[:1]):
        lo, hi = sorted((a[axis], b[axis]))
        if not lo <= value <= hi:
            continue
        if a[axis] == b[axis]:
            hits += [a[other], b[other]]
        else:
            t = (value - a[axis]) / (b[axis] - a[axis])
            hits.append(a[other] + t * (b[other] - a[other]))
    return (min(hits), max(hits)) if hits else None


@needs_node
def test_the_seated_arms_bend_at_an_elbow():
    """Two bones and a joint, and the forearm hangs off the upper arm.

    The comment this replaced asserted the reference "paints an arm as ONE
    tapering sleeve ... with no articulated elbow". The trace the whole
    redesign runs on says otherwise — it carries `elbow_near`/`elbow_far`, and
    the near arm turns a near right angle at one — and a 4x crop of the art
    shows the sleeve making that turn. A straight tube from shoulder to a
    round hand was the single most doll-like thing left on the figure.

    Three claims, and the third is the one that would silently rot:

    1. each arm has exactly one forearm child, and the elbow is a real BEND
       rather than a seam in a straight tube;
    2. both segments carry the trace's length, converted through the one unit
       this redesign uses;
    3. the forearm is attached AT the far end of the upper arm. That is a
       reparenting calculation — PIXI maps a child through the parent's pivot
       AND rotation — and getting it wrong detaches the forearm by a few units
       in a way no screenshot at this scale would show. It is checked by
       composing the recorded transforms two independent ways and requiring
       them to agree, rather than by restating the page's own arithmetic.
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
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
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
        const litRect = (x, y, w, h, r) => ({
          rect: [x, y, w, h], band: (g) => g, rim: (g) => g });
        const litCircle = (cx, cy, rad) => ({
          rect: [cx - rad, cy - rad, 2 * rad, 2 * rad],
          band: (g) => g, rim: (g) => g });
        const litPath = (pts, ox = 0, oy = 0) => {
          const [mnx, mny, mxx, mxy] = [Math.min(...pts.map((q) => q[0])), Math.min(...pts.map((q) => q[1])),
                                         Math.max(...pts.map((q) => q[0])), Math.max(...pts.map((q) => q[1]))];
          return { rect: [ox + mnx, oy + mny, mxx - mnx, mxy - mny],
                   band: (g) => g, rim: (g) => g };
        };
        function paint(g, volume, fill, rim, opts) {
          (g.drawn || (g.drawn = [])).push({ rect: volume.rect, fill });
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
        const arms = accents.filter((a) => !a.limb);
        console.log(JSON.stringify(arms.map((a) => ({
          x: a.x, y: a.y, rotation: a.rotation, pivot: a.pivot,
          length: a.boneLength, trueLength: a.boneTrue, width: a.boneWidth,
          children: a.children.map((c) => ({
            x: c.x, y: c.y, rotation: c.rotation, pivot: c.pivot,
            length: c.boneLength, trueLength: c.boneTrue, width: c.boneWidth,
            drawn: c.drawn,
          })),
        }))));
        """
    )
    arms = _run_node(driver)
    assert len(arms) == 2, f"expected two arms, got {len(arms)}"

    # The unit: 59.5 reference px per head, 44 rig units per head. Both arm
    # bones trace at 58.1 px, so both want ~43 units.
    TARGET = 58.1 / 59.5 * 44

    for index, arm in enumerate(arms):
        assert len(arm["children"]) == 1, (
            f"arm {index} carries {len(arm['children'])} child bones; an arm "
            "is an upper arm with exactly one forearm parented to it"
        )
        fore = arm["children"][0]

        for name, seg in (("upper arm", arm), ("forearm", fore)):
            # The TRUE length, before the turn foreshortens it. Both arms are
            # the same bones, so this is the one that may not vary with side.
            assert 0.8 * TARGET <= seg["trueLength"] <= 1.25 * TARGET, (
                f"arm {index}'s {name} is authored {seg['trueLength']:.0f} "
                f"units where the trace asks for {TARGET:.0f}"
            )
            # ...and a projection can only ever SHORTEN it. A drawn bone
            # longer than its own bone means the turn or the elevation is
            # being applied twice.
            assert seg["length"] <= seg["trueLength"] + 1, (
                f"arm {index}'s {name} draws {seg['length']:.0f} units from a "
                f"{seg['trueLength']:.0f}-unit bone: a projection cannot "
                "lengthen anything"
            )

        # A bend, not a seam. The forearm's rotation is stored relative to its
        # parent, so a straight tube reads as ~0 here however the whole arm is
        # swung. The reference's near elbow is near a right angle.
        assert abs(fore["rotation"]) > 0.6, (
            f"arm {index}'s forearm sits {fore['rotation']:.2f} rad off its "
            "upper arm: that is a straight tube with a seam in it, not an elbow"
        )

        # Attachment, two ways. The far end of the upper-arm capsule in the
        # parent's own local frame...
        end_local = (
            arm["pivot"]["x"],
            arm["length"] + arm["pivot"]["y"],
        )
        # ...and where the child was actually parked.
        child_local = (fore["x"], fore["y"])
        gap = math.dist(end_local, child_local)
        assert gap < 1.5, (
            f"arm {index}'s forearm is parked {gap:.1f} units from the end of "
            f"its upper arm (elbow at {end_local}, child at {child_local}): "
            "the reparenting maths dropped the pivot or the rotation"
        )

        # The hand is on the end of the sleeve, not floating past it. It has
        # to be placed at the forearm's DRAWN length, because the sleeve is a
        # projection of a 43-unit bone and can come out at 28 — a hand parked
        # at the authored length hangs in clear air beside the arm.
        sleeve_end = fore["length"] + fore["width"]
        hands = [d for d in fore["drawn"] if d["fill"] == 0xC08F68]
        assert len(hands) == 1, f"arm {index} has {len(hands)} hands"
        hand_top = hands[0]["rect"][1]
        assert hand_top <= sleeve_end, (
            f"arm {index}'s hand starts at {hand_top} but its sleeve ends at "
            f"{sleeve_end:.0f}: the hand is floating off the end of the arm"
        )


# The hand, measured off `ref-trader.png` and converted through the one unit
# this redesign uses (1 head = 59.5 reference px = 44 rig units).
#
# `ref-trader.png` is an exact 3x upscale of the traced frame, so its pixels
# divide by 3 before they convert. Re-measured 2026-09-22 against both hands:
#
#   reference NEAR hand    30 px x 32 px  ->  22.2 u x 23.7 u
#   reference FAR  hand    26 px x 25 px  ->  19.2 u x 18.5 u
#
# THE HAND IS STRAIGHT (2026-09-23, the user's call on the open pose
# question): it carries on the line of the forearm, fingers pointing where the
# forearm points, and lies flat on the thigh. Until then it hung off the wrist
# at a right angle with the fingers aimed at the floor -- a claw over the
# knee, not a hand at rest.
#
# So the two axes swapped roles. ALONG is now heel to fingertip, down the
# forearm's own line, and it carries the palm AND the fingers: 8 of palm and 12
# of finger, the 1:1.5 split increment 12 measured (the reference divides palm
# to finger about 1:1.4). 20 sits between the two reference hands.
HAND_ALONG_U = 20.0

# The aspect rule that tells a thin line from a blunt volume. The fingers are
# the outline's own notches (Sprint 17 #7) and no crease is painted on the hand
# any more, so today it classifies nothing; `_hand_parts`
# still splits any `HUMAN.crease` volume it finds by it, so a separation or tip
# cut painted back onto the hand lands in the right list. A separation was a
# long thin line running the length of a finger; a volume squarer than this --
# in EITHER axis -- was BLUNT: big enough both ways for `paint`'s three insets
# to read as a dark object rather than as shading, the joint cap that
# redesign hit three times. Told apart by shape, not by orientation or draw
# order: the hand turned a right angle on 2026-09-23 and a classifier keyed on
# "wide in x" filed every separation as debris.
SEPARATION_ASPECT = 2.0


def _hand_parts(emitted: dict, arm: dict) -> tuple[dict, list[dict], list[dict]]:
    """The one skin volume on a forearm, plus any crease volumes on it split
    into thin separations and blunt tip cuts.

    Since Sprint 17 #7 the fingers are the outline's own notches (three webs
    cut into one skin path) and the page paints no crease on the hand, so both
    lists are empty today. They are kept so a crease painted back onto the
    hand (the pre-#7 separations, or the blunt tip cuts) is still found;
    `test_the_hand_is_one_slab_with_four_splayed_fingers` asserts both lists
    empty, and the slab is what the geometry tests read.

    Identified by fill rather than by draw order: order is how `paint` stacks
    them and a test that encoded it would pass a hand whose creases had been
    painted UNDER the slab and were invisible. Separations and tip cuts share
    `HUMAN.crease`, so they are split by SHAPE (aspect ratio, whichever way
    the hand lies), not by the order they happen to be painted in.
    """
    palette = emitted["HUMAN"]
    on_fore = [d for d in emitted["drawn"] if d["gid"] == arm["foreGid"]]
    slabs = [d for d in on_fore if d["fill"] == palette["skin"]]
    creases = [d for d in on_fore if d["fill"] == palette.get("crease")]
    seps = [
        c
        for c in creases
        if max(c["snapped"][2:4]) > SEPARATION_ASPECT * min(c["snapped"][2:4])
    ]
    tips = [c for c in creases if c not in seps]
    return (slabs[0] if len(slabs) == 1 else None), seps, tips


def _scan_extent(points, y: float) -> float:
    """The outline's horizontal extent on the line through `y`."""
    xs = [ax + (bx - ax) * (y - ay) / (by - ay)
          for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1])
          if ay != by and min(ay, by) - 1e-9 <= y <= max(ay, by) + 1e-9]
    return max(xs) - min(xs)


# One keyline block (`KEYLINE.block`, 2 frame px) in rig units at
# `CAST_SCALE` 1.25. A notch narrower than this can fall between the filter's
# samples and close: the gap has to be in the ALPHA the filter reads.
KEYLINE_BLOCK_U = 2 / 1.25


@needs_node
def test_the_hand_is_one_slab_with_four_splayed_fingers():
    """Sprint 17 #7: four fingers, splayed apart by notches in the outline.

    Re-grades `test_the_hand_is_a_slab_with_three_finger_separations` and
    `test_the_hands_corner_does_not_dome_over_its_outer_fingers`. Those graded
    three crease-coloured rects cut into a convex slab, and that hand failed
    at 1:1: the keyline filter works on the assembled figure's alpha, so its
    light rim ran unbroken round the tips and no interior line could open
    them. A mitten with stitching. The dome rule existed because a rounded
    convex end withdrew the outer fingers from the silhouette; each finger
    now has its own tip between notches, so that failure has no surface.

    Still one skin volume (`paint`'s bands on four finger-sized volumes are
    the joint cap), and still 20 units heel to tip. Graded: three webs (the
    outline's reflex vertices), each notch opening AWAY from the wrist and at
    least a keyline block plus margin wide at the tips, webs at least two
    blocks apart (a finger the grid can draw), and the splay itself: the tips
    span at least one block more than the hand at the knuckles. No crease
    volume is painted on the hand at all.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    arms = emitted["arms"]
    assert len(arms) == 2, f"expected two arms, got {len(arms)}"
    for index, arm in enumerate(arms):
        slab, creases, tips = _hand_parts(emitted, arm)
        assert slab, f"arm {index} has no single skin volume on its forearm"
        assert not creases and not tips, (
            f"arm {index} still paints crease volumes on its hand"
        )
        _sx, sy, _sw, sh = slab["snapped"]
        assert sh == pytest.approx(HAND_ALONG_U, abs=1.0), (
            f"arm {index}'s hand is {sh:.1f} heel to tip, not {HAND_ALONG_U}"
        )
        pts = slab["points"]
        webs = _hand_webs(pts)
        assert len(webs) == 3, (
            f"arm {index}'s outline has {len(webs)} web(s): four fingers need three"
        )
        for before, web, after in webs:
            for corner in (before, after):
                assert corner[1] - web[1] >= 0.35 * sh, (
                    f"arm {index}: a notch at {web} does not open toward the tips"
                )
            opening = math.dist(before, after)
            assert opening >= KEYLINE_BLOCK_U + 0.4, (
                f"arm {index}: a notch opens {opening:.2f} units at the tips, "
                f"under a keyline block ({KEYLINE_BLOCK_U:.2f}) plus margin: "
                "the filter closes it and the fingers weld at 1:1"
            )
        xs = sorted(w[1][0] for w in webs)
        assert min(b - a for a, b in zip(xs, xs[1:])) >= 2 * KEYLINE_BLOCK_U, (
            f"arm {index}: webs at {xs} leave a finger under two keyline blocks"
        )
        knuckles = max(w[1][1] for w in webs)
        far = [x for x, y in pts if y >= (knuckles + sy + sh) / 2]
        span, base = max(far) - min(far), _scan_extent(pts, knuckles)
        assert span >= base + KEYLINE_BLOCK_U, (
            f"arm {index}: the tips span {span:.2f} against {base:.2f} at the "
            "knuckles: the fingers are not splayed"
        )


@needs_node
def test_the_hand_carries_on_the_line_of_the_forearm():
    """The hand is straight: palm at the wrist, fingers at the far end.

    This replaces `test_the_fingers_hang_from_the_hands_screen_downward_edge`,
    which graded the pose the user overruled on 2026-09-23. The hand used to
    hang off the wrist at a right angle with its fingers aimed at the floor;
    over the knee that read as a claw rather than as a hand at rest.

    Graded in the forearm's OWN frame, which is what makes it pose-free: the
    bone runs down local +y, so a straight hand is one whose long axis is y,
    whose separations run the same way, and whose fingers are cut from the end
    FURTHEST from the wrist. A separation cut from the heel would put the
    fingers inside the sleeve and a palm on the end -- a hand on backwards.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))

    for index, arm in enumerate(emitted["arms"]):
        slab, _seps, _tips = _hand_parts(emitted, arm)
        webs = _hand_webs(slab["points"]) if slab else []
        assert slab and len(webs) == 3, (
            f"arm {index} has no hand to check; see "
            "test_the_hand_is_one_slab_with_four_splayed_fingers"
        )
        _sx, sy, sw, sh = slab["snapped"]
        assert sh > sw, (
            f"arm {index}'s hand is {sw:.1f} across by {sh:.1f} down the "
            "forearm: it lies ACROSS the bone, so the fingers point off the "
            "side of the arm instead of carrying on its line"
        )
        for before, web, after in webs:
            # Since Sprint 17 #7 a finger gap is a notch in the outline: it
            # has to open AWAY from the wrist, with palm between it and the heel.
            assert before[1] > web[1] and after[1] > web[1], (
                f"arm {index}: the notch at {web} opens toward the wrist -- "
                "the fingers are inside the sleeve and the hand is on backwards"
            )
            assert web[1] > sy, (
                f"arm {index}: a web sits at the heel; there is no palm"
            )


@needs_node
def test_the_fingers_reach_further_than_the_palm_they_hang_from():
    """A prong, not a notch — the rule increment 10 got backwards.

    Measured 2026-09-22 at matched scale against both reference hands: the
    reference spends MORE of the hand's depth on fingers than on palm (about
    1:1.4), so the digits get free of the palm's silhouette and read as four
    separate things. The shipped hand spent 8 units of palm against 6 of
    finger, and at 1:1 that reads as three dark slots scratched into a rounded
    blob — a mitten with stitching.

    This is graded as an inequality rather than as today's 12-against-8,
    because the numbers are art and the rule is not: whatever depth the hand
    ends up with, the cut has to go deeper than what it leaves behind, or
    there are no fingers on this trader no matter how the rest is tuned.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))

    for index, arm in enumerate(emitted["arms"]):
        slab, _seps, _tips = _hand_parts(emitted, arm)
        webs = _hand_webs(slab["points"]) if slab else []
        assert slab and webs, (
            f"arm {index} has no hand to check; see "
            "test_the_hand_is_one_slab_with_four_splayed_fingers"
        )
        _sx, sy, _sw, along = slab["snapped"]
        for _before, web, _after in webs:
            finger = sy + along - web[1]
            palm = web[1] - sy
            assert finger > palm, (
                f"arm {index}: a {along:.1f}-unit hand keeps {palm:.1f} units "
                f"of palm and only {finger:.1f} units of finger. The fingers "
                "are shallower than the palm they hang off, so they are "
                "notches in a dome rather than prongs -- the mitten again."
            )


@needs_node
def test_the_palm_does_not_swell_out_of_the_back_of_the_wrist():
    """The hand is flush with the BACK of the wrist. It is not centred on it.

    A hand wider than the sleeve has to put its extra somewhere, and it goes
    on the floor side. Centring a 16-unit hand on a 12-unit forearm puts two
    units of palm above the wrist's back edge -- and a hand that swells out of
    the top of the arm it hangs from reads as a dislocation, not as a hand.
    Seen from behind on a thigh, the extra on the floor side is the palm's edge
    lying on the leg, which is where a resting hand spreads.

    This test exists because re-centring the hand SURVIVED every other check
    in this file. The anchoring was stated in a comment and graded by
    nothing, which is the shape of defect this redesign keeps finding -- see
    the notes on mutations that survive.

    Graded against the forearm's own painted capsule rather than against
    `ARM.width`, and which local side is the back is read off the forearm's
    rotation in the room rather than assumed, so the rule survives a pose
    that flips the arm over. (It used to read the back off the side the
    fingers hung from; a straight hand's fingers are on neither side.)
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))

    for index, arm in enumerate(emitted["arms"]):
        slab, _seps, _blunt = _hand_parts(emitted, arm)
        capsule = _bone_capsule(emitted["drawn"], arm["foreGid"], emitted["HUMAN"])
        assert slab and capsule, (
            f"arm {index} has no hand to check; see "
            "test_the_hand_is_one_slab_with_four_splayed_fingers"
        )
        sx, _sy, sw, _sh = slab["snapped"]
        cx, _cy, cw, _ch = capsule["snapped"]
        # Local +x rotated into the room; screen y grows downward, so a
        # positive sine means local +x faces the floor and the back is -x.
        floor_on_plus_x = math.sin(arm["foreWorldRotation"]) > 0

        if floor_on_plus_x:
            back, sleeve_back, side = sx, cx, "-x"
            overhangs = back < sleeve_back - 1e-9
        else:
            back, sleeve_back, side = sx + sw, cx + cw, "+x"
            overhangs = back > sleeve_back + 1e-9

        assert not overhangs, (
            f"arm {index}: the floor is on its forearm's "
            f"{'+x' if floor_on_plus_x else '-x'} side, but the hand's {side} "
            f"edge is at {back:.1f} where the sleeve's is at "
            f"{sleeve_back:.1f}. The palm swells out of the back of the wrist "
            "-- the hand is centred on the bone instead of spreading toward "
            "the floor, which reads as a dislocated joint."
        )


def _bone_point(origin, rotation, width, local):
    """A point in a bone's local frame, carried into the room.

    `boneGfx` parks the Graphics at the joint with its pivot at `(w/2, w/2)`,
    and PIXI maps a local point by `origin + R(rotation) * (local - pivot)`.
    """
    lx, ly = local[0] - width / 2, local[1] - width / 2
    c, s = math.cos(rotation), math.sin(rotation)
    return (origin[0] + lx * c - ly * s, origin[1] + lx * s + ly * c)


@needs_node
def test_the_seated_shrug_lifts_the_forearm_at_the_elbow():
    """Sprint 17 #3 (the user's pick, 2026-09-26): `gesture` — dispatched as
    `shrug` and `turn` — used to swing the whole near arm about the SHOULDER
    by `-0.6u`, which carried the hand BACK along the lap (fingertips
    (-54,-11) -> (-18,+4)) while the comment said "one forearm lifts".

    Graded as the rule, not an instance, over the whole phase: the upper arm
    never moves (no shoulder swing — the desk is in the way); at the peak the
    fingertip is at least a CELL higher than at rest; at every phase it has
    risen more than it has come back toward the body (the hand leaves the
    lap, it does not slide along it); and `restAccents` returns the forearm
    to its rest.
    """
    source = _world_source()
    base = _rig_bone_driver(source)
    driver = (
        base[: base.index("const accents = [];")]
        + _js_block(source, "const EASE = {")
        + ";\n"
        + _js_const(source, "HEAD_TRAVEL")
        + "\nfunction setBlink() {}\n"
        + _js_range(source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn")
        + "\n"
        + function_source("character.js", "restAccents")
        + """
        const accents = [];
        seatedRig(new FakeGraphics(), accents);
        for (const g of accents) g.scale = { set() {} };
        // The page's own aliasing (positionCharacters).
        const c = { accents, armNear: accents[0], armFar: accents[1],
                    body: { rotation: 0, x: 0, y: 0 }, head: { rotation: 0, x: 0, y: 0 } };
        const arm = c.armFar, fore = arm.forearm;
        // A point past the wrist on the forearm's axis — where the hand's
        // fingertips are — mapped out through both transforms (PIXI:
        // world = pos + R(rot) * (local - pivot)).
        const map = (g, [x, y]) => {
          const lx = x - g.pivot.x, ly = y - g.pivot.y;
          const cs = Math.cos(g.rotation), sn = Math.sin(g.rotation);
          return [g.x + lx * cs - ly * sn, g.y + lx * sn + ly * cs];
        };
        const tip = () => map(arm, map(fore, [fore.pivot.x, fore.pivot.y + fore.boneLength + 12]));
        const rest = { tip: tip(), upper: arm.rotation };
        const phases = [];
        for (let i = 0; i <= 32; i++) {
          SEATED_ANIMATIONS.shrug(c, i / 32, 1);
          phases.push({ p: i / 32, tip: tip(), upper: arm.rotation });
        }
        // From the PEAK: the cycle ends back at rest on its own (sin(pi) is
        // ~0), so a rest taken there would pass with no reset at all.
        SEATED_ANIMATIONS.shrug(c, 0.5, 1);
        restAccents(c);
        console.log(JSON.stringify({
          rest, phases, depth: arm.depth,
          restored: fore.rotation === fore.restRotation,
        }));
        """  # noqa: E501
    )
    out = _run_node(driver)
    assert out["depth"] == "near", "the shrugging arm must be the one the viewer sees"
    rest_x, rest_y = out["rest"]["tip"]
    moved_upper = [
        ph["p"] for ph in out["phases"] if ph["upper"] != out["rest"]["upper"]
    ]
    assert not moved_upper, f"the shrug swings the upper arm at p={moved_upper[:3]}"
    peak = min(ph["tip"][1] for ph in out["phases"])
    assert rest_y - peak >= 4, f"the fingertip rises only {rest_y - peak:.1f} units"
    # An arc about the elbow carries the tip a little back near the top, off
    # the lap; what the old swing did was slide it back ALONG the lap (x +36
    # while y went DOWN 15). So at every phase the hand must have risen more
    # than it has come back.
    slid = [
        ph for ph in out["phases"]
        if ph["tip"][0] - rest_x > 0 and ph["tip"][0] - rest_x >= rest_y - ph["tip"][1]
    ]
    assert not slid, f"the hand slides back along the lap: {slid[:2]}"
    assert out["restored"], "restAccents leaves the forearm lifted after a shrug"


@needs_node
def test_the_near_forearm_rests_on_the_lap():
    """The forearm lies ON the near thigh, and the hand lies there with it.

    The user's call on 2026-09-23, closing the pose question increment 12 left
    open: the arm rests on the lap. Until then the forearm went "forward along
    the armrest" -- an armrest this plate does not paint on the near side --
    and hung six units of clear room above the thigh, with the hand clawing
    down at the knee.

    A BRACKET, so it can fail from both ends. The floor-side edge of the
    forearm at the wrist, and of the hand at its fingertips, must each sit
    between the near thigh's top edge and its centreline: above the top edge
    is the old float, below the centreline is an arm sunk THROUGH the leg.
    And the fingertips may not run off the end of the knee -- a hand past the
    kneecap is hanging off the lap, not resting on it.

    The ORDER is graded too, because it is what makes "on" readable: the
    near arm composites in front of the torso (`depthOrder`) and the legs do
    not, so a forearm lying on the thigh draws over it rather than into it.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    bones = emitted["bones"]
    near = [a for a in emitted["arms"] if a["depth"] == "near"]
    assert len(near) == 1, f"expected one near arm, got {len(near)}"
    arm = near[0]
    # Legs are built far side first, three bones each, so the near thigh is
    # the first bone of the second chain.
    thigh = bones[3]
    assert thigh["depth"] != "near", (
        "the near thigh composites in front of the torso group, so it would "
        "paint OVER a forearm resting on it"
    )

    def end(bone_origin, rotation, length):
        return (
            bone_origin[0] - math.sin(rotation) * length,
            bone_origin[1] + math.cos(rotation) * length,
        )

    hip = (thigh["x"], thigh["y"])
    knee = end(hip, thigh["rotation"], thigh["length"])
    half = thigh["width"] / 2
    # The thigh's TOP is read off the outline it is drawn with, never off
    # `centre - width/2`: a limb tapers toward the knee and bows up at the
    # quad (increment 20), so a constant half-width passes a hand hovering
    # over the real edge near the kneecap.
    assert thigh["outline"] and arm["foreOutline"], (
        "the near thigh and forearm carry no drawn outline to grade the lap "
        "against; see test_a_limb_is_an_outline_that_tapers_into_the_next_one"
    )
    thigh_room = [
        _bone_point(hip, thigh["rotation"], thigh["width"], p)
        for p in thigh["outline"]
    ]

    def thigh_top(x):
        span = _convex_span(thigh_room, x, axis=0)
        assert span, f"x={x:.1f} is off the end of the near thigh"
        return span[0]

    def along_thigh(x):
        return (x - hip[0]) / (knee[0] - hip[0])

    def thigh_centre(x):
        return hip[1] + along_thigh(x) * (knee[1] - hip[1])

    elbow = end((arm["x"], arm["y"]), arm["rotation"], arm["length"])
    r = arm["foreWorldRotation"]
    fw = arm["foreWidth"]
    # The forearm's floor-side edge at the wrist, off its drawn outline too:
    # it narrows toward the wrist, so the capsule's edge is no longer there.
    wrist_y = arm["foreLength"] + fw / 2
    across = _convex_span(arm["foreOutline"], wrist_y)
    floor_x = across[1] if math.sin(r) > 0 else across[0]
    wrist_under = _bone_point(elbow, r, fw, (floor_x, wrist_y))

    slab, _seps, _tips = _hand_parts(emitted, arm)
    assert slab, "the near arm has no hand; see test_the_hand_is_a_slab..."
    sx, sy, sw, sh = slab["snapped"]
    hand_floor_x = sx + sw if math.sin(r) > 0 else sx
    tip_under = _bone_point(elbow, r, fw, (hand_floor_x, sy + sh))

    for name, (px, py) in (("wrist", wrist_under), ("fingertips", tip_under)):
        top, centre = thigh_top(px), thigh_centre(px)
        assert py >= top - 1e-9, (
            f"the underside of the near {name} is at y={py:.1f}, above the "
            f"thigh's top edge at {top:.1f}: the arm hovers "
            f"{top - py:.1f} units over the lap instead of resting on it"
        )
        assert py <= centre + 1e-9, (
            f"the underside of the near {name} is at y={py:.1f}, below the "
            f"thigh's centreline at {centre:.1f}: the arm has sunk through "
            "the leg rather than lying on it"
        )

    reach = along_thigh(tip_under[0])
    assert 0 < reach <= 1 + half / math.dist(hip, knee), (
        f"the near fingertips land {reach:.2f} of the way from hip to knee: "
        "past the end of the kneecap the hand is hanging off the lap"
    )


@needs_node
def test_a_limb_is_an_outline_that_tapers_into_the_next_one():
    """A thigh, a shin, an upper arm and a forearm are LIMBS, not capsules.

    Increment 20, the user's catch: "the knee, where the wider thigh meets
    the shin in a square step; the forearm and cuff, which are still a slab;
    and the flat top of the thigh". A capsule is one width end to end, so a
    21-unit thigh ended on a 16-unit shin in a notch, and every long edge was
    a ruler line. Three rules, all pose-free, so a re-measured chair or a new
    arm angle still answers to them:

    1. At a joint INSIDE a garment (knee, elbow) the parent's width at its far
       end is the child's width at its start -- a curve, not a step. (The
       ankle is a hem over a shoe, where a step is the picture.)
    2. No slab: each of these bones is at least 1.5 units narrower at one end.
    3. The thigh's up-facing edge bows proud of the straight line between its
       two ends -- the quad -- while its underside, on the cushion, does not.

    And every outline is convex with no zero turn, which is what keeps
    `litPath`'s bands inside it (`test_no_path_band_leaves_its_outline`).
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    bones, arms = emitted["bones"], emitted["arms"]
    chains = []
    for start in (0, 3):
        thigh, shin = bones[start], bones[start + 1]
        chains.append(("knee", thigh, shin))
    for arm in arms:
        upper = {"outline": arm["outline"], "width": arm["width"],
                 "length": arm["length"]}
        fore = {"outline": arm["foreOutline"], "width": arm["foreWidth"],
                "length": arm["foreLength"]}
        chains.append(("elbow", upper, fore))

    def width_at(bone, y):
        span = _convex_span(bone["outline"], y)
        assert span, f"no outline at y={y}"
        return span[1] - span[0]

    def ends(bone):
        c = bone["width"] / 2
        return width_at(bone, c), width_at(bone, c + bone["length"])

    for joint, parent, child in chains:
        for name, bone in ((f"{joint} parent", parent), (f"{joint} child", child)):
            pts = bone["outline"]
            assert pts, f"the {name} is still a capsule, not a drawn outline"
            n = len(pts)
            turns = [
                (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                for a, b, c in ((pts[i], pts[(i + 1) % n], pts[(i + 2) % n])
                                for i in range(n))
            ]
            assert all(t > 1e-9 for t in turns) or all(t < -1e-9 for t in turns), (
                f"the {name} outline is not strictly convex; its bands would "
                "leak through the concavity"
            )
        parent_end = ends(parent)[1]
        child_start = ends(child)[0]
        # Half a unit, under one screen pixel at CAST_SCALE 1.5: the hull's
        # tangent meets the smaller disc a little behind its centre, so the
        # width measured AT the joint runs ~0.4 over the disc's. The step this
        # replaced was 4.4 units.
        assert abs(parent_end - child_start) <= 0.5, (
            f"at the {joint} the parent ends {parent_end:.2f} wide and the child "
            f"starts {child_start:.2f} wide: a {abs(parent_end - child_start):.2f}"
            "-unit square step where a joint should be one curve"
        )

    slabs = [("thigh", bones[i]) for i in (0, 3)] + [("shin", bones[i]) for i in (1, 4)]
    slabs += [("forearm", {"outline": a["foreOutline"], "width": a["foreWidth"],
                           "length": a["foreLength"]}) for a in arms]
    for name, bone in slabs:
        a, b = ends(bone)
        assert abs(a - b) >= 1.5, (
            f"a {name} is {a:.2f} wide at one end and {b:.2f} at the other: "
            "a constant-width slab, not a limb"
        )

    for thigh in (bones[0], bones[3]):
        c, length = thigh["width"] / 2, thigh["length"]
        (lo0, hi0), (lo1, hi1) = (
            _convex_span(thigh["outline"], y) for y in (c, c + length)
        )
        # Which local side is UP: local +x lands on screen at (cos r, sin r).
        up_is_plus = math.sin(thigh["rotation"]) < 0
        proud = {True: 0.0, False: 0.0}
        for k in range(1, 20):
            t = k / 20
            lo, hi = _convex_span(thigh["outline"], c + length * t)
            proud[True] = max(proud[True], hi - (hi0 + t * (hi1 - hi0)))
            proud[False] = max(proud[False], (lo0 + t * (lo1 - lo0)) - lo)
        up, down = proud[up_is_plus], proud[not up_is_plus]
        assert up >= 2, (
            f"the thigh's top stands only {up:.2f} proud of the line between "
            "its ends: a flat top, not a quad"
        )
        assert down <= 0.5, (
            f"the thigh's underside bows {down:.2f} out of line: it is sitting "
            "on the cushion and should run flat along it"
        )


@needs_node
def test_the_sleeve_laps_over_the_wrist_as_a_cuff():
    """The sweater's cuff lies OVER the heel of the hand, and only the heel.

    Increment 20 ("the forearm and cuff are still a slab"): the hand was
    painted over the sleeve, so the join was the palm's own straight heel
    edge laid across a constant-width slab. Now the sleeve is painted after
    the hand and its flattened end laps the palm in a curve.

    A bracket, both ends: the sleeve must reach past the heel (or the hand is
    pasted on again), and must stop well short of the finger separations (or
    it swallows the palm and the hand becomes a fist of fingers).
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    drawn, palette = emitted["drawn"], emitted["HUMAN"]
    fingers = json.loads(_js_const(_world_source(), "HAND_OUTLINE").split("=", 1)[1]
                         .strip().rstrip(";"))
    along = max(y for _, y in fingers)
    for index, arm in enumerate(emitted["arms"]):
        on_fore = [d for d in drawn if d["gid"] == arm["foreGid"]]
        order = [d["fill"] for d in on_fore]
        hand = next(d for d in on_fore if d["fill"] == palette["skin"])
        sleeve = _bone_capsule(drawn, arm["foreGid"], palette)
        assert order.index(palette["sweater"]) > order.index(palette["skin"]), (
            f"arm {index}: the sleeve is painted before the hand, so the hand "
            "lies over it and the wrist is the palm's straight heel edge"
        )
        heel = min(y for _, y in hand["points"])
        cuff = max(y for _, y in sleeve["points"])
        # The fingers start at the webs (Sprint 17 #7: notches, not creases).
        first_finger = min(web[1] for _, web, _ in _hand_webs(hand["points"]))
        overlap = cuff - heel
        assert overlap >= 1, (
            f"arm {index}: the cuff ends {overlap:.2f} units past the heel -- "
            "it does not reach over the hand"
        )
        # And the end is a CURVE: it stands proud of the wrist's own line
        # (the end disc's centre) by at least 1.5 units. A cuff cut flat
        # across the wrist is the straight slab edge this replaced.
        wrist_line = arm["foreWidth"] / 2 + arm["foreLength"]
        assert cuff - wrist_line >= 1.5, (
            f"arm {index}: the cuff bows only {cuff - wrist_line:.2f} past the "
            "wrist -- a flat end, the slab edge again"
        )
        # Half a CELL of palm must show between the cuff and the first web
        # between two fingers. (The near hand's origin snaps 1.5 units back up the
        # bone, so its cuff covers 6 of 8 palm units -- shot, and it reads as
        # a hand leaving a sleeve. The line that matters is the fingers.)
        assert cuff <= first_finger - 2, (
            f"arm {index}: the cuff reaches y={cuff:.2f}, within 2 units of the "
            f"finger webs at {first_finger:.2f} (heel {heel:.2f}); the "
            f"hand ({along} long) is swallowed by its sleeve"
        )


@needs_node
def test_nothing_blunt_is_painted_at_the_fingertips():
    """The fingertips end on one flat line, and that is CLOSED, not pending.

    The reference staggers its four tips by 1-3 px and this grid cannot: a
    cut's x snaps to the CELL like every coordinate here, so the smallest
    step available is 4 units -- about two finger widths at the size this is
    seen. The stagger was built anyway and shot, because the cost of being
    wrong about art is a screenshot.

    It reproduced the JOINT CAP, for the third time in this redesign. A 4x4
    crease volume takes `paint`'s three banded insets and comes out a dark
    square with internal structure, so the two outer fingers read as stubs
    wearing caps and the count drops from four to "three and some debris".
    Worse, it was legible only against the chair and invisible against the
    dark room -- a silhouette that depends on its backdrop.

    Since Sprint 17 #7 the fingers are the outline's own notches and no crease
    is painted on the hand. This test used to read the blunt list of
    `_hand_parts`, which that change left empty by construction, so it could
    not fail (found in the S17 review, closed in Sprint 18 #51). It now grades
    the free length of the fingers, from the webs down and one CELL past the
    tips, directly and by FILL-BLIND geometry: no volume on the forearm reaches
    into it but the hand itself and the hand's own contact shadow (the
    outline in the contact colour, shifted sideways). A blunt square at the
    tips is the failure whatever colour it is painted in, and this fails for
    any future one. It first insists on having seen the hand there, so an empty
    set cannot pass it.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    arms = emitted["arms"]
    assert len(arms) == 2, f"expected two arms, got {len(arms)}"

    for index, arm in enumerate(arms):
        slab, _seps, _tips = _hand_parts(emitted, arm)
        assert slab, (
            f"arm {index} has no hand to check; see "
            "test_the_hand_is_one_slab_with_four_splayed_fingers"
        )
        webs = _hand_webs(slab["points"])
        assert len(webs) == 3, f"arm {index}: {len(webs)} web(s), not three"
        sx, sy, sw, sh = slab["snapped"]
        # Forearm-local, and one CELL wider than the hand on both sides and
        # past the tips: a cap stuck on the end of a finger is still at the
        # fingertips. From the shallowest web down, so every finger's free
        # length is inside it.
        zone_x = (sx - CELL_U, sx + sw + CELL_U)
        zone_y = (min(web[1] for _before, web, _after in webs), sy + sh + CELL_U)
        assert zone_y[0] < sy + sh, f"arm {index}: no finger length below the webs"

        def in_zone(d):
            x, y, w, h = d["snapped"]
            return (x < zone_x[1] and x + w > zone_x[0]
                    and y < zone_y[1] and y + h > zone_y[0])

        def is_hand_shadow(d):
            """The hand's outline in the contact colour, moved sideways only."""
            pts = d.get("points") or []
            if (d is slab or d["shape"] != "path" or len(pts) != len(slab["points"])
                    or d["fill"] != emitted["HUMAN"].get("contact")):
                return False
            moves = [(p[0] - q[0], p[1] - q[1]) for p, q in zip(pts, slab["points"])]
            dx, dy = moves[0]
            return (abs(dx) > 1e-6 and abs(dy) < 1e-6
                    and all(math.dist(m, moves[0]) < 1e-6 for m in moves))

        in_reach = [
            d for d in emitted["drawn"]
            if d["gid"] == arm["foreGid"] and in_zone(d)
        ]
        # The set examined is not empty: the zone must see the hand itself.
        # The contact shadow is graded elsewhere; here there is at most one of
        # it, and the slab is not its own shadow (a zero shift is refused
        # above), so a second copy of the outline is `extra`.
        assert slab in in_reach, f"arm {index}: the zone does not even see the hand"
        shadows = [d for d in in_reach if is_hand_shadow(d)]
        assert len(shadows) <= 1, (
            f"arm {index}: {len(shadows)} sideways copies of the hand outline "
            "in the contact colour under it, not one contact shadow"
        )
        extra = [d for d in in_reach if d is not slab and d not in shadows]
        assert not extra, (
            f"arm {index} paints {len(extra)} volume(s) over its fingers besides "
            f"the hand and its shadow: "
            f"{[(d['shape'], hex(d['fill']), d['snapped']) for d in extra]}. "
            "The fingers are the outline's notches. Anything else there that is "
            "dark and square enough to take `paint`'s insets is the joint cap "
            "again, and at the fingertips it costs the digit count."
        )
