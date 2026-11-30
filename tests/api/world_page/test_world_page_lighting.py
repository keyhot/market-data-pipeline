"""World page checks: Task 6 (KI-051): the cast is lit by the room's lamp.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import hashlib
import json
import re

from _wp_helpers import (
    _geometry_driver,
    _js_block,
    _js_const,
    _run_node,
    _seated_rig_block,
    _served_config,
    _shading_prelude,
    _without_comments,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)

# --- Task 6: the cast is lit by the room's lamp (KI-051) --------------------
#
# Every volume used to be `roundRect(...).fill(BODY_FILL).stroke(BODY_RIM)` -
# one flat fill, one hard rim, no light direction. `shade`/`paint` replace the
# fill rule only; shapes, positions and animations are untouched (pinned by
# `test_the_animation_layer_is_untouched` below and the SHA check in the task
# report).


@needs_node
def test_the_cast_is_shaded_rather_than_flat_filled():
    """KI-051: a figure lit by this room mixes toward the lamp's own warmth
    when its lit band faces the key, and toward the room's ambient when its
    shaded band faces away - not toward flat white/black, which would make a
    figure merely "brighter here" rather than lit by this specific amber lamp
    in this specific cold room. Every painted object on the plate already
    does the same amber-highlight / cold-shadow mix; this is what makes the
    cast belong to it.

    Exercised for real against `LIGHT.warmth`/`LIGHT.ambient` as the page
    actually declares them, not by grepping the source for the identifier
    `LIGHT.warmth`: that string can sit in a comment or a dead branch and
    still satisfy a substring check. This drives the real `shade()` and
    compares its output to a colour computed independently in Python from
    the same measured `LIGHT`, then mutation-checks that the comparison is
    load-bearing by swapping which side of the ramp mixes toward which
    colour - the one bug `light_for`'s own monotonic-ramp check exists to
    keep off the Python side, and the one that would light every figure from
    the wrong side of the room if it ever reached the page.
    """
    source = _world_source()
    assert "const LIGHT = WORLD_CONFIG.light;" in source
    light = _served_config(source)["light"]

    def mix_hex(a, b, t):
        pa = a if isinstance(a, int) else int(str(a).lstrip("#"), 16)
        pb = b if isinstance(b, int) else int(str(b).lstrip("#"), 16)
        ch = lambda v, sh: (v >> sh) & 0xFF  # noqa: E731
        lerp = lambda x, y: round(x + (y - x) * t)  # noqa: E731
        return (
            (lerp(ch(pa, 16), ch(pb, 16)) << 16)
            | (lerp(ch(pa, 8), ch(pb, 8)) << 8)
            | lerp(ch(pa, 0), ch(pb, 0))
        )

    base = 0x808080
    expected_lit = mix_hex(base, light["warmth"], min(1, abs(light["ramp"]["lit"])))
    expected_shaded = mix_hex(
        base, light["ambient"], min(1, abs(light["ramp"]["shade"]))
    )

    shade_block = function_source("shading.js", "shade")

    def run(block):
        driver = (
            _js_const(source, "LIGHT")
            + function_source("shading.js", "mixHex")
            + "\n"
            + block
            + "\n"
            + f"""
            console.log(JSON.stringify({{
              lit: shade({base}, LIGHT.ramp.lit),
              shaded: shade({base}, LIGHT.ramp.shade),
              neutral: shade({base}, LIGHT.ramp.base),
            }}));
            """
        )
        return _run_node(driver)

    emitted = run(shade_block)
    assert emitted["lit"] == expected_lit, (
        f"shade(base, LIGHT.ramp.lit) = {emitted['lit']:#x}, expected "
        f"{expected_lit:#x} - the lit band must mix toward LIGHT.warmth"
    )
    assert emitted["shaded"] == expected_shaded, (
        f"shade(base, LIGHT.ramp.shade) = {emitted['shaded']:#x}, expected "
        f"{expected_shaded:#x} - the shaded band must mix toward LIGHT.ambient"
    )
    assert emitted["neutral"] == base, (
        "LIGHT.ramp.base (0) must return the tint unchanged"
    )
    assert emitted["lit"] != emitted["shaded"], (
        "the lit and shaded bands rendered the same colour"
    )

    # Mutation check: swap which colour each side of the ramp mixes toward.
    mutated = shade_block.replace(
        "level >= 0 ? LIGHT.warmth : LIGHT.ambient",
        "level >= 0 ? LIGHT.ambient : LIGHT.warmth",
    )
    assert mutated != shade_block, "the mutation did not change the source"
    broken = run(mutated)
    assert broken["lit"] != expected_lit or broken["shaded"] != expected_shaded, (
        "swapping which colour each ramp side mixes toward still produced "
        "the correct output - these assertions would not catch a "
        "wrong-side-of-the-room lighting bug"
    )


@needs_node
def test_no_body_volume_is_painted_with_the_bare_flat_fill_any_more():
    """The exact construct KI-051 is about. `paint(...)` replaces every
    `roundRect(...).fill(BODY_FILL).stroke(BODY_RIM)` two-tone stamp with
    three shaded bands and a shaded rim (`BODY_RIM_SHADED`) - so a bare
    `BODY_FILL`/`BODY_RIM` fill/stroke pair must not survive anywhere a body
    volume is drawn.

    Covers all three places a volume is drawn, not just the two the brief
    named: the five `BODIES.*` methods, `seatedRig` (the trader's lower
    body), AND `character()`, where the skull is built separately for every
    style but the orb. The skull is the largest single surface carrying mood
    (`setExpression` paints eyes/brows/mouth onto it) and the easiest to miss
    a shading pass on precisely because it lives in neither of the other two
    constructs - a shaded body with a flat sticker head is a half-finished
    result no assertion scoped to `BODIES`/`seatedRig` alone would catch.
    """
    source = _world_source()
    rig = (
        _js_block(source, "const BODIES = {")
        + _seated_rig_block(source)
        + function_source("character.js", "character")
    )
    assert ".fill(BODY_FILL)" not in rig, (
        "a body volume is still using the bare flat fill KI-051 is about"
    )
    assert re.search(r"\.stroke\(BODY_RIM\)", rig) is None, (
        "a body volume is still stroked with the un-shaded BODY_RIM - "
        "BODY_RIM_SHADED is the KI-051 rim, this is the sticker outline"
    )
    assert rig.count("paint(") >= 15, (
        "fewer paint() calls than the volumes this rig draws - a body was "
        "converted to something else, or not converted at all"
    )


# The sprint's Global Constraint (plan line 47): `ANIM`, `SEATED_ANIMATIONS`
# and `advanceCharacters` must be byte-unchanged by Sprint 16. Digests taken
# from the rendered page at `29c3a96`, this branch's tip before Task 6, and
# verified equal to `git show 29c3a96:api/templates/world.html`'s own blocks.
# If one of these fails, either the shading pass reached into the animation
# layer - the thing the constraint exists to catch - or the constraint is
# being deliberately lifted, which is a decision, not a test edit.
PROTECTED_BLOCKS = {
    "const ANIM = {": (
        "716d3fb9df6668032c3ee2da1f9eccd2cf5d2580968bc12b09e545b35687d58d", 3783
    ),
    # Re-baselined 2026-09-25, deliberately: the user asked for the seated
    # breathe (and cheer) to carry the head with the body (the neck stretched a CELL
    # every breath). `test_the_neck_holds_its_length_through_a_breath`.
    # And again the same day: the breath is one unit and only up, since a CELL
    # bob of the whole bust still read as unnatural.
    # `test_a_seated_breath_is_one_pixel_and_only_up`.
    # And 2026-09-26 (Sprint 17 #3, the user's pick): the shrug lifts the
    # forearm at the elbow instead of swinging the arm back along the lap.
    # `test_the_seated_shrug_lifts_the_forearm_at_the_elbow`.
    "const SEATED_ANIMATIONS = {": (
        "0c9aef488a35203c5f331e92a5063b36726e8dbf9b76d39cf0ee011ade775db9", 4460
    ),
    "function advanceCharacters(": (
        "a4f17050f3d1ca7fbc7790bd192fbeb089353d7d73f556bb73acafb9ec4b5e9e", 2275
    ),
}


def test_the_animation_layer_is_untouched():
    """The constraint that makes this redesign safe: the animation layer
    survives byte-for-byte because only the fill rule changed.

    Review round 1, Important 4: the previous version of this test said
    "byte-for-byte" in its docstring and then asserted that two substrings
    were present - nothing in it would have failed if the bodies of those
    blocks had been rewritten, and it cited the task report as if a report
    were a test. This grades the actual bytes: each block is brace-matched
    out of the rendered page and digested, so a single character moved inside
    `ANIM` fails here rather than in a screenshot three tasks later.
    """
    page = _world_source()
    for opening, (digest, size) in PROTECTED_BLOCKS.items():
        # The table already pins each block's length, so the block is the
        # `size` bytes from its opening: equal to the baseline exactly when
        # the brace-matched block is (a balanced baseline matches its own
        # brace, so the window ends where the match would), and nothing is
        # parsed here.
        start = page.index(opening)
        block = page[start : start + size]
        actual = hashlib.sha256(block.encode()).hexdigest()
        assert (actual, len(block)) == (digest, size), (
            f"{opening!r} is no longer byte-identical to its Sprint 16 "
            f"baseline (the {size}B from its opening hash to "
            f"{actual[:16]}, not {digest[:16]}) "
            "- this sprint's Global Constraint says the animation layer does "
            "not move"
        )


# --- KI-051, review round 1: the light has to land on the lamp's side -------
#
# Critical 1 was a sign error that every string-matching test in this file was
# blind to: `insetSpan`'s two branches were swapped, so rects were lit from the
# left while the skull - a circle, which never went through that function - was
# lit from the right. Head and body lit from opposite sides of one figure, and
# the code comment described the correct behaviour, which is why self-review
# missed it. The fix deleted the branch rather than correcting it: "toward the
# key" is now expressed once, as `-KEY_AXIS`, for rects and circles alike.
#
# These drive the page's own geometry in node. They are the tests that can see
# a sign.


@needs_node
def test_every_band_is_drawn_on_the_lamp_side_of_its_volume():
    """The measured key sits up and to the right of the cast (`direction =
    [-0.55, 0.84]`, so `-direction` points at the painted lamp at plate
    `[1339, 455]`). Every band a volume draws must therefore have its centre
    displaced from the volume's own centre in that direction - a rect and a
    circle alike, which is the half of the claim round 1 got wrong.
    """
    source = _world_source()
    driver = _geometry_driver(
        source,
        """
        const vols = {
          "chest 66x54 r22": litRect(-33, -128, 66, 54, 22),
          "wick 7x30 r3.5":  litRect(-3.5, -130, 7, 30, 3.5),
          "bar 12x54 r4":    litRect(-6, -54, 12, 54, 4),
          "seat chest 48x40 r20": litRect(-24, -80, 48, 40, 20),
          "skull r28":       litCircle(0, 0, 28),
          "orb r46":         litCircle(0, -60, 46),
        };
        const out = {};
        for (const [name, vol] of Object.entries(vols)) {
          out[name] = [];
          for (const band of [BAND_INSET.shade, BAND_INSET.base, BAND_INSET.lit]) {
            shapes.length = 0;
            vol.band(rec, band);
            const s = shapes[0];
            const cx = s.kind === "rect" ? s.x + s.w / 2 : s.x;
            const cy = s.kind === "rect" ? s.y + s.h / 2 : s.y;
            out[name].push({ cx, cy, s });
          }
        }
        console.log(JSON.stringify({ out, axis: KEY_AXIS }));
        """,
    )
    emitted = _run_node(driver)
    ux, uy = -emitted["axis"][0], -emitted["axis"][1]
    assert ux > 0 and uy < 0, (
        f"the key axis no longer points up and to the right: ({ux}, {uy}) - "
        "this test's premise is the painted lamp's measured position"
    )
    for name, bands in emitted["out"].items():
        origin = bands[0]  # the inset-0 band IS the volume's own silhouette
        for label, band in zip(("base", "lit"), bands[1:]):
            dx = band["cx"] - origin["cx"]
            dy = band["cy"] - origin["cy"]
            mag = (dx * dx + dy * dy) ** 0.5
            assert mag > 0.5, (
                f"{name}: the {label} band sits on the volume's own centre "
                f"({dx:+.3f}, {dy:+.3f}) - it carries no light direction"
            )
            # Asserted PER AXIS, because an axis is where a sign error lives.
            # A band cannot always travel the full key direction: a long thin
            # volume runs out of room across its short axis long before its
            # long one, and forcing the diagonal anyway is what left a 12x96
            # bar with its bright part in the middle. So what is pinned is
            # that NEITHER axis moves away from the lamp, and that the result
            # still points broadly at it.
            assert dx * ux >= 0 and dy * uy >= 0, (
                f"{name}: the {label} band is displaced ({dx:+.2f}, {dy:+.2f}), "
                f"which moves it AWAY from the lamp on one axis (the key is at "
                f"({ux:+.2f}, {uy:+.2f})) - a sign is inverted"
            )
            cos = (dx * ux + dy * uy) / mag
            assert cos > 0.7, (
                f"{name}: the {label} band is displaced ({dx:+.2f}, {dy:+.2f}), "
                f"which agrees with the key direction by cos={cos:+.4f} - the "
                "band is not on the lamp's side of the volume"
            )


@needs_node
def test_no_band_is_ever_drawn_outside_the_volume_it_belongs_to():
    """The property `insetSpan` was written to protect, made checkable.

    The first version of this rule kept every band inside the volume's
    BOUNDING BOX and still leaked out through its rounded corner, because a
    small band's corner is squarer than the silhouette's: rasterised against
    the real call sites, the seated chest (48x40, r20 - a stadium) spilled
    15.3% of its lit band outside its own outline. A figure whose silhouette
    grows when the lamp is measured is exactly what the seat- and
    backrest-fit budgets (Task 5: 9px and 50px) cannot afford.

    Checked by sampling the band's own area on a fine grid and testing each
    point against the volume's real rounded rect - every volume the page
    actually draws, read out of the page source rather than re-typed.
    """
    source = _world_source()
    # Comments stripped: a volume QUOTED in a comment is not a volume drawn,
    # and counting them let the floor below track prose (increment 16).
    rig = _without_comments(
        _js_block(source, "const BODIES = {")
        + _seated_rig_block(source)
        + function_source("character.js", "character")
    )
    rects = re.findall(
        r"litRect\(([-\d.]+), ([-\d.]+), (\w+|[\d.]+), (\w+|[\d.]+), ([\d.]+)\)", rig
    )
    circles = re.findall(r"litCircle\(([-\d.]+), ([-\d.]+), ([\d.]+)\)", rig)
    # A size may be written as a named constant rather than as a literal -
    # `bars` spells its seam thickness `cut` so the number lives in one place.
    # The value is read out of the page, never restated here: a literal copy
    # would keep this test green while it graded geometry the page had stopped
    # drawing, which is the shape of test this sprint exists to stop writing.
    # (This replaced a `const heights = [...]` substitution written for the
    # candle cluster, which increment 11 deleted along with the cluster.)
    scalars = {
        name: float(value)
        for name, value in re.findall(r"const (\w+) = ([-\d.]+);", rig)
    }

    def _size(token: str) -> float:
        return scalars[token] if token in scalars else float(token)

    # The floor is the count this extraction ACTUALLY reaches, not a round
    # number below it. Six of the rig's `litRect` calls size themselves from
    # expressions the regex cannot read (`H.across`, `HALF_W * 2`, the
    # forearm's own `width`), so the gap between what is drawn and what is
    # graded is real and is recorded here rather than papered over: a volume
    # that silently drops out of the extraction has to fail, or this test
    # quietly stops covering whatever was removed.
    # The profile head (increment 16) authors its volumes as DATA in
    # `PROFILE_HEAD` and mirrors them, so they are read from there: the one
    # rect and the one circle `profileHead` paints. The face and fringe are
    # convex PATHS since increment 18 and are graded by
    # `test_no_path_band_leaves_its_outline`.
    profile = dict(
        re.findall(
            r"^\s+(\w+): \[([-\d, ]+)\],",
            _js_block(source, "const PROFILE_HEAD = {"),
            re.M,
        )
    )
    for key in ("nape",):
        rects.append(tuple(v.strip() for v in profile[key].split(",")))
    circles.append(tuple(v.strip() for v in profile["skull"].split(",")))
    # 24, not 25: the neck left this extraction on 2026-09-25 when it became
    # a column path; `test_no_path_band_leaves_its_outline` grades it now.
    assert (len(rects), len(circles)) == (24, 5), (
        f"the extraction now reaches {len(rects)} rect and {len(circles)} "
        "circle volumes, not 24 and 5. Either a volume was added (raise these "
        "numbers, having checked the new one is graded) or one stopped being "
        "readable - and an unreadable volume is an ungraded volume"
    )
    volumes = []
    for x, y, w, h, r in rects:
        volumes.append(
            ["rect", float(x), float(y), _size(w), _size(h), float(r)]
        )
    for cx, cy, rad in circles:
        volumes.append(["circle", float(cx), float(cy), float(rad)])

    driver = _geometry_driver(
        source,
        "const VOLUMES = " + json.dumps(volumes) + ";\n"
        + """
        function insideRR(px, py, hw, hh, r) {
          const ax = Math.abs(px), ay = Math.abs(py);
          if (ax > hw + 1e-9 || ay > hh + 1e-9) return false;
          const dx = Math.max(0, ax - (hw - r)), dy = Math.max(0, ay - (hh - r));
          return dx * dx + dy * dy <= r * r + 1e-9;
        }
        const worst = [];
        VOLUMES.forEach((spec, i) => {
          // The volume's TRUE silhouette, in the same snapped space the page
          // draws it in: litRect snaps its origin, litCircle its centre.
          let vol, sx, sy, w, h, r;
          if (spec[0] === "rect") {
            w = spec[3]; h = spec[4]; r = spec[5];
            vol = litRect(spec[1], spec[2], w, h, r);
            sx = snap(spec[1]); sy = snap(spec[2]);
          } else {
            r = spec[3]; w = h = 2 * r;
            vol = litCircle(spec[1], spec[2], r);
            sx = snap(spec[1]) - r; sy = snap(spec[2]) - r;
          }
          for (const band of [BAND_INSET.shade, BAND_INSET.base, BAND_INSET.lit]) {
            shapes.length = 0;
            vol.band(rec, band);
            const s = shapes[0];
            const br = s.r;
            const bw = s.kind === "rect" ? s.w : 2 * s.r;
            const bh = s.kind === "rect" ? s.h : 2 * s.r;
            const bx = s.kind === "rect" ? s.x : s.x - s.r;
            const by = s.kind === "rect" ? s.y : s.y - s.r;
            if (bw <= 0 || bh <= 0 || br < 0) {
              worst.push({ i, band, leak: 1, bw, bh, br, note: "non-positive band" });
              continue;
            }
            let out = 0, tot = 0;
            const step = Math.min(bw, bh) / 40;
            for (let py = by + step / 2; py < by + bh; py += step) {
              for (let px = bx + step / 2; px < bx + bw; px += step) {
                const inBand = insideRR(
                  px - bx - bw / 2, py - by - bh / 2, bw / 2, bh / 2, br);
                if (!inBand) continue;
                tot += 1;
                const inVol = insideRR(
                  px - sx - w / 2, py - sy - h / 2, w / 2, h / 2, r);
                if (!inVol) out += 1;
              }
            }
            worst.push(
              { i, kind: spec[0], band, leak: tot ? out / tot : 0, bw, bh, br });
          }
        });
        worst.sort((a, b) => b.leak - a.leak);
        console.log(JSON.stringify(worst.slice(0, 4)));
        """,
    )
    emitted = _run_node(driver)
    top = emitted[0]
    assert top["leak"] == 0, (
        f"volume {top['i']} band {top['band']} draws {100 * top['leak']:.2f}% of "
        f"its own area outside the silhouette it belongs to ({top}) - the "
        "figure's shape changes with the light instead of only its colour"
    )
    for row in emitted:
        assert row["bw"] > 0 and row["bh"] > 0 and row["br"] >= 0, (
            f"a band came out non-positive: {row} - a roundRect of negative "
            "width is a silent geometry failure, not an exception"
        )


@needs_node
def test_the_band_offsets_scale_with_the_volume_rather_than_being_fixed_px():
    """Review round 1's ruling. The shipped rule used absolute insets of
    0/2/5 against volumes spanning 12 to 66 local units, so a bar got a ~1px
    shade band and 85% of every figure came out one flat colour - a tint,
    which is the defect KI-051 names, not light. Two volumes five times apart
    in size must get band insets five times apart, and a band that ate a
    constant number of units would fail this.
    """
    source = _world_source()
    driver = _geometry_driver(
        source,
        """
        const out = {};
        for (const [name, w] of [["small", 12], ["large", 60]]) {
          shapes.length = 0;
          litRect(-w / 2, -100, w, 100, 2).band(rec, BAND_INSET.lit);
          out[name] = shapes[0].w;
        }
        // and the clamp: an absurd band must not invert or vanish a volume
        shapes.length = 0;
        litRect(-6, -54, 12, 54, 4).band(rec, 5.0);
        out.absurdRect = shapes[0];
        shapes.length = 0;
        litCircle(0, 0, 28).band(rec, 5.0);
        out.absurdCircle = shapes[0];
        console.log(JSON.stringify(out));
        """,
    )
    e = _run_node(driver)
    small_eaten, large_eaten = 12 - e["small"], 60 - e["large"]
    ratio = large_eaten / small_eaten
    assert 4.5 < ratio < 5.5, (
        f"a 60-unit volume's lit band eats {large_eaten:.2f} units and a "
        f"12-unit one eats {small_eaten:.2f} - a ratio of {ratio:.2f}, not the "
        "5.0 that makes the offset a fraction of the volume's own extent"
    )
    for label in ("absurdRect", "absurdCircle"):
        s = e[label]
        dims = [s["r"]] + ([s["w"], s["h"]] if s["kind"] == "rect" else [])
        assert all(d > 0 for d in dims), (
            f"a band fraction of 5.0 produced {s} - BAND_MAX must clamp every "
            "band to a positive width, height and radius"
        )


@needs_node
def test_a_head_and_the_body_under_it_get_the_same_share_of_light():
    """A rect loses one linear fraction per axis; a circle shrinks on both at
    once, so the SAME fraction costs a circle far more of itself - at `lit`,
    uncorrected, a rect keeps ~25% of its area and a circle 9%. That is a
    skull visibly darker than the chest under it: head and body disagreeing
    about the light, which is the shape Critical 1 took. `circleBand` solves
    for the inset that leaves a circle the area share the rect keeps, so this
    pins the outcome rather than the formula.

    Caught by mutation: with `circleBand` reduced to `return band`, every
    other test in this file still passed.
    """
    source = _world_source()
    driver = _geometry_driver(
        source,
        """
        const area = (w, h, r) => w * h - (4 - Math.PI) * r * r;
        function shares(vol, circle) {
          const a = [];
          for (const band of [BAND_INSET.shade, BAND_INSET.base, BAND_INSET.lit]) {
            shapes.length = 0;
            vol.band(rec, band);
            const s = shapes[0];
            a.push(circle ? Math.PI * s.r * s.r : area(s.w, s.h, s.r));
          }
          return [a[2] / a[0], (a[1] - a[2]) / a[0], (a[0] - a[1]) / a[0]];
        }
        console.log(JSON.stringify({
          skull: shares(litCircle(0, 0, 28), true),
          orb: shares(litCircle(0, -60, 46), true),
          chest: shares(litRect(-33, -128, 66, 54, 22), false),
          seatChest: shares(litRect(-24, -80, 48, 40, 20), false),
          bar: shares(litRect(-6, -96, 12, 96, 4), false),
          wick: shares(litRect(-3.5, -130, 7, 30, 3.5), false),
        }));
        """,
    )
    e = _run_node(driver)
    lit = {k: v[0] for k, v in e.items()}
    lo, hi = min(lit.values()), max(lit.values())
    assert hi - lo < 0.06, (
        "the lit band covers a different share of a circle than of a rect: "
        + ", ".join(f"{k} {100 * v:.1f}%" for k, v in sorted(lit.items()))
        + " - a head shaded on a different rule from the body under it"
    )
    for name, (hi_, mid_, lo_) in e.items():
        assert 0.15 < hi_ < 0.40 and 0.30 < mid_ < 0.55 and 0.20 < lo_ < 0.45, (
            f"{name} came out {100 * hi_:.0f}/{100 * mid_:.0f}/{100 * lo_:.0f} "
            "lit/mid/shade - that is not a three-tone form shade any more"
        )


@needs_node
def test_a_circle_is_the_closed_form_of_the_same_slide_rule():
    """One rule, two shapes. `litCircle` solves its slide in closed form
    (`radius - rb`, the tangency point) instead of bisecting, and that is only
    legitimate if it is the same answer `slideToKey` gives for a square volume
    with a half-extent radius. Pinning the identity is what stops the head and
    the body drifting into two different lighting rules again - the shape
    Critical 1 took.
    """
    source = _world_source()
    driver = _geometry_driver(
        source,
        """
        const out = [];
        for (const [R, rb] of [[28, 8], [46, 20], [46, 45.5], [10, 1]]) {
          const got = slideToKey(2 * R, 2 * R, R, 2 * rb, 2 * rb, rb);
          const want = [(R - rb) * -KEY_AXIS[0], (R - rb) * -KEY_AXIS[1]];
          out.push([R, rb, got, want]);
        }
        console.log(JSON.stringify(out));
        """,
    )
    for R, rb, got, want in _run_node(driver):
        gap = max(abs(a - b) for a, b in zip(got, want))
        assert gap < 1e-3, (
            f"slideToKey for a circle of radius {R} with band radius {rb} "
            f"returned {got}, but the tangency offset is {want} (off by "
            f"{gap:.4f}) - litCircle's closed form and litRect's bisected "
            "placement are no longer the same rule"
        )


@needs_node
def test_a_light_without_a_ramp_degrades_instead_of_blanking_the_page():
    """Review round 1, Important 5. `BODY_RIM_SHADED` is a TOP-LEVEL const
    that reads the ramp, so a `LIGHT` without one threw a TypeError before
    `boot()` was ever called - a blank page that every page-source test in
    this file still passes (Task 2's failure mode), and strictly worse than
    the pre-ticket code, where the same dereference lived inside `paint()`
    and could only spoil one figure.

    `rampLevel()` is the one guarded accessor, used by the top-level const
    AND by `paint()` - guarding only the loud one leaves the inner path open.
    A missing rung degrades to 0, which `shade()` turns back into the volume's
    own flat colour: the pre-KI-051 look, not a broken room.
    """
    source = _world_source()
    stripped = re.sub(
        r'^(\s*const LIGHT = )\{.*\};$',
        r'\1{ "key": [0, 0], "direction": [-0.55, 0.84], '
        r'"warmth": "#f0a848", "ambient": "#1a2030" };',
        _js_const(source, "LIGHT").rstrip("\n"),
        flags=re.M,
    )
    assert '"ramp"' not in stripped and "ramp" not in stripped, (
        "the stand-in LIGHT still carries a ramp - this test would prove nothing"
    )
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + "const BODY_FILL = 0xd0d0d0, BODY_RIM = "
        + "{ width: 1.5, color: 0xffffff, alignment: 1 };\n"
        + stripped
        + "\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _shading_prelude(source)
        + """
        const shapes = [];
        const fills = [];
        const rec = {
          roundRect(x, y, w, h, r) { shapes.push([x, y, w, h, r]); return this; },
          poly(f) { const xs = f.filter((_, i) => i % 2 === 0), ys = f.filter((_, i) => i % 2 === 1); return this.roundRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0); },
          circle(x, y, r) { shapes.push([x, y, r]); return this; },
          fill(c) { fills.push(c); return this; },
          stroke() { return this; },
        };
        paint(rec, litRect(-24, -80, 48, 40, 20), BODY_FILL);
        console.log(JSON.stringify(
          { rim: BODY_RIM_SHADED.color, fills, shapes: shapes.length }));
        """  # noqa: E501
    )
    e = _run_node(driver)
    assert e["rim"] == 0xFFFFFF, (
        f"BODY_RIM_SHADED came out {e['rim']:#x} with no ramp to read - it "
        "must degrade to the plain rim colour, not to a mixed one"
    )
    assert e["fills"] == [0xD0D0D0, 0xD0D0D0, 0xD0D0D0], (
        f"a ramp-less LIGHT painted {[hex(f) for f in e['fills']]} - every "
        "band must fall back to the volume's own flat colour"
    )
    assert e["shapes"] == 4, "paint must still draw three bands and a rim"
