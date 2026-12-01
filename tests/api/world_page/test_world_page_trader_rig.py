"""World page checks: Task 7: the trader, seated: the rig, its registry wiring and its
animations.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import re

from _wp_helpers import (
    _js_block,
    _js_const,
    _js_range,
    _manifest,
    _run_node,
    _seated_rig_block,
    _shading_prelude,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
    world_driver,
)

# --- Task 7: TRADER, seated -------------------------------------------------


def test_the_trader_has_a_seated_rig():
    body = _world_source()
    assert "function seatedRig(" in body
    assert '"seated"' in body


@needs_node
def test_the_arm_aliases_are_wired_from_the_real_accents_array():
    """`SEATED_ANIMATIONS.gesture` reaches for `c.armFar` - a name that only
    exists on the trader because `character()` aliases it onto `accents[1]`,
    the real Graphics `seatedRig` pushed and already parented to
    `container`. Every other node test here builds a hand-crafted fake with
    `armFar` already present (deliberately - Override 1 is about the
    animation table, not this wiring), which never exercises this specific
    assignment. Caught by hand-mutation: deleting it left every other test
    in this file green (the animation tests hand-build their characters), so
    it gets its own. Since #42 the real `character()` runs under the node
    harness, so this drives it instead of lifting the `if` block out of its
    text.
    """
    # The real `character("TRADER")`, run under node (#42 harness) with
    # PIXI parts that are DISTINCT objects: under the default stubs every
    # `new PIXI.Graphics()` is the same catch-all, so `accents[0]` and
    # `accents[1]` would be one object and a swapped or off-by-one alias would
    # pass. Each part carries a `uid`; unknown members stay catch-alls.
    emitted = _run_node(world_driver(
        """
        await boot();
        const { character } = need(await W("character.js"), "character");
        let uid = 0;
        class Part {
          constructor() {
            return new Proxy({ uid: ++uid }, {
              get: (t, k) => (k in t ? t[k] : fake),
              set: (t, k, v) => { t[k] = v; return true; },
            });
          }
        }
        setPixi({ Graphics: Part, Container: Part });
        const char = character("TRADER");
        const standing = character("MODEL");
        console.log(JSON.stringify({
          pose: char.container.pose,
          standingAliased: "armNear" in standing || "armFar" in standing,
          accents: char.accents.map((a) => a.uid),
          armNear: char.armNear && char.armNear.uid,
          armFar: char.armFar && char.armFar.uid,
        }));
        """
    ))
    # Preconditions first, so the identities below cannot hold by accident.
    assert emitted["pose"] == "seated"
    assert len(emitted["accents"]) >= 2
    assert emitted["accents"][0] != emitted["accents"][1]
    assert emitted["armNear"] == emitted["accents"][0]
    assert emitted["armFar"] == emitted["accents"][1]
    # The alias is the seated rig's alone: a standing body's `accents` are not
    # arms, and naming two of them `armNear`/`armFar` would hand the seated
    # animations something to swing on a figure that has no such limbs.
    assert emitted["standingAliased"] is False


@needs_node
def test_depth_order_partitions_accents_without_reordering_them():
    """`depthOrder` is the whole of the KI-084 fix, so it is tested as the
    pure function it is: it splits one accents array into the two groups
    `character()` composites either side of the body, and it must not
    disturb the order WITHIN a group. That second half is not decoration —
    `seatedRig` pushes the far leg before the near one precisely so the near
    one draws over it, and a partition that sorted or reversed would undo
    that silently while every z-order assertion about the body still passed.
    """
    driver = (
        function_source("cast.js", "depthOrder")
        + """
        const accents = [
          { id: "legFar", depth: "far" }, { id: "legNear", depth: "far" },
          { id: "armL", depth: "near" }, { id: "untagged" },
          { id: "armR", depth: "near" },
        ];
        console.log(JSON.stringify({
          far: depthOrder(accents, "far").map((a) => a.id),
          near: depthOrder(accents, "near").map((a) => a.id),
        }));
        """
    )
    emitted = _run_node(driver)
    # An untagged accent is a FAR one: every body style that predates the
    # seated rig tags nothing, and they all used to draw behind the mass.
    # Defaulting the other way would move every wick on the candle in front
    # of it the moment this shipped.
    assert emitted == {
        "far": ["legFar", "legNear", "untagged"],
        "near": ["armL", "armR"],
    }


@needs_node
def test_the_near_limbs_composite_in_front_of_the_torso_and_under_the_labels():
    """KI-084, the wiring half. `character()` used to add every accent before
    the body (`container.addChild(...accents, body, head, ...)`), and the
    seated torso spans ±24 — which is why the seated arms have been
    completely invisible at rest for as long as the seated rig has existed.
    Nothing was ever wrong with the arm animations; there was simply nothing
    on screen to animate.

    This drives the page's REAL `addChild` line rather than re-typing the
    order, because the bug it guards against is precisely a correct
    `depthOrder` that nothing calls. The labels are asserted to stay last: a
    name tag a forearm can cover is the same class of defect as an arm the
    torso covers.
    """
    source = _world_source()
    # Two lines now, because the per-figure scale needs a node of its own: the
    # body composites onto `rig`, and `rig` composites into the container with
    # the labels after it. Both are driven, so "the labels stay last" is still
    # checked against the page rather than against this test's memory of it.
    rig_line = re.search(r"^\s*rig\.addChild\(.*\);$", source, re.M)
    outer_line = re.search(r"^\s*container\.addChild\(rig.*\);$", source, re.M)
    assert rig_line, "the page no longer composites the body on one addChild line"
    assert outer_line, "the page no longer composites the rig into the container"
    driver = (
        function_source("cast.js", "depthOrder")
        + """
        const body = { id: "body" }, head = { id: "head" };
        const nameTag = { id: "nameTag" }, stat = { id: "stat" };
        const moodTag = { id: "moodTag" };
        const accents = [
          { id: "legFar", depth: "far" }, { id: "legNear", depth: "far" },
          { id: "armL", depth: "near" }, { id: "armR", depth: "near" },
        ];
        const order = [], outer = [];
        const rig = {
          id: "rig",
          addChild(...kids) { order.push(...kids.map((k) => k.id)); },
        };
        const container = {
          addChild(...kids) { outer.push(...kids.map((k) => k.id)); },
        };
        """
        + rig_line.group(0).strip()
        + "\n"
        + outer_line.group(0).strip()
        + "\nconsole.log(JSON.stringify({ order, outer }));\n"
    )
    # Once with no badge (the trader), once with the MODEL's, which rides on
    # the body — so under the head and the near arms.
    for badge, order in (
        ("null", ["legFar", "legNear", "body", "head", "armL", "armR"]),
        (
            '{ id: "badge" }',
            ["legFar", "legNear", "body", "badge", "head", "armL", "armR"],
        ),
    ):
        assert _run_node(f"const badge = {badge};\n" + driver) == {
            "order": order,
            "outer": ["rig", "nameTag", "stat", "moodTag"],
        }


@needs_node
def test_the_foreground_redraws_the_plate_masked_and_degrades_to_nothing():
    """The painted chair back has to land in FRONT of the trader, and the
    plate is one flat image — so `/world` draws the plate a SECOND time,
    masked to a polygon the manifest measures.

    Two claims, because the failure modes are opposite. With regions: a mask
    is built from the polygon and the second sprite is sized to
    `PLATE.canvas` exactly as `drawPlate` sizes the first, which is what
    makes the two land pixel-for-pixel on each other with no frame offset to
    drift. Without regions: NOTHING is added — an unmasked full-plate sprite
    over the cast would paint the entire room over the characters, which is
    the white-frame class of defect (KI-045/047), not a cosmetic one.
    """
    block = function_source("room.js", "drawForeground")
    harness = """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          constructor() { this.polys = []; }
          poly(p) { this.polys.push(p); return this; }
          fill() { return this; }
        }
        class FakeSprite { constructor(texture) { this.texture = texture; } }
        const PIXI = { Graphics: FakeGraphics, Sprite: FakeSprite };
        const added = [];
        const layers = { foreground: { addChild(...k) { added.push(...k); } } };
    """
    with_region = _run_node(
        "const PLATE = { canvas: [1920, 960], foreground: ["
        '{ id: "chair", poly: [[1, 2], [3, 4], [5, 6]] },'
        # A region with no usable polygon is skipped, not thrown on: `poly()`
        # on a bad list would throw inside the one function standing between
        # the cast and a blank frame.
        '{ id: "broken" }] };\n'
        + harness + block + """
        drawForeground({ id: "tex" });
        const [mask, sprite] = added;
        console.log(JSON.stringify({
          added: added.length,
          polys: mask.polys,
          maskIsTheGraphics: sprite.mask === mask,
          size: [sprite.width, sprite.height],
          reusesTexture: sprite.texture.id === "tex",
        }));
        """
    )
    assert with_region == {
        "added": 2,
        # Flattened, which is the shape PIXI v8's `poly()` takes.
        "polys": [[1, 2, 3, 4, 5, 6]],
        "maskIsTheGraphics": True,
        "size": [1920, 960],
        "reusesTexture": True,
    }
    empty = _run_node(
        "const PLATE = { canvas: [1920, 960], foreground: [] };\n"
        + harness + block + "drawForeground({});\n"
        "console.log(JSON.stringify({ added: added.length }));"
    )
    assert empty == {"added": 0}, (
        "a plate with no foreground must add NOTHING - an unmasked second "
        "plate sprite over layers.chars paints the room over the cast"
    )


def test_every_trader_animation_has_a_seated_variant():
    """A standing 'slump' played by a seated figure lifts it out of the chair.
    The animation vocabulary is registry-invariant elsewhere; it has to stay
    total here too.

    Review round 1, Finding 3: the brief's original bare `animation in
    seated` substring check over a 4000-char window following `function
    seatedRig(` is vacuous for more than the asleep/gesture pair first
    reported - `lean` renamed to `tilt` also stays green, because the
    pre-existing standing-figure comment "...isn't already mid-lean" sits
    inside that same window. Sliced instead to the SEATED_ANIMATIONS object
    literal itself (brace-matched, not a guessed character count) and
    matched as an actual object KEY (`name:` followed by the arrow function -
    the same pattern `test_every_registry_animation_is_implemented_by_the_
    renderer` already uses for the standing table), so a nearby comment or
    docstring mentioning the word cannot satisfy it.

    Final review pass: the five originally named were never the whole claim.
    `react()` routes every `trader_*` event to the seated trader and nothing
    else, so `world/reactions.REACTIONS`' own `trader_opened`/`trader_closed`/
    `trader_milestone` entries (`step`/`turn`/`cheer`) are read from the
    registry itself — not restated as a third hardcoded list that could drift
    from the first two — and required to resolve too, either as a direct
    object key or as one of the `SEATED_ANIMATIONS.x = SEATED_ANIMATIONS.y`
    aliases that follow the literal. `step`/`turn` land there; `cheer` is a
    direct key.
    """
    from world.reactions import REACTIONS

    source = _world_source()
    seated = _js_block(source, "const SEATED_ANIMATIONS = {")
    with_aliases = _js_range(
        source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
    )

    def has_seated_variant(animation: str) -> bool:
        if re.search(rf"\b{animation}:\s*\(c", seated):
            return True
        return bool(re.search(
            rf"SEATED_ANIMATIONS\.{animation} = SEATED_ANIMATIONS\.", with_aliases
        ))

    trader_vocabulary = sorted({
        animation
        for event_type, (_mood, animation) in REACTIONS.items()
        if event_type.startswith("trader_")
    })
    assert trader_vocabulary, (
        "no trader_* reactions in the registry — this test would be vacuous"
    )

    named = ("slump", "lean", "gesture", "breathe", "asleep", *trader_vocabulary)
    for animation in named:
        assert has_seated_variant(animation), f"{animation} has no seated variant"


@needs_node
def test_seated_dispatch_replaces_the_standing_table_not_just_names_it():
    """`playAnimation` only records a string (`char.anim = animation`) — the
    per-frame dispatch that actually calls a function lives in
    `advanceCharacters` (`ANIM[char.anim](...)`, and the hardcoded
    `ANIM.idle(...)` for the at-rest/breathing branch). Branching only inside
    `playAnimation`/`restCharacter`, the way the brief's Step 3 describes it,
    would leave every seated animation declared and never once called — the
    same defect class Override 1 warns about, one level up."""
    block = function_source("scene.js", "advanceCharacters")
    assert re.search(r'pose\s*===\s*"seated"', block), (
        "advanceCharacters never asks which table a character is animating in"
    )
    assert "SEATED_ANIMATIONS.breathe" in block, (
        "the idle/breathing branch never switches tables"
    )
    assert re.search(r"SEATED_ANIMATIONS\[char\.anim\]", block), (
        "the active-animation branch never switches tables"
    )


def test_the_two_registry_animations_most_likely_to_hit_the_trader_are_aliased_seated():
    """`world/reactions.py` dispatches `sleep` (stream_stopped,
    broadcast_ended) and `shrug` (signal_resolved) — never the literal
    `asleep`/`gesture` this ticket was asked to build. Standing `shrug` also
    writes `container.y`, exactly the hip-lift the seated table exists to
    stop. Without the alias both fall back to the whole-container standing
    table for a character sitting in a chair, and 'the trader sits down' is
    true for exactly the two names (`slump`, `lean`) that happen to already
    match a registry animation."""
    body = _world_source()
    assert "SEATED_ANIMATIONS.sleep = SEATED_ANIMATIONS.asleep;" in body
    assert "SEATED_ANIMATIONS.shrug = SEATED_ANIMATIONS.gesture;" in body


@needs_node
def test_the_sheets_loop_dispatch_is_pose_aware_too():
    """Review round 1, Finding 2a: the main per-frame dispatch
    (`ANIM[char.anim]`) was made pose-aware by this ticket, but
    `advanceCharacters`' OTHER dispatch - the `char.loopAnim` branch the
    evaluation sheet uses - was left pointed at `ANIM` only. `asleep` and
    `gesture` are not `ANIM` keys at all, so a seated sample looping either
    one would call `undefined` and throw; `slump`/`lean` would silently run
    the whole-container standing animation on a seated body instead of the
    re-authored one. Runs the REAL `advanceCharacters` (not a restated
    slice) against a fake seated character whose `loopAnim` is "asleep" - a
    name that exists only in SEATED_ANIMATIONS, never in ANIM, so a stray
    `ANIM[char.loopAnim]` fallback would throw rather than silently pass -
    and checks it does not throw and actually moves the rig, the same
    standard Override 1 set for the main dispatch.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + "\n"
        + _js_block(source, "const EASE = {")
        + ";\n"
        + _js_const(source, "HEAD_TRAVEL")
        + "\n"
        + "function setBlink() {}\n"
        + _js_range(
            source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
        )
        + """
        // Deliberately empty: "asleep" must resolve via SEATED_ANIMATIONS
        // alone, or this test is exercising the fallback, not the fix.
        const ANIM = {};
        function idleTick() {}
        function watchTick() {}
        function restCharacter() {}
        const ambient = { t: 0 };
        """
        + function_source("cast.js", "shadowTick")
        + "\n"
        + function_source("scene.js", "advanceCharacters")
        + "\n"
        + """
        const char = {
          loopAnim: "asleep", phase: 0, duration: 0.9, amp: 1,
          container: { pose: "seated" },
          headBaseY: -108, head: { rotation: 0, y: 0 },
          body: { rotation: 0, x: 0, y: 0 },
        };
        const cast = [char];
        advanceCharacters(0.5);
        console.log(JSON.stringify({
          headY: char.head.y, headRotation: char.head.rotation,
        }));
        """
    )
    emitted = _run_node(driver)
    assert emitted["headY"] != 0 or emitted["headRotation"] != 0, (
        "the loopAnim branch did not run SEATED_ANIMATIONS.asleep - nothing moved"
    )


@needs_node
def test_the_sheet_can_actually_reach_seatedrig():
    """Review round 1, Finding 2b: `character(style, style)` passes a
    BODY-STYLE name ("figure") where `anchorFor` wants a CHARACTER name
    ("trader") - `PLATE.cast` only has "model"/"trader", so every sample the
    sheet ever built resolved `pose: "standing"` and `seatedRig` never ran on
    this page at all. That is the surface the brief's Step 4 tells a human
    to look at to confirm the seated trader stays in the chair through every
    frame of every animation - so the one prescribed check for this ticket's
    headline claim had never once been performable. Runs the real cell-
    building logic (stubbed `character()` recorder, not a live PIXI render)
    and checks it actually calls `character("TRADER", ...)` - the one change
    that makes `anchorFor("trader")` resolve seated - and that the three
    seated-only names only ever pair with the trader, never with a body
    `ANIM` has no key for (which `advanceCharacters` would throw on)."""
    source = _world_source()
    driver = (
        # `CAST_SCALE` reads the manifest now, so the identifier has to exist
        # in this driver even though the sheet does not care what it is: null
        # is the honest value here, the same as every other plate-free driver.
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + _js_block(source, "const ANIM = {")
        + ";\n"
        + _js_range(
            source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
        )
        + "\n"
        + _js_const(source, "CAST_SCALE")
        + """
        const STYLES = ["bars", "figure", "candle", "monolith", "orb"];
        const CAST = { MODEL: "bars", TRADER: "figure" };
        const ANIM_DURATION = {};
        const app = { screen: { width: 1920, height: 960 } };
        const cast = [];
        const calls = [];
        function character(name, style) {
          calls.push([name, style]);
          const sample = {
            container: {}, head: { y: 0 }, moodTag: {}, stat: {},
          };
          return sample;
        }
        function setCharacterVisible() {}
        function setExpression() {}
        const layers = {
          room: {}, plate: {}, monitors: {}, nameplates: {},
          chars: { scale: { set() {} } },
        };
        const location = { search: "" };
        const model = {}, trader = {};
        const VOID_MODE = false;
        """
        + _js_const(source, "EVAL_LAYER_ROLES")
        + "\n"
        + function_source("boot.js", "applyEvalLayers")
        + "\n"
        + function_source("boot.js", "drawAnimationSheet")
        + "\n"
        + """
        drawAnimationSheet();
        console.log(JSON.stringify({
          calls, animsInOrder: cast.map((s) => s.loopAnim),
        }));
        """
    )
    emitted = _run_node(driver)
    calls = emitted["calls"]
    anims = emitted["animsInOrder"]
    assert ["TRADER", "figure"] in calls, (
        "drawAnimationSheet never builds a sample named \"TRADER\" - "
        "anchorFor can never resolve pose: seated on this page"
    )
    seated_only = {"gesture", "breathe", "asleep"}
    for (name, style), anim in zip(calls, anims):
        if anim in seated_only:
            assert name == "TRADER", (
                f"{anim} is dispatched against a body ({name}, {style}) "
                "that has no ANIM key for it - advanceCharacters would throw"
            )


def test_seated_idle_shift_moves_the_torso_not_the_hips():
    """Deferred finding carried into this ticket (Task 7's Override 3):
    `IDLE_ACTIONS.shift` writes `container.x` unsnapped, left alone for
    standing because its amplitude (3) is under one CELL — a visual call,
    not a mechanical gap. For a seated character `container` IS the chair
    (`positionCharacters` anchors it to the plate's seat), so the seated
    trader gets the same ruling this whole ticket makes for every other
    animation: don't write the hips. Silence was not an acceptable answer
    here (Override 3); this is the answer."""
    block = _js_block(_world_source(), "const IDLE_ACTIONS = {")
    shift = block[block.index("shift:") : block.index("shift:") + 700]
    assert re.search(r'pose\s*===\s*"seated"', shift), (
        "the seated trader's idle shift still writes container.x - the hips"
    )
    assert "c.body.x" in shift


@needs_node
def test_seated_animations_actually_move_real_parts():
    """Override 1's whole risk, made concrete: the brief's Step 3 snippet
    used `c.torso`/`c.armFar`/`c.eyes` as stand-ins for parts that don't
    exist on the real rig (`character()` hangs `body`, `head`, `eyeL`,
    `eyeR`, `mouth`, `accents` off the container — no `torso`, no combined
    `eyes`). A SEATED_ANIMATIONS table written against the wrong names either
    throws (undefined has no `.rotation`) or silently no-ops onto a stray
    property nothing reads — and the Step 1 substring test in the brief
    passes either way, because it only checks that the names are declared.

    This builds a fake character from the names `character()`/`seatedRig`
    actually use — nothing invented — and runs every SEATED_ANIMATIONS entry
    against it via `_run_node`. An invented name throws inside the driver;
    there is no try/except here on purpose, because `_run_node`'s
    `result.returncode == 0` assertion already is the failure mode a wrong
    name produces.

    Presence isn't enough on its own (that's the test above), so each
    animation also has to move something: run at phase 0 and again at a
    non-trivial phase/amplitude, and assert a NONZERO delta on the property
    it is supposed to touch, in SCREEN space (local * CAST_SCALE) for the
    same reason `test_animation_displacement_actually_quantises_to_the_grid`
    had to stop checking local space only - `layers.chars.scale` sits between
    every one of these writes and the screen. `asleep`'s eye-closing claim is
    checked the same way: `setBlink` is real, `drawEyes` (its only outside
    dependency, and not what this ticket touches) is swapped for a recording
    stub so the call becomes an observable fact instead of an assumption.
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
        + "\n"
        + """
        const blinkCalls = [];
        function drawEyes(char, arousal) { blinkCalls.push(arousal); }
        """
        + function_source("animation.js", "setBlink")
        + "\n"
        + _js_range(
            source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
        )
        + """
        // The real names character()/seatedRig hang off the rig - no
        // c.torso, no combined c.eyes. face/blinkClosed are what the real
        // setBlink actually reads before it calls drawEyes.
        function fakeChar() {
          return {
            style: "figure", headBaseY: -108,
            face: { arousal: 0.3 }, blinkClosed: false,
            body: { rotation: 0, x: 0, y: 0 },
            head: { rotation: 0, x: 0, y: 0 },
            mouth: { scale: { y: 1 } },
            armFar: { rotation: 0.5, restRotation: 0.5 },
            armNear: { rotation: -0.55, restRotation: -0.55 },
            eyeL: { x: 0 }, eyeR: { x: 0 },
          };
        }
        function snapshot(c) {
          return {
            bodyRotation: c.body.rotation, bodyX: c.body.x, bodyY: c.body.y,
            headRotation: c.head.rotation, headX: c.head.x, headY: c.head.y,
            armFarRotation: c.armFar.rotation, armNearRotation: c.armNear.rotation,
          };
        }
        const results = {};
        for (const name of ["slump", "lean", "gesture", "breathe", "asleep", "cheer"]) {
          const c = fakeChar();
          const before = snapshot(c);
          SEATED_ANIMATIONS[name](c, 0.7, 1.4);
          results[name] = { before, after: snapshot(c) };
        }
        console.log(JSON.stringify({
          results, blinkCalls, cell: CELL, castScale: CAST_SCALE,
        }));
        """
    )
    emitted = _run_node(driver)
    cast_scale = emitted["castScale"]

    # Every animation must move at least one property - a phase/amplitude
    # change that leaves the whole rig bit-for-bit where it started is an
    # animation implemented against the wrong name.
    props = [
        "bodyRotation", "bodyX", "bodyY", "headRotation", "headX", "headY",
        "armFarRotation", "armNearRotation",
    ]
    position_props = {"bodyX", "bodyY", "headX", "headY"}
    for name in ("slump", "lean", "gesture", "breathe", "asleep", "cheer"):
        before = emitted["results"][name]["before"]
        after = emitted["results"][name]["after"]
        moved = [p for p in props if before[p] != after[p]]
        assert moved, f"{name} changed nothing on the rig at p=0.7, a=1.4"
        for p in moved:
            if p in position_props:
                screen_delta = (after[p] - before[p]) * cast_scale
                # The seated rig is only built from a painted plate, and
                # always under the keyline filter, whose grid is one unit —
                # so a seated offset is on the grid when it is a whole unit
                # (2026-09-25: the breath dropped from a CELL to one unit).
                # The standing table keeps the CELL grid, graded elsewhere.
                assert float(after[p]).is_integer(), (
                    f"{name}.{p}: {after[p]} is not a whole unit, off the "
                    "keyline grid the seated rig is drawn to"
                )
                assert abs(screen_delta) > 1e-6, f"{name}.{p} moved by ~0 screen px"
    asleep = emitted["results"]["asleep"]
    assert asleep["before"]["headY"] != asleep["after"]["headY"]
    assert 0.3 in emitted["blinkCalls"] or 0 in emitted["blinkCalls"], (
        "asleep never actually called setBlink - eyes never close"
    )


@needs_node
def test_the_neck_holds_its_length_through_a_breath():
    """The neck is painted on `body`; the head is a sibling node. So the
    visible neck — head underside to collar — is fixed only while
    `head.y - body.y` is. The seated breathe used to move `body.y` a whole
    CELL and leave the head where it was, so the neck grew and shrank by a
    CELL every breath (2026-09-25, the user's catch). `cheer` lifts `body.y`
    the same way and is held to the same rule.

    Graded as the rule, not an instance: at every phase of the cycle the
    head-to-body offset is exactly `headBaseY`, AND the body actually moved
    somewhere in the cycle (a breathe that stopped breathing would pass the
    first half on its own).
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
        + "\nfunction setBlink() {}\n"
        + _js_range(
            source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
        )
        + """
        const c = {
          style: "figure", headBaseY: -108,
          body: { rotation: 0, x: 0, y: 0 },
          head: { rotation: 0, x: 0, y: -108 },
        };
        c.armFar = { rotation: 0, restRotation: 0 };
        c.armNear = { rotation: 0, restRotation: 0 };
        const samples = {};
        for (const name of ["breathe", "cheer"]) {
          samples[name] = [];
          for (let i = 0; i < 64; i++) {
            SEATED_ANIMATIONS[name](c, i / 64, 1);
            samples[name].push({ bodyY: c.body.y, headY: c.head.y });
          }
        }
        console.log(JSON.stringify({ samples }));
        """
    )
    for name, samples in _run_node(driver)["samples"].items():
        assert len({s["bodyY"] for s in samples}) > 1, (
            f"{name} no longer moves the body"
        )
        stretched = [s for s in samples if s["headY"] - s["bodyY"] != -108]
        assert not stretched, (
            f"the head does not ride {name}, so the neck changes length: "
            f"{stretched[:3]}"
        )


@needs_node
def test_a_seated_breath_is_one_pixel_and_only_up():
    """The breath that carried the head (above) still moved the whole bust a
    CELL — 8 screen px — up, back, and DOWN into the cushion: a block on a
    spring (2026-09-25, the user's "still feels unnatural"). A chest lifts on
    the inhale and settles to rest, never below it. Graded over the whole
    cycle: the body visits rest and one unit up, and nothing else."""
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_block(source, "const EASE = {")
        + ";\n"
        + _js_const(source, "HEAD_TRAVEL")
        + "\nfunction setBlink() {}\n"
        + _js_range(
            source, "const SEATED_ANIMATIONS = {", "SEATED_ANIMATIONS.turn"
        )
        + """
        const c = {
          style: "figure", headBaseY: -100,
          body: { rotation: 0, x: 0, y: 0 },
          head: { rotation: 0, x: 0, y: -100 },
        };
        const ys = [];
        for (let i = 0; i < 64; i++) {
          SEATED_ANIMATIONS.breathe(c, i / 64, 1);
          ys.push(c.body.y + 0);
        }
        console.log(JSON.stringify({ ys }));
        """
    )
    ys = set(_run_node(driver)["ys"])
    assert ys == {0, -1}, (
        f"a seated breath visits body.y {sorted(ys)}; it should rest at 0 and "
        "rise one unit (-1), never sink below rest or jump a CELL"
    )


@needs_node
def test_a_profile_head_stays_on_its_neck_while_it_looks():
    """The neck is painted on `body`, the head is a sibling, and `head`'s
    origin is mid-skull. So for the profile trader: the idle `shift` must
    carry the head with the torso, and a glance or a deliberate look must
    neither slide the head (`head.x`) nor spin it about the skull
    (`head.rotation`) — it nods about the neck, on `aim`, on top of the
    resting look at the charts. Graded as the rule: at every phase, head.x
    equals body.x and head.rotation is 0."""
    source = _world_source()
    driver = (
        "const PLATE = null;\n"
        + _js_const(source, "CELL")
        + function_source("tiers.js", "snap")
        + "\nfunction setBlink() {}\n"
        + function_source("animation.js", "setGaze")
        + "\n"
        + _js_block(source, "const IDLE_ACTIONS = {")
        + """;
        const c = {
          container: { pose: "seated", x: 0 },
          profile: { side: -1 }, aimRest: 0.25,
          body: { x: 0, y: 0 }, head: { x: 0, y: -100, rotation: 0 },
          aim: { rotation: 0.25 }, eyeL: { x: 0 }, eyeR: { x: 0 },
        };
        const out = [];
        for (let i = 0; i <= 16; i++) {
          const u = Math.sin((i / 16) * Math.PI);
          for (const dir of [-1, 1]) {
            // Each graded on its own too: idleTick only runs the ACTIVE
            // actions, so a shift must not lean on a glance to re-seat the head.
            IDLE_ACTIONS.shift.run(c, u, dir);
            out.push({ what: "shift", bx: c.body.x, hx: c.head.x, hr: c.head.rotation, ar: c.aim.rotation });
            IDLE_ACTIONS.glance.run(c, u, dir);
            out.push({ what: "glance", bx: c.body.x, hx: c.head.x, hr: c.head.rotation, ar: c.aim.rotation });
            setGaze(c, dir * 4 * u, dir * 0.12 * u, dir * 3 * u);   // watchTick's look
            out.push({ what: "look", bx: c.body.x, hx: c.head.x, hr: c.head.rotation, ar: c.aim.rotation });
          }
        }
        console.log(JSON.stringify({ out }));
        """  # noqa: E501
    )
    out = _run_node(driver)["out"]
    assert any(o["bx"] != 0 for o in out), "the idle shift no longer moves the torso"
    assert any(abs(o["ar"] - 0.25) > 1e-6 for o in out), (
        "a profile's look no longer nods"
    )
    for o in out:
        assert o["hx"] == o["bx"], f"the head slid off the neck: {o}"
        assert o["hr"] == 0, f"the head spun about its skull, not its neck: {o}"


@needs_node
def test_the_head_rest_is_recorded_once():
    """`positionCharacters` runs on every `draw(state)`, i.e. on every SSE
    update, and by then an animation has usually moved `head.y`. Recording
    `headBaseY = head.y` there banks that frame's offset as the rest pose, so
    the head random-walks off the neck. It must be recorded only when unset.
    Comments stripped first: the prose explains the very assignment.
    """
    block = function_source("scene.js", "positionCharacters")
    code = "\n".join(line.split("//")[0] for line in block.splitlines())
    assigns = re.findall(r"^.*headBaseY\s*=(?!=).*$", code, re.M)
    assert assigns, "positionCharacters no longer records the head's rest"
    for line in assigns:
        assert re.search(r"if\s*\(\s*char\.headBaseY\s*==\s*null\s*\)", line), (
            f"headBaseY is re-recorded unconditionally on every draw: {line.strip()}"
        )


@needs_node
def test_seated_rest_does_not_touch_the_chair():
    """`restCharacter`'s standing branch resets `container.y/x/rotation/
    scale` - for a seated character those ARE the chair `positionCharacters`
    anchored the trader to, not something an animation should be putting
    back. The seated branch must reset everything SEATED_ANIMATIONS can
    touch (`body`, `head`, the arms, blink) and leave `container` alone."""
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + function_source("character.js", "restAccents")
        + "\n"
        + """
        const blinkCalls = [];
        function setBlink(c, closed) {
          blinkCalls.push(closed); c.blinkClosed = closed;
        }
        function setGaze(c, dx, rot, headShift) {
          c.eyeL.x = c.eyeR.x = dx; c.head.rotation = rot; c.head.x = headShift;
        }
        """
        + function_source("animation.js", "restCharacter")
        + "\n"
        + function_source("animation.js", "restSeatedCharacter")
        + "\n"
        + """
        const c = {
          container: { pose: "seated", x: 41, y: 682, rotation: 0.3, alpha: 0.4,
                       scale: { set() {} } },
          body: { rotation: 0.16, x: 4, y: 2 },
          head: { rotation: 0.1, y: -104, x: 7 },
          mouth: { scale: { y: 2.6 } },
          accents: [
            { rotation: 0.9, restRotation: -0.55, x: 3, restX: 0, scale: { set() {} } },
            { rotation: -0.2, restRotation: 0.5, x: -2, restX: 0, scale: { set() {} } },
          ],
          headBaseY: -108,
          eyeL: {}, eyeR: {},
        };
        restCharacter(c);
        console.log(JSON.stringify({
          containerX: c.container.x, containerY: c.container.y,
          containerRotation: c.container.rotation, containerAlpha: c.container.alpha,
          bodyRotation: c.body.rotation, bodyX: c.body.x, bodyY: c.body.y,
          headY: c.head.y, headRotation: c.head.rotation, headX: c.head.x,
          armRestored: c.accents[0].rotation, armRestored2: c.accents[1].rotation,
          blinkCalls,
        }));
        """
    )
    emitted = _run_node(driver)
    # The chair: untouched. If restCharacter ran the standing branch instead
    # of the seated one, these would come back snapped/zeroed.
    assert emitted["containerX"] == 41
    assert emitted["containerY"] == 682
    assert emitted["containerRotation"] == 0.3
    # Everything SEATED_ANIMATIONS can move: put back.
    assert emitted["bodyRotation"] == 0
    assert emitted["bodyX"] == 0
    assert emitted["bodyY"] == 0
    assert emitted["headY"] == -108
    assert emitted["headRotation"] == 0
    assert emitted["headX"] == 0
    assert emitted["armRestored"] == -0.55
    assert emitted["armRestored2"] == 0.5
    assert False in emitted["blinkCalls"]


@needs_node
def test_the_seated_figure_is_drawn_to_the_chairs_own_proportion():
    """How big the trader is, graded against the furniture he uses.

    This test used to assert the opposite of what it now asserts, and the
    reversal is the finding. It pinned the head *under* the painted backrest
    — and a figure short enough to hide behind an office chair's back is a
    doll, which is exactly what the user saw and said ("his size is relatively
    small comparing to the chair"). The old rule was satisfied by the defect.

    A ratio, so it needs no px/cm and no projection: crown-above-hips against
    backrest-above-seat, both read off the art (`measure_plate_chair`) rather
    than typed here as the literals 462/682 this test used to carry. A person
    in a task chair clears its back by about half again — call it 1.25 to 1.95
    for hand-painted furniture — and the bracket fails from BOTH ends, which a
    'must be under the backrest' rule could never do.

    At the shipped `figure_scale` it reads ~1.7; at the 1.0 that shipped
    through increment 4 it reads 1.08, and that is what this would have caught.
    """
    source = _world_source()
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        # seatedRig's roundRect calls now go through `paint`/`rimStroke`
        # (KI-051, Task 6), which read `BODY_FILL`/`BODY_RIM` and the whole
        # shading chain below - the fake Graphics never reads a fill/stroke
        # argument, but JS still evaluates the expressions building them, so
        # every identifier they touch has to exist. The forearm loop builds
        # its own `new PIXI.Graphics()` rather than reusing the `body`
        # argument, so PIXI needs the same stub.
        + "const BODY_FILL = 0xffffff, BODY_RIM = { color: 0xffffff };\n"
        + _js_const(source, "LIGHT")
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          // `pivot`/`rotation` are real PIXI.Graphics fields and the seated
          // legs are posed with both. A double that omits them does not fail
          // loudly, it throws from inside the code under test — so it is the
          // double that gets fixed, not the page.
          constructor() { this.pivot = { x: 0, y: 0 }; this.rotation = 0; }
          roundRect() { return this; }
          circle() { return this; } poly() { return this; }
          fill() { return this; }
          stroke() { return this; }
        }
        const PIXI = { Graphics: FakeGraphics };
        """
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
        const fakeGfx = { roundRect() { return this; }, circle() { return this; }, poly() { return this; },
                           fill() { return this; }, stroke() { return this; } };
        const accents = [];
        const headY = seatedRig(fakeGfx, accents);
        console.log(JSON.stringify({
          headY, castScale: CAST_SCALE,
          // An arm is an accent that is not a leg bone. It used to be read as
          // `depth === "near"`, and that stopped being true the moment the
          // figure turned: `seatedRig` derives each arm's depth from the yaw
          // now, so at this chair's facing one arm is near and one is far.
          armCount: accents.filter((a) => !a.limb).length,
          armsAreFirst: accents.slice(0, 2).every((a) => !a.limb),
          armDepths: accents.filter((a) => !a.limb).map((a) => a.depth),
        }));
        """  # noqa: E501
    )
    from tools.measure_chair import measure_plate_chair

    emitted = _run_node(driver)
    trader = _manifest()["cast"]["trader"]
    chair = measure_plate_chair()
    # Crown above the hips: the head sits at `headY` and its hair circle
    # (`litCircle(0, -4, 22)` in `character()`) reaches 26 further up.
    HUMAN_CROWN_ABOVE_HEAD_Y = 26
    figure = (
        (abs(emitted["headY"]) + HUMAN_CROWN_ABOVE_HEAD_Y)
        * emitted["castScale"]
        * trader["figure_scale"]
    )
    # ...against the chair's own back, measured behind HIM rather than at the
    # chair's highest painted pixel: the far side of the backrest sits higher
    # on screen only because it is further away.
    backrest = trader["sit_anchor"]["y"] - chair["crown_behind_trader_y"]
    ratio = figure / backrest

    assert 1.25 <= ratio <= 1.95, (
        f"the seated figure stands {figure:.0f}px above its own hips against "
        f"a backrest {backrest}px above the seat (ratio {ratio:.2f}): a person "
        "in an office chair clears its back by about half again, so this is "
        + ("a doll in a grown-up's chair" if ratio < 1.25 else "a giant in a toy one")
    )
    assert emitted["armCount"] == 2, "seatedRig must build exactly two arms"
    # One arm in front of the torso and one behind it, because the figure is
    # turned: hand-tagging both `near` was right only while he faced the
    # camera, and would now draw his far forearm across his own back.
    assert sorted(emitted["armDepths"]) == ["far", "near"], (
        "both arms composite on the same side of a turned torso: "
        f"{emitted['armDepths']}"
    )
    # ...and they are still `accents[0]`/`accents[1]`, which `character()`
    # aliases as `armNear`/`armFar` BY INDEX. The legs are pushed after the
    # arms for exactly this reason, and nothing else in the suite would notice
    # if a future edit pushed a leg bone first and silently re-aliased an arm
    # animation onto a shin.
    assert emitted["armsAreFirst"], (
        "the two arms must stay accents[0] and accents[1] - character() "
        "aliases armNear/armFar by index"
    )
