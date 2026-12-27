"""World page checks: Track P and P5: the plate's anchors reach the page; layout from
the measurements.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import re
import subprocess
import tempfile
from pathlib import Path

import pytest
from _wp_helpers import (
    _catch_clause,
    _eval_roles,
    _js_const,
    _manifest,
    _painted_cast,
    _run_node,
    _served_config,
    _world_source,
    client,
)
from fastapi.testclient import TestClient
from world_node import (
    NODE,
    function_source,
    needs_node,
    world_driver,
)

from api.main import app
from api.templating import WORLD_MODULE_DIR, world_modules
from world.plate import load_manifest

# --- Track P: the plate's anchors reach the page -------------------------------
# The room stops guessing its layout from canvas fractions and reads the
# measured manifest instead. Absence is a first-class answer: no manifest is a
# procedural room, never a blank one.


def test_the_plate_manifest_reaches_the_page():
    body = _world_source()
    assert "const PLATE =" in body
    assert '"plate": "world-plate-btc-eth.png"' in body or (
        '"plate":"world-plate-btc-eth.png"' in body
    )


def test_the_plate_asset_is_actually_served():
    response = client.get("/static/world-plate-btc-eth.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


def test_the_plate_is_addressed_same_origin_like_every_other_asset():
    """KI-045: a third party in the on-air load path white-framed the stream for
    two hours, and KI-047 white-framed it for 36 hours when the renderer died.
    The plate is a new hard on-air dependency of exactly that shape, so the
    manifest may only name a bare filename — never a scheme, a host, or a path
    that could climb out of `/static/`.
    """
    from world.plate import load_manifest

    manifest = load_manifest()
    assert manifest is not None
    assert "/" not in manifest.plate
    assert ":" not in manifest.plate
    body = _world_source()
    assert '"/static/" + PLATE.plate' in body


def test_a_watchlist_symbol_with_no_painted_tube_warns_at_startup(caplog):
    """The ticket's whole claim: a disagreement is a WARNING, never a silent
    mis-render. The plate paints tube bases at fixed positions, so a symbol the
    manifest does not name has nowhere to stand — it would simply not be drawn,
    and nothing on air would say so.
    """
    import logging as _logging

    from api.routers import world as world_router

    class _Spec:
        def __init__(self, symbol):
            self.symbol = symbol
            self.market = "crypto"
            self.predict = True

    class _Watchlist:
        tickers = [_Spec("BTCUSDT"), _Spec("ETHUSDT"), _Spec("SOLUSDT")]

    original = world_router.load_watchlist
    world_router.load_watchlist = lambda: _Watchlist()
    try:
        with caplog.at_level(_logging.WARNING):
            client.get("/world?renderer=pixi")
    finally:
        world_router.load_watchlist = original

    warnings = " ".join(r.getMessage() for r in caplog.records)
    assert "SOLUSDT" in warnings, (
        "a watchlist symbol with no painted tube must be reported, not dropped"
    )


@needs_node
def test_a_plate_that_fails_to_load_degrades_to_the_procedural_room():
    """KI-045's lesson applied to the asset that repeats its shape, and KI-047's
    applied to the page that already went white for 36 hours: the room must
    never be a blank canvas. A texture that will not decode lands in the
    procedural room the stream already ships.
    """
    body = _world_source()
    assert "function drawProceduralRoom()" in body
    draw_plate = function_source("room.js", "drawPlate")
    assert "catch (" in draw_plate
    failure_path = _catch_clause(draw_plate)
    assert "drawProceduralRoom()" in failure_path, (
        "the catch block must draw the fallback room, not merely log"
    )


@needs_node
def test_the_missing_plate_path_also_draws_the_room():
    """No manifest at all is a supported way to run, not a degraded one."""
    draw_plate = function_source("room.js", "drawPlate")
    guard = draw_plate[: draw_plate.index("try")]
    assert "!PLATE_SRC" in guard and "drawProceduralRoom()" in guard


@needs_node
def test_plate_ready_is_claimed_only_on_the_success_path():
    draw_plate = function_source("room.js", "drawPlate")
    assert "plateReady = true" in draw_plate
    failure_path = _catch_clause(draw_plate)
    assert "plateReady = true" not in failure_path


@needs_node
def test_the_room_is_drawn_once_and_the_plate_decides_which():
    """The plan is explicit that `drawRoom()` must be *deleted* from boot, not
    renamed there: leaving the unconditional call draws the procedural room
    underneath the plate on the success path and twice on the failure path,
    and the fallback test can no longer tell the two apart.
    """
    boot = function_source("boot.js", "boot")
    assert "await drawPlate()" in boot
    assert "drawProceduralRoom()" not in boot
    assert "drawRoom()" not in boot


@needs_node
def test_the_canvas_has_a_background_before_the_plate_can_fail():
    """The third rung: no plate, no procedural room, still not a white frame.
    Asserted as an ORDERING inside boot, because the colour literal alone is
    already in every page via the injected theme vars and proves nothing.
    """
    boot = function_source("boot.js", "boot")
    assert boot.index("background: 0x131722") < boot.index("drawPlate()")


@needs_node
def test_the_heartbeat_is_installed_only_after_the_plate_settles():
    """KI-046, and the reason the ordering is not free: `probe_renderer` treats
    an absent beat as the literal blank-renderer signature, because the page
    registers its heartbeat *after* the renderer boots. Installing the interval
    above `await drawPlate()` would let a load that HANGS beat `healthy: true`
    over an advancing ticker and an empty stage — the one failure the guard
    exists to catch, made invisible by its own heartbeat.
    """
    boot = function_source("boot.js", "boot")
    assert boot.index("await drawPlate()") < boot.index("/world/heartbeat")


@needs_node
def test_preview_modes_keep_the_room_and_plate_in_lockstep():
    """`?gallery=1` (drawGallery) and the cast sheet (drawAnimationSheet) both
    toggle layers.room and layers.plate together, on the same VOID_MODE flag —
    KI-051: judging the cast against a background it never stands in. Task 2
    flipped the default (room+plate visible unless `?void=1`), but the two
    layers still have to move together, or a preview mode could hide the
    procedural room while leaving a full pixel-art control room behind the
    specimens (or the reverse).

    A page-wide `body.count(...) >= 2` passes if both copies live in the SAME
    function and the other preview mode hides nothing — this sprint's
    can't-fail shape (`d1ad270`) applied to a count instead of a substring.
    `_js_block` slices each function separately so the two assertions are
    provably about two different regions.
    """

    # KI-064: both gates now apply ONE classification (`applyEvalLayers`,
    # graded by `test_both_eval_gates_classify_through_the_one_rule`), so
    # lockstep is the room and the plate holding the same role in it.
    gallery = function_source("boot.js", "drawGallery")
    assert "STYLES.forEach" in gallery, "not actually the gallery body"
    sheet = function_source("boot.js", "drawAnimationSheet")
    assert "sample.loopAnim" in sheet, "not actually the animation-sheet body"
    roles = _eval_roles()
    assert roles["room"] == roles["plate"] == "scenery", (
        "the room and the plate must share the VOID_MODE-gated scenery role"
    )


# --- P5: layout comes from the measurements, not from canvas fractions -------
#
# The plan's Step 1 for this ticket was four `assert "function anchorFor(" in
# body` checks, which pass on a comment — the same defect as `d1ad270` and the
# Task 4 checks above. These run the emitted layout helpers in node instead, so
# an off-by-tens in the manifest or a fallback that never fires is a failure.

# NODE / needs_node come from world_node (imported above).

CANVAS = {"width": 1920, "height": 960}


_LAYOUT_JS = '''await boot();
const { anchorFor, tubeFor, pillarGeometry, bannerMinHeight, CAST_FRACTIONS, plateReady } = need(
  await W("room.js"), "anchorFor", "tubeFor", "pillarGeometry", "bannerMinHeight",
  "CAST_FRACTIONS", "plateReady");
const { GROUND } = need(await W("cast.js"), "GROUND");
const { app } = need(await W("boot.js"), "app");
const PLATE = CONFIG.plate, PAINTED_CAST = CONFIG.painted_cast;
'''  # noqa: E501


def _layout_driver(body: str, *, plate: bool, manifest: dict | None = None) -> str:
    """The page's own layout helpers, imported from the real modules and run.

    #42: `boot()` runs for real against a PIXI fake whose `Application` is the
    canvas below, so `app` and `plateReady` are set the way the page sets them.
    `plate=False` makes the plate texture fail to load, which is how the page
    reaches `plateReady == false` with a manifest still in the config. Only
    PIXI is faked; the arithmetic under test is the page's.
    """
    plate_json = manifest or _manifest()
    return world_driver(
        _LAYOUT_JS + body,
        config={"plate": plate_json, "painted_cast": _painted_cast(plate_json)},
        plate_loads=plate,
    )


@needs_node
def test_the_cast_stands_where_the_plate_painted_it():
    """GROUND = 0.66 and width * 0.32 put the cast where the canvas said. With
    a plate, the measurements win — the model on the painted floor lane, the
    trader on the seat of the painted chair."""
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify({model: anchorFor("model"),'
            ' trader: anchorFor("trader")}));',
            plate=True,
        )
    )
    cast = _manifest()["cast"]

    assert emitted["model"] == {
        "x": cast["model"]["x"],
        "baseY": cast["model"]["base_y"],
        "pose": "standing",
        # A body with no painted furniture beside it has no chair to face and
        # nothing to be measured against, so both degrade rather than being
        # absent — which is why `character()` needs no branch for the standing
        # cast.
        "facing": None,
        "figureScale": 1,
    }
    assert emitted["trader"] == {
        "x": cast["trader"]["x"],
        "baseY": cast["trader"]["base_y"],
        "pose": "seated",
        # The two measurements the painted chair carries: which way its cushion
        # points, and how big a body sitting in it has to be drawn
        # (`tools/measure_chair.py::measure_seat_axes`).
        "facing": cast["trader"]["facing"],
        "figureScale": cast["trader"]["figure_scale"],
    }

    # And it is the manifest being read, not this plate's numbers being known:
    # a repaint that moves the floor lane moves the model with it.
    repainted = _manifest()
    repainted["cast"] = dict(
        repainted["cast"], model={"x": 111, "base_y": 222, "pose": "standing"}
    )
    moved = _run_node(
        _layout_driver(
            'console.log(JSON.stringify(anchorFor("model")));',
            plate=True,
            manifest=repainted,
        )
    )
    assert moved == {
        "x": 111,
        "baseY": 222,
        "pose": "standing",
        "facing": None,
        "figureScale": 1,
    }


@needs_node
def test_a_settings_key_in_cast_is_not_a_character_on_the_page_either():
    """KI-076: Sprint 16 made `cast` a mixed block - `scale` and `rig_height`
    beside the people - and answered "which of these is a character" once, in
    `PlateManifest.characters()`. The page indexed the raw block, so
    `anchorFor("scale")` found the number 1.25, took it for an anchor and
    returned `{x: undefined}`. The guard has to be on the side that renders."""
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify(anchorFor("scale")));', plate=True
        )
    )

    assert "scale" in _manifest()["cast"], "the manifest no longer poses this risk"
    assert emitted == {
        "x": pytest.approx(1920 * 0.5),
        "baseY": pytest.approx(960 * 0.66),
        "pose": "standing",
        "facing": None,
        "figureScale": 1,
    }, "a settings key resolved to an anchor instead of falling back"


def test_the_cast_payload_reaches_the_page_substituted():
    """An unreplaced `__CAST_JSON__` is a syntax error on the room's own
    boot path - the KI-045 shape, and the reason a placeholder gets its own
    check (a dev server that re-reads templates but not `api/main.py` renders
    exactly this)."""
    body = _world_source(via=TestClient(app))
    assert "__CAST_JSON__" not in body, "placeholder left unreplaced"

    assert "const PAINTED_CAST = WORLD_CONFIG.painted_cast;" in body
    payload = _served_config(body)["painted_cast"]
    assert set(payload) == {"characters", "scale"}
    assert payload["scale"] == load_manifest().cast["scale"]
    assert set(payload["characters"]) == {"model", "trader"}, (
        "the page was handed something other than the people"
    )


def test_the_page_never_indexes_the_raw_cast_block():
    """The class, not the instance: the decision is made server-side and
    injected, so a future call site cannot reach a settings key by name.
    Mirrors `MONITOR_RULES`/`__MONITOR_JS__` for the monitors."""
    offenders = [
        f"{number}: {line.strip()[:90]}"
        for number, line in enumerate(_world_source().splitlines(), start=1)
        if "PLATE.cast" in re.sub(r"//.*$", "", line)
    ]
    assert not offenders, (
        "read the injected PAINTED_CAST instead - PLATE.cast carries settings "
        "as well as people:\n" + "\n".join(offenders)
    )


@needs_node
def test_without_a_plate_the_cast_keeps_the_canvas_fractions_it_has_today():
    """The fallback is not decoration: `drawPlate` degrades to the procedural
    room on any texture failure (KI-045/KI-047), and a room whose cast has no
    floor to stand on is the blank frame by another route."""
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify({model: anchorFor("model"),'
            ' trader: anchorFor("trader")}));',
            plate=False,
        )
    )

    assert emitted["model"]["x"] == pytest.approx(1920 * 0.32)
    assert emitted["trader"]["x"] == pytest.approx(1920 * 0.62)
    assert emitted["model"]["baseY"] == pytest.approx(960 * 0.66)
    assert emitted["model"]["pose"] == "standing"
    assert emitted["trader"]["pose"] == "standing"


@needs_node
def test_a_symbol_the_plate_never_painted_has_no_tube():
    """`watchlist_disagreements` warns about it at startup; the renderer must
    also not invent a bore for it."""
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify({btc: tubeFor("BTCUSDT"),'
            ' sol: tubeFor("SOLUSDT")}));',
            plate=True,
        )
    )

    assert emitted["sol"] is None
    assert emitted["btc"]["base_y"] == _manifest()["tubes"][0]["base_y"]


@needs_node
def test_a_pillar_is_drawn_inside_the_tube_the_plate_painted():
    """The ticket's headline claim, as arithmetic: the bar's foot sits on the
    painted base, it is the painted width, it is centred in the painted bore,
    and a maximum-pressure pillar cannot outgrow the housing."""
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify(['
            'pillarGeometry("BTCUSDT", 0.1, 0),'
            'pillarGeometry("BTCUSDT", 99, 0),'
            'pillarGeometry("ETHUSDT", 0.1, 1)]));',
            plate=True,
        )
    )
    btc, btc_full, eth = emitted
    tubes = {t["symbol"]: t for t in _manifest()["tubes"]}

    assert btc["baseY"] == tubes["BTCUSDT"]["base_y"]
    assert btc["width"] == tubes["BTCUSDT"]["width"]
    assert btc["x"] == tubes["BTCUSDT"]["x"] - tubes["BTCUSDT"]["width"] / 2
    assert btc_full["height"] == tubes["BTCUSDT"]["height"], "a full tube overflows"
    assert eth["baseY"] == tubes["ETHUSDT"]["base_y"]
    # KI-055: the cap's squash is the painted bore's own, not a guess -
    # pillarGeometry carries it so drawPillars never has to re-derive a tube.
    assert btc["boreRy"] == tubes["BTCUSDT"]["bore_ry"]
    assert eth["boreRy"] == tubes["ETHUSDT"]["bore_ry"]


@needs_node
def test_without_a_plate_the_pillars_march_off_toward_the_corner_as_before():
    emitted = _run_node(
        _layout_driver(
            'console.log(JSON.stringify(['
            'pillarGeometry("BTCUSDT", 0.1, 0),'
            'pillarGeometry("ETHUSDT", 0.1, 1)]));',
            plate=False,
        )
    )
    first, second = emitted

    assert first["x"] == pytest.approx(1920 * 0.80)
    assert second["x"] == pytest.approx(1920 * 0.80 + 132)
    assert first["width"] == 54
    assert first["baseY"] == pytest.approx(960 * 0.66)
    # No painted tube means no measured squash either - this must degrade to
    # a finite fraction of the (also-fallback) width, never NaN/undefined
    # reaching g.ellipse(), the same "no plate, no throw" rule CONTACT/
    # rampLevel hold above.
    assert first["boreRy"] == pytest.approx(54 * 0.13)


@needs_node
def test_the_cast_is_placed_from_its_anchor_every_frame():
    """`character()` sets a y once; `positionCharacters()` overwrites x AND y
    on every draw and is therefore the only placement that survives. The plan
    pointed this ticket at `character()`, where the write is dead."""
    block = function_source("scene.js", "positionCharacters")
    assert 'anchorFor("model")' in block
    assert 'anchorFor("trader")' in block
    assert "app.screen.width * 0.32" not in block, (
        "the fraction must live in anchorFor's fallback, not beside it"
    )


@needs_node
def test_the_banner_sits_on_the_quiet_strip_the_plate_left_for_it():
    """The plate reserves a top band. Bind the banner to the measurement, so a
    repaint that moves the strip moves the text with it rather than hanging it
    over a painted detail.

    The first version of this test asserted `"PLATE.bands.top" in drawPlate`
    and survived hardcoding the height to 60px — the key still appeared in the
    guard. That is the fourth test this sprint whose name outran its assertion,
    so the height is a value now and the test runs it.
    """
    emitted = _run_node(
        _layout_driver("console.log(JSON.stringify(bannerMinHeight()));", plate=True)
    )
    assert emitted == _manifest()["bands"]["top"]

    without = _run_node(
        _layout_driver("console.log(JSON.stringify(bannerMinHeight()));", plate=False)
    )
    assert without is None, "no plate, no painted strip to sit on"

    # The shipped band happens to be 60, so the assertion above cannot tell
    # `PLATE.bands.top` from a literal 60. A repainted manifest can.
    repainted = _manifest()
    repainted["bands"] = dict(repainted["bands"], top=88)
    assert (
        _run_node(
            _layout_driver(
                "console.log(JSON.stringify(bannerMinHeight()));",
                plate=True,
                manifest=repainted,
            )
        )
        == 88
    )


@needs_node
def test_the_painted_band_is_what_the_banner_is_actually_set_to():
    """The value above is only worth having if drawPlate applies it."""
    block = function_source("room.js", "drawPlate")
    assert "bannerMinHeight()" in block
    assert 'banner.style.minHeight = bandHeight + "px"' in block


def test_the_banner_bar_is_no_taller_than_its_strip():
    """KI-071: `min-height` is set to the painted quiet strip (60px), but with
    the default `content-box` sizing it bounds the CONTENT, and the padding
    (14px top from the placement, 8.8px bottom from the CSS) is added on top —
    an ~83px translucent bar hanging ~23px onto the painted room, the "text
    over painted detail" failure the band exists to prevent. The bar's BORDER
    box has to be the strip. Comments stripped: the prose names the rule."""
    css = re.search(r"#banner\s*\{([^}]*)\}", _world_source()).group(1)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert re.search(r"box-sizing\s*:\s*border-box", css), (
        "#banner's min-height bounds its content box, so the padding pushes "
        "the bar past the quiet strip it was measured to fill"
    )


@needs_node
def test_a_throwing_builder_degrades_to_a_clean_procedural_room():
    """Review round 4: `plateReady = true` used to sit ABOVE both builders, so
    a throw inside either left it true while the catch drew the procedural
    room underneath the plate sprite already added — plate and procedural
    room composited, a darkened double-exposure. `buildGlows` is made to
    fully SUCCEED here and `buildMonitorGraphics` is what throws (PLATE.screens
    set to a non-iterable) — the shape the review actually found, where the
    first builder can complete before the second fails, so this is a claim
    about the whole try block having run, not just about one line's position
    in the text. Runs the real `drawPlate`/`drawProceduralRoom` against fakes
    that RECORD what was actually built and torn down — not a substring check
    on source order, which a moved-but-still-early assignment would still
    satisfy.
    """
    source = _world_source()
    driver = (
        "const PLATE = {glow: [{x: 10, y: 20, w: 30, h: 40}], screens: 5,\n"
        "  canvas: [1920, 960]};\n"
        'const PLATE_SRC = "/static/plate.png";\n'
        "let plateReady = false;\n"
        + _js_const(source, "GROUND")
        + _js_const(source, "CELL")
        + _js_const(source, "GLOW_COLOR")
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "GLOW_SPREAD")
        + "let glows = [];\n"
        + "let glowTexture = null;\n"
        + "const monitorGraphics = {};\n"
        + "let floorLine, wall, floorPlane, vignette;\n"
        + """
        class FakeGraphics {
          addChild(c) { (this.children || (this.children = [])).push(c); return c; }
          clear() { return this; }
          rect() { return this; }
          fill() { return this; }
        }
        class FakeContainer {
          constructor() { this.children = []; }
          addChild(...kids) { this.children.push(...kids); return kids[0]; }
          removeChildren() { this.children = []; }
        }
        class FakeTexture { constructor() { this.source = {}; } }
        class FakeSprite {
          constructor(texture) {
            this.texture = texture; this.width = 0; this.height = 0;
            this.anchor = { set() {} }; this.position = { set() {} };
          }
        }
        const fakeCtx = {
          createRadialGradient() { return { addColorStop() {} }; },
          createLinearGradient() { return { addColorStop() {} }; },
          fillRect() {},
        };
        const fakeCanvas = { getContext() { return fakeCtx; } };
        const document = {
          createElement() { return fakeCanvas; },
          getElementById() { return null; },
        };
        const PIXI = {
          Graphics: FakeGraphics,
          Container: FakeContainer,
          FillGradient: class { constructor(opts) { this.opts = opts; } },
          Sprite: FakeSprite,
          Texture: { from() { return new FakeTexture(); } },
          Assets: { load: async () => new FakeTexture() },
        };
        const layers = {
          plate: new FakeContainer(),
          room: new FakeContainer(),
          glow: new FakeContainer(),
          monitors: new FakeContainer(),
        };
        const app = {
          stage: new FakeContainer(), screen: { width: 1920, height: 960 },
        };
        """
        + function_source("room.js", "gradientSprite")
        + "\n"
        + function_source("room.js", "layoutRoom")
        + "\n"
        + function_source("room.js", "drawProceduralRoom")
        + "\n"
        + function_source("ambient.js", "glowShapes")
        + "\n"
        + function_source("ambient.js", "glowLightTexture")
        + "\n"
        + function_source("ambient.js", "buildGlows")
        + "\n"
        + function_source("monitors.js", "buildMonitorGraphics")
        + "\n"
        # `drawPlate` calls this on its success path, so the driver has to
        # carry it. Leaving it out made `drawPlate` die on a ReferenceError
        # before `buildGlows` ever ran, which this test caught as a glow
        # count of 0 — the same "a driver that throws is an absent test"
        # shape as KI-085, found here by the suite instead of by a sprint.
        + function_source("room.js", "drawForeground")
        + "\n"
        + function_source("room.js", "drawPlate")
        + "\n"
        + """
        drawPlate().then(() => {
          console.log(JSON.stringify({
            plateReady,
            plateChildren: layers.plate.children.length,
            roomChildren: layers.room.children.length,
            stageChildren: app.stage.children.length,
            glowChildrenBuilt: layers.glow.children.length,
          }));
        }).catch((err) => { console.error(err.stack || err); process.exit(1); });
        """
    )
    emitted = _run_node(driver)
    assert emitted["plateReady"] is False, (
        "buildGlows succeeded before buildMonitorGraphics threw — "
        "plateReady must still end up false"
    )
    assert emitted["plateChildren"] == 0, (
        "the plate sprite added before the throw must be stripped in the "
        "catch, or the procedural room draws underneath it"
    )
    assert emitted["roomChildren"] == 3, "drawProceduralRoom must actually run"
    assert emitted["stageChildren"] == 1, "the vignette must be added to the stage"
    # buildGlows fully succeeded before the second builder threw, so its
    # one glow is still sitting in layers.glow — harmless only because
    # applyGlow's own plateReady guard (tested separately) keeps it unlit,
    # not because this catch block cleared it too.
    assert emitted["glowChildrenBuilt"] == 1


@needs_node
def test_the_rendered_page_is_valid_javascript():
    """Nothing else here would notice a broken brace.

    Every other check in this file reads the page as TEXT — brace-matched
    blocks, substring rules, functions lifted out and run in isolation. All of
    them stay green on a page that a browser refuses to parse, and a page that
    will not parse is a white frame: KI-045 and KI-047 by a third route, this
    time self-inflicted. `drawPlate`'s fallback cannot save it either, because
    a syntax error means no code runs at all.
    """
    # #42: the script is ES modules now; each is checked as a module (the
    # package.json makes node parse them as the browser does, strict ESM).
    page = client.get("/world?renderer=pixi").text
    assert not re.findall(r"<script>(.*?)</script>", page, re.S), (
        "inline script is back"
    )
    modules = world_modules()
    assert modules, "the page has no module to check"
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "package.json").write_text('{"type": "module"}')
        for name in modules:
            path = Path(tmp) / name
            path.write_text((WORLD_MODULE_DIR / name).read_text())
            result = subprocess.run(
                [NODE, "--check", str(path)], capture_output=True, text=True, timeout=30
            )
            assert result.returncode == 0, f"{name}: {result.stderr}"
