"""World page checks: Task 7: the trader's body: seat, volumes, colours and matte.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import math

from _wp_helpers import (
    _bone_capsule,
    _inside_convex,
    _js_const,
    _relative_luminance,
    _rig_bone_driver,
    _run_node,
    _seated_rig_run,
    _shading_prelude,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)


def _seat_outline(seat) -> list[tuple[float, float]]:
    """A seat volume as the outline it draws, whatever primitive drew it.

    A `litPath` hands over its points. A rounded rect is sampled round its
    four corner arcs, so the rules below grade a SHAPE rather than which
    helper made it — and the rect the seat used to be can be put back and
    watched fail them.
    """
    if seat["pts"]:
        return [tuple(p) for p in seat["pts"]]
    x, y, w, h = seat["rect"]
    r = seat["radius"]
    corners = [(x + w - r, y + h - r, 0), (x + r, y + h - r, 90),
               (x + r, y + r, 180), (x + w - r, y + r, 270)]
    return [
        (cx + r * math.cos(math.radians(a0 + k * 15)),
         cy + r * math.sin(math.radians(a0 + k * 15)))
        for cx, cy, a0 in corners for k in range(7)
    ]


@needs_node
def test_the_seated_figure_sits_on_a_seat_not_on_the_ball_of_a_thigh():
    """His hips are a jeans SEAT under the sweater, the rear thigh's round
    hip end stays inside it, and the seat is a BUTTOCK — flat where it sits,
    round where it leaves the chair back — not a box.

    With no seat, the hips were whatever the thighs' capsule ends made of
    them: the sweater's rounded bottom corners cut the back away, and the far
    thigh's hip cap — a disc half the thigh's width round the hip joint —
    filled the notch as a ball bulging out under the chair back. The user's
    word for it was "fix his butt". Increment 17 fixed it with a r4 rect,
    and the user's next word was "I don't like how the torso connects to the
    ass": below the backrest the rect showed as a plank with a square rear
    corner, a stick of a torso planted on it.

    So this grades rules rather than the one pose, on the seat's OUTLINE
    (`_seat_outline`, so a rect and a path answer the same questions):

    * every thigh whose hip sits BEHIND the body's centre (the deeper one,
      drawn first) has its whole hip cap inside the seat. The near thigh is
      exempt: its cap is the top of the lap, and the lap is supposed to show;
    * the seat is flat underneath across at least 40% of its width, because
      it is sitting on something;
    * the corner at the BACK and the bottom is rounded by at least two
      CELLs on both axes: the rear reaches its furthest point well above the
      cushion, and the bottom's last point stands well in from it. A CELL is
      what `litRect` rounds a slab by; a buttock is rounder than a slab.
      Which side is the back is read off the legs — the knees go forward.
    * and the seat stays with the hips when the torso breathes.
    """
    emitted = _seated_rig_run()
    jeans = emitted["HUMAN"]["jeans"]
    cell = emitted["CELL"]
    seats = [
        d for d in emitted["drawn"]
        if d["fill"] == jeans and d["host"] not in ("leg", "child")
    ]
    assert seats, (
        "nothing but the legs wears jeans: his hips are the thighs' round ends"
    )
    for seat in seats:
        # `breathe` moves `body.y` a whole CELL; the thighs never move. A
        # seat on the torso lifts off them and shows the ball every breath.
        assert seat["host"] == "seat", (
            f"the seat is painted on {seat['host']!r}, which moves while the "
            "thighs under it stay put"
        )
    assert len(seats) == 1, f"expected one seat volume, found {len(seats)}"
    outline = _seat_outline(seats[0])
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    width = max(xs) - min(xs)

    ends = [tuple(bone["end"]) for bone in emitted["legs"]]
    thighs = [
        bone for bone in emitted["legs"]
        if not any(math.dist(bone["start"], e) < 0.01 for e in ends)
    ]
    assert len(thighs) == 2, f"expected two thighs, found {len(thighs)}"
    rear = [t for t in thighs if t["start"][1] < 0]
    assert rear, "no thigh has its hip behind the body's centre to grade"
    for thigh in rear:
        hx, hy = thigh["start"]
        r = thigh["width"] / 2
        rim = [
            (hx + r * math.cos(a), hy + r * math.sin(a))
            for a in (i * math.tau / 72 for i in range(72))
        ]
        outside = [
            (round(px, 1), round(py, 1)) for px, py in rim
            if not _inside_convex(outline, px, py)
        ]
        assert not outside, (
            f"the rear thigh's hip cap (centre {hx:.1f},{hy:.1f}, r {r:.1f}) "
            f"pokes out of the seat at {outside[:4]}: that is the ball under "
            "the chair back"
        )

    bottom = max(ys)
    flat = [x for x, y in outline if abs(y - bottom) < 0.01]
    assert max(flat) - min(flat) >= 0.4 * width, (
        f"the seat is flat for {max(flat) - min(flat):.1f} of {width:.1f}: a "
        "pelvis sitting on a cushion is flat underneath, not a ball"
    )

    # The back is the side the knees are NOT on.
    forward = sum(t["end"][0] - t["start"][0] for t in thighs)
    back = -1 if forward > 0 else 1
    rear_x = max(back * x for x in xs)
    rear_ys = [y for x, y in outline if abs(back * x - rear_x) < 0.01]
    assert bottom - max(rear_ys) >= 2 * cell, (
        f"the seat's rear runs straight down to {max(rear_ys):.1f}, "
        f"{bottom - max(rear_ys):.1f} above the cushion: a box's back, not a "
        "buttock's"
    )
    assert rear_x - max(back * x for x in flat) >= 2 * cell, (
        f"the seat's flat underside runs to within "
        f"{rear_x - max(back * x for x in flat):.1f} of its rear: a square "
        "corner sitting on the cushion"
    )


@needs_node
def test_the_seated_figure_paints_every_volume_in_its_own_colour():
    """Every volume of the trader is `keepFill` — which is now what decides he
    carries no outline, so it is worth grading directly.

    This replaces `test_only_the_ends_of_a_limb_carry_the_outline`, which
    encoded the PREVIOUS policy (thigh rimmed / shin `noRim` / shoe rimmed, and
    the same for the arm). That policy is gone: `paint` gives a `keepFill`
    volume no rim at all, so "the ends keep theirs" is no longer true and the
    old assertion could only fail. See `test_a_person_is_not_outlined` for the
    rule and the measurements behind it.

    What still needs grading here is the half that rule DEPENDS on: the rig
    paints itself in authored colours rather than in the mood's `BODY_FILL`.
    A volume that forgot `keepFill` would silently take a rim back, and it
    would take it back on a LIMB, which is exactly where the die-cut read was
    worst. Both limbs are still read in threes so the check keeps naming the
    part that broke.
    """
    source = _world_source()
    emitted = _run_node(_rig_bone_driver(source))
    bones, arms = emitted["bones"], emitted["arms"]
    drawn, palette = emitted["drawn"], emitted["HUMAN"]

    assert len(bones) == 6, (
        f"expected two legs of three bones, got {len(bones)}: this test reads "
        "them in threes and a change to the leg's bone count invalidates that"
    )
    assert len(arms) == 2, f"expected two arms carrying a forearm, got {len(arms)}"

    chains = []
    for leg, start in enumerate((0, 3)):
        thigh, shin, shoe = bones[start : start + 3]
        chains.append(
            (
                f"leg {leg}",
                ("thigh", _bone_capsule(drawn, thigh["gid"], palette)),
                ("shin", _bone_capsule(drawn, shin["gid"], palette)),
                ("shoe", _bone_capsule(drawn, shoe["gid"], palette)),
            )
        )
    for side, arm in enumerate(arms):
        # The hand is not a bone: it is painted INTO the forearm, after the
        # sleeve, so it is the skin-coloured volume sharing that Graphics.
        hand = next(
            (
                d
                for d in drawn
                if d["gid"] == arm["foreGid"] and d["fill"] == palette["skin"]
            ),
            None,
        )
        chains.append(
            (
                f"arm {side}",
                ("upper arm", _bone_capsule(drawn, arm["gid"], palette)),
                ("forearm", _bone_capsule(drawn, arm["foreGid"], palette)),
                ("hand", hand),
            )
        )

    for limb, (outer_name, outer), (mid_name, mid), (end_name, end) in chains:
        for name, volume in ((outer_name, outer), (mid_name, mid), (end_name, end)):
            assert volume, f"{limb}: no {name} volume is painted at all"

        for name, volume in (
            (outer_name, outer),
            (mid_name, mid),
            (end_name, end),
        ):
            assert volume["opts"].get("keepFill"), (
                f"{limb}: the {name} is not painted `keepFill`, so it takes "
                "the mood as its fill and -- because `paint` keys the outline "
                "off exactly that flag -- takes a cream keyline back with it. "
                "A person is painted in skin, hair, sweater and jeans; only a "
                "market glyph is painted in the mood."
            )


@needs_node
def test_a_person_is_not_outlined():
    """`paint` strokes no rim for a `keepFill` volume, and still strokes one
    for a volume that takes the mood as its fill.

    This is the rim POLICY, graded at the mechanism rather than at the call
    sites -- which is the lesson increment 6 taught when it restated the option
    beside the new arms instead of the rule, and the forearm shipped outlined.

    `keepFill` is not a proxy chosen here; it is the page's own definition of
    "a volume of a person" -- "`keepFill` is the human's exemption, and it
    exists because a person is not one colour". The machine head takes the
    other branch (`paint(skull, litCircle(0, 0, 28), BODY_FILL)`) and keeps its
    rim, as every market glyph does: a glyph is a shape that needs an edge
    against a busy room, and a person is not.

    WHY the human's rim goes, measured on the delivered frame rather than
    argued (vault `Docs/character-redesign.md`, increment 8):

    * The rim was the human's only COLOUR mood channel, and that channel is
      constant in the shipped configuration: `react()` routes a mood to the
      trader only from `trader_*` events, which come only from the opt-in
      freqtrade sidecar, and `draw(state)` re-pins the trader to `"idle"` on
      every state update. Mood still reaches the figure through the other two
      of the brief's three channels -- face and posture -- which this does not
      touch.
    * What the rim actually delivered was the LAMP, not the mood:
      `rimStyle` mixes every rim 30% toward `LIGHT.warmth` (`#f0a848`), so the
      trader's edge measured hue 26 deg / sat 0.16 whatever the mood, against
      authored tints of sat 0.31-1.00.
    * At 1:1 viewer scale the unrimmed figure reads as a painted person and the
      rimmed one as an assembly of outlined tubes -- the die-cut sticker read
      KI-051 exists to remove. The lit/shade bands were always doing the
      separating; the rim competed with them.

    This also dissolves the per-END defect the cap was invented for: with no
    rim on the human there is no keyline to overhang the knee, and no reason to
    paint a disc over the joint (which read as a ball joint and made the trader
    a wooden mannequin).
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0x8899aa;\n"
        + "const BODY_RIM = { width: 1.5, color: 0xffffff, alignment: 1 };\n"
        + _js_const(source, "LIGHT")
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\n"
        + _shading_prelude(source)
        + """
        // A rim is the ONE thing drawn with `stroke`; every band is a `fill`.
        // So counting strokes counts rims, without this test having to know
        // how `rimStroke` builds its path.
        let strokes = [];
        class FakeGraphics {
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          fill() { return this; }
          stroke(style) { strokes.push(style ?? null); return this; }
        }
        const run = (opts) => {
          strokes = [];
          paint(new FakeGraphics(), litRect(0, 0, 20, 40, 10),
                HUMAN.sweater, 0x223344, opts);
          const rect = strokes.length;
          strokes = [];
          paint(new FakeGraphics(), litCircle(0, 0, 20),
                HUMAN.skin, 0x223344, opts);
          return { rect, circle: strokes.length };
        };
        console.log(JSON.stringify({
          person: run({ keepFill: true }),
          glyph: run(undefined),
          // The interior exemption still has to work for the glyph path.
          glyphInner: run({ noRim: true }),
        }));
        """
    )
    out = _run_node(driver)

    for shape in ("rect", "circle"):
        assert out["person"][shape] == 0, (
            f"a keepFill {shape} volume still strokes a rim "
            f"({out['person'][shape]} of them). A person is not outlined: the "
            "figure's edge is carried by the lit/shade bands, and a keyline "
            "over them is the die-cut sticker read."
        )
        assert out["glyph"][shape] == 1, (
            f"a plain {shape} volume has lost its rim. This increment takes "
            "the outline off the HUMAN, not off the market glyphs and the "
            "model -- a glyph needs an edge against a busy room."
        )
        assert out["glyphInner"][shape] == 0, (
            f"`noRim` stopped working for a plain {shape} volume. The "
            "interior exemption is still what the model's own volumes use."
        )


@needs_node
def test_a_matte_volume_takes_no_lamp_band_even_after_a_mood_change():
    """`matte` drops the lit rung, and SURVIVES `repaint`.

    Measured before it was believed (vault `Docs/character-redesign.md`,
    increment 9; re-runnable as `scripts/measure_lit_band.py`). `shade` mixes
    toward `LIGHT.warmth` by an ABSOLUTE 0.3 for the lit rung, so every cool
    volume's lit band lands within 5 degrees of the lamp's own hue (34 deg):
    the sweater drifts 180, the jeans 169, the shoes 164. Predicted and then
    confirmed off a live frame -- `shoes.lit` `#655340` and `skin.shade`
    `#886955`, both exact.

    The shoes are where that stops being a look and becomes a defect: they
    author at hue 227 and land at 31, which is 4 degrees off skin's OWN
    authored hue, so the trader appears to be wearing slippers. The near foot
    measured 327px of warm wash against 150px of authored `#2a2e3c` -- 3.4:1.

    Value lift is NOT the fault and must not be blamed later: the hair lifts
    0.29 -> 0.49, a LARGER gain than the shoes' 0.24 -> 0.40, and reads fine,
    because it drifts 8 degrees rather than 164. The fault is a value lift onto
    a hue the volume never authored. That is also why darkening `HUMAN.shoes`
    is the wrong fix -- it lowers the band and leaves it at hue 31 -- and the
    A/B frame refused it exactly as the table predicted.

    The second half of this test is the one that would rot silently. `repaint`
    rebuilds its options field by field (`{ keepFill, noRim, matte }`), so it
    is a WHITELIST: an option it does not name is dropped the next time a mood
    is applied. `matte` was in fact lost this way when first written -- the A/B
    shot came back pixel-identical to the shipped figure -- because `draw()`
    re-pins the trader to `"idle"` on every update and repaints him. Anything
    added to `paint`'s options from here needs a line in `repaint` and a line
    in this test.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0x8899aa;\n"
        + "const BODY_RIM = { width: 1.5, color: 0xffffff, alignment: 1 };\n"
        + _js_const(source, "LIGHT")
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\n"
        + _shading_prelude(source)
        + function_source("shading.js", "repaint")
        + "\n"
        + """
        // Every band is a `fill`; the rim is the one `stroke`. Recording the
        // fills is therefore recording the bands, in draw order.
        let fills = [];
        class FakeGraphics {
          constructor() { this.children = []; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          stroke() { return this; } clear() { return this; }
          fill(c) { fills.push(c && c.color !== undefined ? c.color : c); return this; }
        }
        const run = (opts) => {
          const g = new FakeGraphics();
          fills = [];
          paint(g, litRect(0, 0, 20, 40, 10), HUMAN.shoes, 0x223344, opts);
          const painted = fills.slice();
          // What `applyMood` does on every single state update.
          fills = [];
          repaint(g, 0x8899aa, 0x223344);
          return { painted, repainted: fills.slice() };
        };
        console.log(JSON.stringify({
          matte: run({ keepFill: true, matte: true }),
          plain: run({ keepFill: true }),
          lamp: shade(HUMAN.shoes, rampLevel("lit")),
          authored: HUMAN.shoes,
        }));
        """
    )
    out = _run_node(driver)
    lamp, authored = out["lamp"], out["authored"]

    assert lamp != authored, (
        "the lit rung has stopped moving the shoe colour at all, so this test "
        "can no longer tell a matte volume from a lit one. Check `LIGHT.ramp`."
    )
    for phase in ("painted", "repainted"):
        assert lamp not in out["matte"][phase], (
            f"a matte volume took the lamp's band ({lamp:#08x}) when {phase}. "
            "The shoes author at hue 227 and this band lands at 31 -- 4 "
            "degrees off skin -- which is the whole of the slipper read."
        )
        assert authored in out["matte"][phase], (
            f"a matte volume lost its authored colour when {phase}. Dropping "
            "the lit rung means falling back to the base rung, not skipping "
            "the band: the shoe still needs its brightest face painted."
        )
        assert lamp in out["plain"][phase], (
            f"a plain volume lost the lamp's band when {phase}. This increment "
            "takes the warm band off the SHOES, not off the room -- `shade` is "
            "shared with every glyph, the model robot and world/visuals.py."
        )


@needs_node
def test_everything_the_trader_wears_is_matte_and_only_his_skin_takes_the_lamp():
    """Every volume of the seated rig is matte except skin.

    Increment 9 scoped `matte` to the shoe and let the sweater and jeans keep
    the lamp's band, judging "a warm sheen at roughly their own brightness"
    to read. Increment 15 refused it off the 1:1 frame: the lit rung mixes
    0.45 toward `#f0a848`, which turns grey-blue cloth tan, and the band came
    out as a skin-coloured ellipse on the sleeve, the thigh and the shin --
    knee pads and holes, not light. The reference
    (`Docs/char-redesign-reference/ref-trader.png`) lights every garment within
    its own hue and keeps the warm band for skin.

    Graded as a rule over EVERY volume rather than bone by bone, for the
    reason increment 6 taught: a rule restated per limb is a rule the next
    limb gets wrong. So a new garment that forgets `matte` fails here, and so
    does a hand or a neck that takes it.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    drawn, human = emitted["drawn"], emitted["HUMAN"]

    skin = [v for v in drawn if v["fill"] == human["skin"]]
    worn = [v for v in drawn if v["fill"] != human["skin"]]
    assert skin and len(worn) >= 8, (
        f"found {len(skin)} skin and {len(worn)} other volumes; expected a "
        "neck and a hand of skin and at least torso, collar, two arms, two "
        "thighs, two shins and two shoes of cloth. The driver lost the rig."
    )
    for v in worn:
        assert v["opts"].get("matte") and v["opts"].get("keepFill"), (
            f"a {v['shape']} at {v['at']} in {v['fill']:#08x} takes the lamp's "
            "band: a grey-blue garment's lit rung lands tan and reads as a "
            "patch of skin. Paint it `cloth`/`clothInner`."
        )
    for v in skin:
        assert not v["opts"].get("matte"), (
            f"the skin at {v['at']} went matte. Skin is the one material the "
            "warm band is right for -- a matte hand is a grey glove."
        )


@needs_node
def test_the_forearm_casts_a_contact_shadow_on_the_thigh():
    """Where the forearm lies on the lap, a band of shadow separates them.

    The 1:1 evaluation (2026-09-24): sweater, forearm and thigh read as ONE
    blue-grey mass, and it is not a value problem -- our sweater/jeans gap
    already exceeds the reference's (`#435e71`/`#3b5562`). What the reference
    has is an EDGE where the arm crosses the leg. So the forearm paints its
    own silhouette, shifted toward the FLOOR side, in `HUMAN.contact` BEFORE
    the hand and the sleeve: they cover all of it but a sliver on the thigh
    below them, which is exactly a contact shadow, and it moves with the arm
    because it is the arm's own Graphics.
    """
    emitted = _run_node(_rig_bone_driver(_world_source()))
    drawn, human = emitted["drawn"], emitted["HUMAN"]
    contact = human["contact"]
    assert _relative_luminance(contact) < _relative_luminance(human["jeans"]) * 0.8, (
        f"the contact shadow {contact:#08x} is not darker than the jeans it falls on"
    )
    for arm in emitted["arms"]:
        on_fore = [(i, d) for i, d in enumerate(drawn) if d["gid"] == arm["foreGid"]]
        shadows = [(i, d) for i, d in on_fore if d["fill"] == contact]
        assert shadows, "the forearm casts no contact shadow"
        first_cover = min(i for i, d in on_fore
                          if d["fill"] in (human["skin"], human["sweater"]))
        assert max(i for i, _ in shadows) < first_cover, (
            "the contact shadow is painted over the hand or the sleeve"
        )
        floor = 1 if math.sin(arm["foreWorldRotation"]) > 0 else -1
        outline = arm["foreOutline"]
        sleeve_shadow = [d for _, d in shadows if len(d["points"]) == len(outline)]
        assert sleeve_shadow, "no shadow carries the sleeve's own outline"
        shifts = {(round(q[0] - o[0], 6), round(q[1] - o[1], 6))
                  for q, o in zip(sleeve_shadow[0]["points"], outline)}
        assert len(shifts) == 1, f"the shadow is not the sleeve translated: {shifts}"
        (dx, dy), = shifts
        assert dy == 0 and 2 <= dx * floor <= 6, (
            f"the shadow is shifted ({dx}, {dy}); it must fall 2-6 units toward "
            f"the floor side ({floor:+d} local x), onto the thigh"
        )


@needs_node
def test_the_hand_in_the_lap_sits_in_shadow_but_stays_skin():
    """The hand is `shadowed`: every rung one shade step down, never matte.

    The reference's hand in the lap measures `#8b6d6b`; ours was lit to the
    lamp's rung and was the loudest thing on the body -- the eye went to the
    lap before the face. Skin's own shade rung renders `#886955`, which is
    the reference, so the hand drops a rung rather than changing colour: it
    keeps `HUMAN.skin` (every hand test finds it by that fill) and keeps its
    warmth (`matte` would be the grey glove). `repaint` is a whitelist, so
    the option must survive a mood change too.
    """
    source = _world_source()
    emitted = _run_node(_rig_bone_driver(source))
    drawn, human = emitted["drawn"], emitted["HUMAN"]
    fores = {a["foreGid"] for a in emitted["arms"]}
    hands = [d for d in drawn if d["gid"] in fores and d["fill"] == human["skin"]]
    assert hands and all(d["opts"].get("shadowed") for d in hands), hands
    necks = [d for d in drawn if d["gid"] not in fores and d["fill"] == human["skin"]]
    assert necks and not any(d["opts"].get("shadowed") for d in necks), (
        "the neck went into shadow too: only the hand in the lap is out of the lamp"
    )
    out = _run_node(
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0x8899aa;\n"
        + "const BODY_RIM = { width: 1.5, color: 0xffffff, alignment: 1 };\n"
        + _js_const(source, "LIGHT") + _js_const(source, "CELL")
        + function_source("tiers.js", "snap") + "\n"
        + _shading_prelude(source)
        + function_source("shading.js", "repaint") + "\n"
        + """
        let fills = [];
        class FakeGraphics {
          constructor() { this.children = []; }
          roundRect() { return this; } circle() { return this; } poly() { return this; }
          stroke() { return this; } clear() { return this; }
          fill(c) { fills.push(c && c.color !== undefined ? c.color : c); return this; }
        }
        const g = new FakeGraphics();
        paint(g, litRect(0, 0, 20, 40, 10), HUMAN.skin, 0x223344,
              { keepFill: true, shadowed: true });
        const painted = fills.slice();
        fills = [];
        repaint(g, 0x8899aa, 0x223344);
        const s = rampLevel("shade");
        console.log(JSON.stringify({ painted, repainted: fills.slice(),
          want: [shade(HUMAN.skin, 2 * s), shade(HUMAN.skin, s),
                 shade(HUMAN.skin, rampLevel("lit") + s)] }));
        """
    )
    assert out["painted"] == out["want"], out
    assert out["repainted"] == out["want"], (
        "`shadowed` was dropped by `repaint` -- add it to the whitelist"
    )
