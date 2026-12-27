"""World page checks: M2: live candles in the painted monitors.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import re

from _wp_helpers import (
    _catch_clause,
    _eval_roles,
    _js_const,
    _manifest,
    _run_node,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)

# --- M2: live candles in the painted monitors --------------------------------
# world/monitors.py already decided every rule (bars_that_fit/is_drawable/
# stale_alpha_for) under test; this ticket only wires the injected constants
# and functions into drawCandles()/pollBars() and never re-derives them.


def test_candles_are_polled_not_streamed():
    """KI-013: eight browser sources share one Chromium network stack with a
    6-connections-per-origin limit. A second SSE stream on this page is how the
    room went blank for a week."""
    body = _world_source()
    assert "/bars/" in body
    candles = body.split("function pollBars(")[1][:1500]
    assert "EventSource" not in candles


def test_an_empty_or_undrawable_screen_renders_dark_glass():
    """Never an empty axis, never a flat line at zero: the plate's own painted
    dark glass is the honest rendering of 'no data'."""
    body = _world_source()
    draw = body.split("function drawCandles(")[1][:2000]
    assert "isDrawable(screen)" in draw
    # The rule is injected, not restated: one definition, per KI-019.
    assert "function isDrawable(" in body
    assert "function barsThatFit(" in body


def test_stale_bars_dim_instead_of_posing_as_the_present():
    """AMENDED 2026-08-26 (M1). The two substring asserts this test used to
    carry both ship inside `__MONITOR_RULES_JSON__` whether or not the page
    calls the rule, so they passed on a page that restated the threshold
    inline - the second copy of a rule that KI-019 is named after. Pin the
    CALL, and pin that the page does not re-derive it."""
    body = _world_source()
    draw = body.split("function drawCandles(")[1][:2000]
    # S24 detail B: the arithmetic moved into rules.js `candleLayout`, shared
    # with the 3D room; drawCandles calls it, and it calls the rule.
    assert "candleLayout(" in draw
    assert "staleAlpha(" in function_source("rules.js", "candleLayout")
    assert "function staleAlpha(" in body
    assert "stale_after_seconds" not in draw, "the threshold is read, not restated"


@needs_node
def test_the_monitor_graphics_are_built_once_not_per_poll_or_per_tick():
    """B2's own lesson, restated for this ticket: a `new PIXI.Graphics()`
    inside the per-poll draw function or the poll loop itself is the exact
    cost B2 had to walk back on a box that also encodes 1080p. It must be
    built exactly once, from the plate-success path, mirroring
    `buildGlows()`."""
    draw = function_source("monitors.js", "drawCandles")
    assert "new PIXI.Graphics()" not in draw, (
        "drawCandles must reuse a Graphics keyed by screen.id, not build one"
    )
    assert "addChild" not in draw, (
        "KI-052: drawCandles runs once per screen per poll, forever - "
        "anything it adds to a layer (e.g. a quad mask) leaks unboundedly. "
        "The mask belongs in buildMonitorGraphics, built once, like `g` "
        "itself"
    )
    poll = function_source("monitors.js", "pollBars")
    assert "new PIXI.Graphics()" not in poll

    build = function_source("monitors.js", "buildMonitorGraphics")
    assert "new PIXI.Graphics()" in build
    assert "layers.monitors.addChild(" in build, (
        "monitor graphics must land in their OWN layer (layers.monitors), "
        "above layers.glow so it does not wash out the candles, and NOT in "
        "layers.props - that container is wiped and rebuilt every draw() "
        "cycle (drawPillars), a different lifecycle than build-once"
    )
    assert "layers.props" not in build, (
        "buildMonitorGraphics must not touch layers.props at all"
    )

    # Built alongside buildGlows(), on the plate SUCCESS path only.
    draw_plate = function_source("room.js", "drawPlate")
    assert "buildMonitorGraphics()" in draw_plate
    failure_path = _catch_clause(draw_plate)
    assert "buildMonitorGraphics()" not in failure_path


def _monitor_driver(*, plate_ready: bool) -> str:
    """The page's own `buildMonitorGraphics`/`drawCandles`/`pollBars`, run
    against the real manifest's `screens`, with only `PIXI.Graphics`,
    `layers.monitors` and `fetch` stubbed. The stub records what was actually
    built/drawn/fetched rather than asserting on source text — the
    `_glow_driver` pattern applied to the monitors. `layers.monitors` is the
    monitors' OWN container (Finding 1, review round 1) — not `layers.props`,
    which has a different, per-cycle wipe-and-rebuild contract.
    """
    source = _world_source()
    screens = _manifest()["screens"]
    return (
        f"const PLATE = {json.dumps({'screens': screens})};\n"
        f"const plateReady = {str(plate_ready).lower()};\n"
        "let graphicsBuilt = 0;\n"
        "class FakeGraphics {\n"
        "  addChild(c) { (this.children || (this.children = [])).push(c); return c; }\n"
        "  constructor() {\n"
        "    graphicsBuilt++;\n"
        "    this.rects = []; this.fills = []; this.cleared = 0; this.alpha = 1;\n"
        "  }\n"
        "  clear() { this.cleared++; this.rects = []; this.fills = []; return this; }\n"
        "  rect(x, y, w, h) { this.rects.push([x, y, w, h]); return this; }\n"
        "  poly(points) { this.polyPoints = points; return this; }\n"
        "  fill(color) { this.fills.push(color); return this; }\n"
        "}\n"
        "const PIXI = { Graphics: FakeGraphics };\n"
        "const layers = { monitors: { children: [],\n"
        "  removeChildren() { this.children = []; },\n"
        "  addChild(...items) { this.children.push(...items); } } };\n"
        "const monitorGraphics = {};\n"
        + function_source("tiers.js", "snap")
        + "\n"
        + _js_const(source, "CELL")
        + "\n"
        + _js_const(source, "MONITOR_RULES")
        + "\n"
        + function_source("monitors.js", "barsThatFit")
        + "\n"
        + function_source("monitors.js", "isDrawable")
        + "\n"
        + function_source("monitors.js", "staleAlpha")
        + "\n"
        + function_source("rules.js", "candleLayout")
        + "\n"
        + function_source("monitors.js", "buildMonitorGraphics")
        + "\n"
        + function_source("monitors.js", "drawCandles")
        + "\n"
    )


FRESH_TS = "2099-01-01T00:00:00+00:00"
STALE_TS = "2020-01-01T00:00:05+00:00"


def _sample_bars(*, ts_iso: str, flat: bool = False) -> list:
    """A short, drawable run of 1m bars, oldest first — the shape
    `get_price_bars` actually returns."""
    if flat:
        return [
            {"timestamp": ts_iso, "open": 100, "high": 100, "low": 100, "close": 100}
            for _ in range(20)
        ]
    bars = []
    price = 100.0
    for i in range(20):
        o, c = price, price + (1 if i % 2 == 0 else -1)
        bars.append({
            "timestamp": ts_iso if i == 19 else "2020-01-01T00:00:00+00:00",
            "open": o, "high": max(o, c) + 1, "low": min(o, c) - 1, "close": c,
        })
        price = c
    return bars


@needs_node
def test_drawCandles_executed_stays_dark_glass_for_too_small_no_data_and_flat_span():
    """Three honest-state paths, run for real rather than grepped: a screen
    below the legibility floor, a drawable screen with no bars, and a
    drawable screen whose bars have zero price span. All three must draw
    nothing — never an empty axis, never a flat line at zero."""
    driver = _monitor_driver(plate_ready=True) + (
        "buildMonitorGraphics();\n"
        "const small = { id: 'small', x: 0, y: 0, w: 40, h: 30, role: 'chart',"
        " symbol: 'BTCUSDT' };\n"
        "const drawable = PLATE.screens[0];\n"
        f"const freshBars = {json.dumps(_sample_bars(ts_iso=FRESH_TS))};\n"
        f"const flatBars = {json.dumps(_sample_bars(ts_iso=FRESH_TS, flat=True))};\n"
        "monitorGraphics.small = new PIXI.Graphics();\n"
        # Snapshot rects/cleared as plain numbers IMMEDIATELY after each call.
        # `drawable` shares ONE Graphics across the noData/flatSpan cases
        # (buildMonitorGraphics keys by screen.id, and both reuse
        # PLATE.screens[0]) - holding onto the *object* instead and reading it
        # only at the end would report the state after the LAST draw for
        # every earlier case too, since it is the same reference throughout.
        "drawCandles(small, freshBars);\n"
        "const tooSmall = { rects: monitorGraphics.small.rects.length,"
        " cleared: monitorGraphics.small.cleared };\n"
        "drawCandles(drawable, []);\n"
        "const noData = { rects: monitorGraphics[drawable.id].rects.length,"
        " cleared: monitorGraphics[drawable.id].cleared };\n"
        "drawCandles(drawable, flatBars);\n"
        "const flatSpan = { rects: monitorGraphics[drawable.id].rects.length,"
        " cleared: monitorGraphics[drawable.id].cleared };\n"
        "console.log(JSON.stringify({ tooSmall, noData, flatSpan }));\n"
    )
    emitted = _run_node(driver)
    assert emitted["tooSmall"]["rects"] == 0, "too small a screen still drew candles"
    assert emitted["tooSmall"]["cleared"] >= 1, "dark glass still clears stale geometry"
    assert emitted["noData"]["rects"] == 0, "no bars still drew candles"
    assert emitted["flatSpan"]["rects"] == 0, "a zero price span still drew candles"


@needs_node
def test_drawCandles_executed_draws_fresh_candles_and_dims_stale_ones():
    """The success path, run for real: a drawable screen with real bars draws
    at least one candle at full opacity when the newest bar is fresh, and the
    injected `staleAlpha` — not a second copy of the threshold — dims it when
    the newest bar is old."""
    from world.monitors import STALE_ALPHA

    driver = _monitor_driver(plate_ready=True) + (
        "buildMonitorGraphics();\n"
        "const drawable = PLATE.screens[0];\n"
        f"const freshBars = {json.dumps(_sample_bars(ts_iso=FRESH_TS))};\n"
        f"const staleBars = {json.dumps(_sample_bars(ts_iso=STALE_TS))};\n"
        "drawCandles(drawable, freshBars);\n"
        "const fresh = { rects: monitorGraphics[drawable.id].rects.length,"
        " fills: monitorGraphics[drawable.id].fills.length,"
        " alpha: monitorGraphics[drawable.id].alpha };\n"
        "drawCandles(drawable, staleBars);\n"
        "const stale = { rects: monitorGraphics[drawable.id].rects.length,"
        " alpha: monitorGraphics[drawable.id].alpha };\n"
        "console.log(JSON.stringify({ fresh, stale }));\n"
    )
    emitted = _run_node(driver)
    assert emitted["fresh"]["rects"] > 0, (
        "a drawable screen with fresh bars drew nothing"
    )
    assert emitted["fresh"]["fills"] > 0
    assert emitted["fresh"]["alpha"] == 1, "fresh data must render at full strength"
    assert emitted["stale"]["rects"] > 0, "stale data must still be drawn, only dimmed"
    assert emitted["stale"]["alpha"] == STALE_ALPHA, (
        "stale alpha did not match world.monitors.STALE_ALPHA - the page and "
        "the server disagree about the injected rule"
    )


@needs_node
def test_buildMonitorGraphics_keys_by_screen_id_and_lands_in_monitors():
    """Exactly one candle Graphics per painted screen, keyed by `screen.id`,
    and parented under its OWN layer, `layers.monitors` — never `layers.glow`
    (additive glow would wash the candles out), never `layers.chars`, and
    (Finding 1, review round 1) never `layers.props` either, since that
    container is wiped and rebuilt every draw() cycle.

    KI-052: each screen also gets a quad mask, built once here alongside its
    candle Graphics (never inside drawCandles, which runs every poll forever
    - see test_the_monitor_graphics_are_built_once_not_per_poll_or_per_tick).
    That doubles the Graphics/children counts below; the mask itself is
    checked against the manifest's own `quad`, not just counted.
    """
    driver = _monitor_driver(plate_ready=True) + (
        "buildMonitorGraphics();\n"
        "console.log(JSON.stringify({\n"
        "  built: graphicsBuilt,\n"
        "  ids: Object.keys(monitorGraphics).sort(),\n"
        "  inMonitors: layers.monitors.children.length,\n"
        "  sameRef: monitorGraphics[PLATE.screens[0].id]"
        " === layers.monitors.children[0],\n"
        "  masks: Object.fromEntries(Object.entries(monitorGraphics).map(\n"
        "    ([id, g]) => [id, g.mask ? g.mask.polyPoints : null])),\n"
        "}));\n"
    )
    emitted = _run_node(driver)
    manifest_screens = {s["id"]: s for s in _manifest()["screens"]}
    manifest_ids = sorted(manifest_screens)
    assert emitted["ids"] == manifest_ids
    # One candle Graphics per screen, plus one quad mask per screen THAT
    # CARRIES A QUAD - not every screen, per review round 1's own
    # test_a_screen_with_no_quad_still_gets_a_graphics_but_no_mask, which
    # blesses a quad-less screen as legitimate. `2 * len(manifest_ids)`
    # silently assumed every screen has a quad; it and that test contradict
    # each other the moment a real manifest ships a quad-less screen.
    masked_ids = [sid for sid in manifest_ids if manifest_screens[sid].get("quad")]
    assert masked_ids, "no manifest screens carry a quad to check for a mask"
    assert emitted["built"] == len(manifest_ids) + len(masked_ids)
    assert emitted["inMonitors"] == len(manifest_ids) + len(masked_ids)
    assert emitted["sameRef"] is True
    for screen_id in masked_ids:
        quad = manifest_screens[screen_id]["quad"]
        assert emitted["masks"][screen_id] == [c for point in quad for c in point], (
            f"{screen_id}: candle Graphics mask does not match its own quad"
        )


@needs_node
def test_a_screen_with_no_quad_still_gets_a_graphics_but_no_mask():
    """KI-052 review round 1, MINOR 4: `screen.quad` is optional in the
    manifest schema (nothing forbids a future screen without one, and
    `screen.quad.flat()` on `undefined` would throw), so
    `buildMonitorGraphics` guards on it with `if (screen.quad)`. Every other
    degrade path on this page (`rampLevel`, `CONTACT`, the no-plate
    fallbacks) has a test, because the failure path is the one that runs
    unattended at 3am - this drives the real `buildMonitorGraphics` against
    a manifest with one quad-less screen and one normal one, and checks both
    still get their candle Graphics (nothing throws, nothing is skipped)
    while only the quad-less one is left unmasked."""
    driver = (
        "const PLATE = { screens: [\n"
        "  { id: 'no-quad', x: 0, y: 0, w: 200, h: 100, role: 'chart' },\n"
        "  { id: 'has-quad', x: 0, y: 0, w: 200, h: 100, role: 'chart',\n"
        "    quad: [[0, 0], [200, 0], [200, 100], [0, 100]] },\n"
        "] };\n"
        "class FakeGraphics {\n"
        "  addChild(c) { (this.children || (this.children = [])).push(c); return c; }\n"
        "  poly(points) { this.polyPoints = points; return this; }\n"
        "  fill() { return this; }\n"
        "}\n"
        "const PIXI = { Graphics: FakeGraphics };\n"
        "const layers = { monitors: { children: [],\n"
        "  addChild(...items) { this.children.push(...items); } } };\n"
        "const monitorGraphics = {};\n"
        + function_source("monitors.js", "buildMonitorGraphics")
        + "\n"
        + "buildMonitorGraphics();\n"
        + "console.log(JSON.stringify({\n"
        + "  inMonitors: layers.monitors.children.length,\n"
        + "  ids: Object.keys(monitorGraphics).sort(),\n"
        + "  noQuadMask: monitorGraphics['no-quad'].mask || null,\n"
        + "  hasQuadMask: !!monitorGraphics['has-quad'].mask,\n"
        + "}));\n"
    )
    emitted = _run_node(driver)
    assert emitted["ids"] == ["has-quad", "no-quad"], (
        "both screens must still get a candle Graphics, guard or not"
    )
    # One candle Graphics for the quad-less screen, plus a candle Graphics
    # AND a mask for the other - the guard skips only the mask, not the
    # screen.
    assert emitted["inMonitors"] == 3
    assert emitted["noQuadMask"] is None, "a quad-less screen must not get a mask"
    assert emitted["hasQuadMask"] is True


@needs_node
def test_drawPillars_never_touches_the_monitors_layer():
    """Review round 1, Finding 1: the monitor Graphics moved into their OWN
    container (`layers.monitors`), a stage sibling built once by
    `buildMonitorGraphics()` and never wiped by anyone else — the same
    contract `layers.glow` already has via `buildGlows()`. `drawPillars`
    only ever owns `layers.props` (its per-cycle wipe-and-rebuild container
    for pillars/caps/labels/the history line); it must never reach into
    `layers.monitors` at all. This passes because nothing wipes the monitors,
    not because something puts them back - the earlier version of this test
    (a re-append patch over the wipe) is exactly the shape the reviewer flagged:
    it worked, but nothing structurally stopped a future `layers.props`
    consumer from wiping and forgetting to re-append, with a blank monitor on
    air as the failure mode.
    """
    probe = "{ id: 'probe' }"
    driver = (
        "const SYMBOLS = [];\n"
        "const CELL = 4;\n"
        "function snap(v) { return v; }\n"
        "let monitorsWiped = false;\n"
        f"const probe = {probe};\n"
        "const layers = {\n"
        "  props: { children: [],\n"
        "    removeChildren() { this.children = []; },\n"
        "    addChild(...items) { this.children.push(...items); } },\n"
        "  monitors: { children: [probe],\n"
        "    removeChildren() { monitorsWiped = true; this.children = []; },\n"
        "    addChild(...items) { this.children.push(...items); } },\n"
        "};\n"
        "function label() { return {}; }\n"
        "function pillarGeometry() {\n"
        "  return { x: 0, baseY: 0, width: 1, height: 1 };\n"
        "}\n"
        "class FakeGraphics {\n"
        "  addChild(c) { (this.children || (this.children = [])).push(c);"
        " return c; }\n"
        "  rect() { return this; }\n"
        "  fill() { return this; }\n"
        "}\n"
        "const PIXI = { Graphics: FakeGraphics };\n"
        + function_source("room.js", "drawPillars")
        + "\n"
        "drawPillars({ symbols: {} });\n"
        "console.log(JSON.stringify({\n"
        "  stillThere: layers.monitors.children.includes(probe),\n"
        "  monitorsCount: layers.monitors.children.length,\n"
        "  monitorsWiped,\n"
        "}));\n"
    )
    emitted = _run_node(driver)
    assert emitted["stillThere"] is True, (
        "drawPillars() must never disturb layers.monitors' children"
    )
    # Not just "the probe is still there somewhere" - exactly the one child it
    # started with, so a stray non-destructive addChild() onto the wrong layer
    # (adding without removing) is caught too, not only a wipe.
    assert emitted["monitorsCount"] == 1, (
        "drawPillars() added something to layers.monitors - it does not own "
        "that container"
    )
    assert emitted["monitorsWiped"] is False, (
        "drawPillars() must never call removeChildren() on layers.monitors "
        "at all - it does not own that container"
    )


@needs_node
def test_pollBars_never_fetches_when_there_is_no_plate():
    """Override 4: PLATE may be null and plateReady may be false. `pollBars`
    must be a clean no-op then, not a per-screen exception every 20s."""
    driver = (
        "const PLATE = null;\nconst PAINTED_CAST = null;\n"
        "const plateReady = false;\n"
        "let fetchCalls = 0;\n"
        "function fetch() { fetchCalls++; throw new Error('must not fetch'); }\n"
        "function drawCandles() { throw new Error('must not draw'); }\n"
        + _js_const(_world_source(), "BARS_POLL_MS")
        + "\n"
        + function_source("monitors.js", "pollBars")
        + "\n"
        "pollBars().then(() => console.log(JSON.stringify({ fetchCalls })));\n"
    )
    emitted = _run_node(driver)
    assert emitted["fetchCalls"] == 0


@needs_node
def test_pollBars_only_polls_chart_screens_with_a_symbol_and_degrades_on_failure():
    """Three screens: one not a chart, one a chart with no symbol assigned yet,
    one real. Only the real one is fetched, using the exact `/bars/{symbol}
    ?interval=1m&limit=120` path this ticket is pinned to. A non-OK response
    and a thrown fetch both degrade to dark glass (`drawCandles(screen, [])`),
    never a stale claim."""
    source = _world_source()
    driver = (
        "const PLATE = { screens: [\n"
        "  { id: 'tube', role: 'gauge', symbol: 'BTCUSDT' },\n"
        "  { id: 'blank', role: 'chart', symbol: null },\n"
        "  { id: 'live', role: 'chart', symbol: 'BTCUSDT' },\n"
        "  { id: 'bad', role: 'chart', symbol: 'DOGEUSDT' },\n"
        "  { id: 'down', role: 'chart', symbol: 'ETHUSDT' },\n"
        "] };\n"
        "const plateReady = true;\n"
        "const fetchUrls = [];\n"
        "const drawnWith = {};\n"
        "function drawCandles(screen, bars) { drawnWith[screen.id] = bars; }\n"
        "function fetch(url) {\n"
        "  fetchUrls.push(url);\n"
        # A real 4xx/5xx Response still carries a `.json()` method - a fetch
        # stub that omits it would make an unguarded `!res.ok` mutant fail via
        # the generic catch instead of via the guard actually missing, which
        # proves nothing about the guard itself. This body is shaped like a
        # SUCCESS payload on purpose, so skipping the check would draw it as
        # if it were real data instead of dark glass.
        "  if (url.includes('DOGEUSDT')) return Promise.resolve({ ok: false,"
        " json: () => Promise.resolve({ data: { bars: [{ open: 9, high: 9,"
        " low: 9, close: 9, timestamp: '2001-01-01T00:00:00+00:00' }] } }) });\n"
        "  if (url.includes('ETHUSDT'))"
        " return Promise.reject(new Error('network down'));\n"
        "  return Promise.resolve({ ok: true, json: () => Promise.resolve(\n"
        "    { data: { bars: [{ open: 1, high: 2, low: 0, close: 1,"
        " timestamp: '2099-01-01T00:00:00+00:00' }] } }) });\n"
        "}\n"
        + _js_const(source, "BARS_POLL_MS")
        + "\n"
        + function_source("monitors.js", "pollBars")
        + "\n"
        "pollBars().then(() =>"
        " console.log(JSON.stringify({ fetchUrls, drawnWith })));\n"
    )
    emitted = _run_node(driver)
    assert emitted["fetchUrls"] == [
        "/bars/BTCUSDT?interval=1m&limit=120",
        "/bars/DOGEUSDT?interval=1m&limit=120",
        "/bars/ETHUSDT?interval=1m&limit=120",
    ], "must skip the non-chart and symbol-less screens, and poll the rest in order"
    assert emitted["drawnWith"]["live"][0]["close"] == 1
    assert emitted["drawnWith"]["bad"] == [], "a non-OK response must draw dark glass"
    assert emitted["drawnWith"]["down"] == [], "a thrown fetch must draw dark glass"
    assert "tube" not in emitted["drawnWith"]
    assert "blank" not in emitted["drawnWith"]


@needs_node
def test_the_gallery_keeps_the_room_it_is_judged_against():
    body = function_source("boot.js", "drawGallery")
    # The specimens must stand in the room by default. This is KI-051's root
    # cause: the tool used to judge the cast deleted the picture.
    assert "layers.plate.visible = false" not in body
    assert "applyEvalLayers()" in body and _eval_roles()["plate"] == "scenery"


@needs_node
def test_the_gallery_hides_the_live_monitors():
    # Observed 2026-09-01: live candles drew straight over the specimens.
    body = function_source("boot.js", "drawGallery")
    assert "applyEvalLayers()" in body and _eval_roles()["monitors"] == "content"


@needs_node
def test_the_gallery_hides_the_rooms_own_nameplates():
    # Observed 2026-09-07 (this ticket's own screenshot): `layers.nameplates`
    # is built once at fixed canvas coordinates, independent of the room
    # characters `setCharacterVisible` hides here — left visible, "MODEL"/
    # "TRADER" drew straight over whichever grid cell happened to land on
    # that spot. Same failure shape, same fix, as the monitors sibling above.
    body = function_source("boot.js", "drawGallery")
    assert "applyEvalLayers()" in body and _eval_roles()["nameplates"] == "content"


@needs_node
def test_the_animation_sheet_keeps_the_room_too():
    body = function_source("boot.js", "drawAnimationSheet")
    assert "layers.plate.visible = false" not in body
    assert "applyEvalLayers()" in body and _eval_roles()["plate"] == "scenery"


def test_the_page_reports_that_it_has_drawn():
    # tools/shoot.py polls this instead of guessing a duration.
    assert "window.__worldDrawn = true" in _world_source()


@needs_node
def test_void_mode_is_reachable_from_drawgallery_and_drawanimationsheet():
    """A `const VOID_MODE` declared inside boot() parses fine and passes every
    text-substring test above — VOID_MODE still appears, in the source,
    inside drawGallery's own body — but throws ReferenceError the instant
    drawGallery runs: it is boot()'s sibling, not its child, and can't see a
    boot()-local const. boot()'s own `.catch()` turns that into a silent
    reload loop, and shoot.py photographs an empty page with no other signal
    that anything is wrong. That took three rounds of debugging-by-screenshot
    to catch by hand; this pins it at the source level so the next edit that
    moves the declaration "closer to the other query-flag reads" (i.e. into
    boot(), where most of them live) can't reintroduce it silently.
    """
    source = _world_source()
    boot_body = function_source("boot.js", "boot")
    assert "VOID_MODE" not in boot_body, (
        "VOID_MODE must not be declared (or read) inside boot() — "
        "drawGallery and drawAnimationSheet are boot()'s siblings, not its "
        "children, and a boot()-local const is invisible to them"
    )
    assert re.search(r"^    const VOID_MODE = ", source, re.M), (
        "VOID_MODE must be a top-level (4-space-indent) const, a sibling of "
        "drawGallery and drawAnimationSheet, not nested inside another "
        "function"
    )


@needs_node
def test_the_page_only_claims_drawn_after_each_gates_own_draw_call():
    """`window.__worldDrawn` used to be set once, above all four gates, right
    after the heartbeat interval — true before drawGallery, drawAnimationSheet,
    the swell rehearsal, or the live refresh had drawn anything. shoot.py polls
    that flag INSTEAD OF a fixed sleep specifically so a page that has not
    painted can't report ready; setting it early makes the poll decorative and
    turns `--settle` into the only real guard — the exact failure Task 1's CDP
    screenshotter exists to catch.

    Pinned as an ORDERING claim per gate (the same idiom as
    test_the_heartbeat_is_installed_only_after_the_plate_settles above),
    because the flag string appearing anywhere in the page proves nothing
    about when it goes true — this must fail if the assignment moves back
    above the gate branches, which a plain substring test cannot detect.
    """
    boot = function_source("boot.js", "boot")

    gallery_gate = 'get("gallery") === "1") {'
    anims_gate = 'get("anims")) {'
    swell_gate = 'get("swell")) {'
    live_start = "try {\n        await refresh();"

    gallery = boot[boot.index(gallery_gate) : boot.index(anims_gate)]
    assert gallery.index("drawGallery();") < gallery.index(
        "window.__worldDrawn = true;"
    ), "drawGallery must run before the gallery gate claims it has drawn"

    anims = boot[boot.index(anims_gate) : boot.index(swell_gate)]
    assert anims.index("drawAnimationSheet();") < anims.index(
        "window.__worldDrawn = true;"
    ), "drawAnimationSheet must run before the anims gate claims it has drawn"

    swell = boot[boot.index(swell_gate) : boot.index(live_start)]
    # The FIRST rehearse() call — the synchronous invocation, not the
    # `const rehearse = () => {...}` definition or the later recurring
    # setInterval(rehearse, ...) re-invocation.
    first_call = swell.index("rehearse();", swell.index("const rehearse ="))
    assert first_call < swell.index("window.__worldDrawn = true;"), (
        "the first rehearse() must run before the swell gate claims it has drawn"
    )

    live = boot[boot.index(live_start) :]
    assert live.index("await refresh();") < live.index(
        "window.__worldDrawn = true;"
    ), "the live path must await refresh() before claiming it has drawn"


@needs_node
def test_worlddrawn_is_still_set_when_refresh_throws():
    """A failed `/world/state` fetch is a data problem, not a failure to draw
    the room — the cast is already positioned before this fragment runs — so
    the flag must go true even if refresh ever stops swallowing its own
    errors (it currently does, via its own try/catch, but that is refresh's
    contract to keep, not this one's to assume). Runs the real live-path
    fragment — `try { await refresh(); } finally { window.__worldDrawn =
    true; }` — against a `refresh` stub that actually throws, so a future
    edit that swaps the `finally` for a `.then()` (which would silently skip
    the flag on a throw and leave shoot.py spinning its full 30s poll on a
    page that is actually fine) fails here.
    """
    boot = function_source("boot.js", "boot")
    live_start = "try {\n        await refresh();"
    live = boot[boot.index(live_start) : boot.index("subscribe();")]
    driver = (
        "let worldDrawn = false;\n"
        "const window = {\n"
        "  get __worldDrawn() { return worldDrawn; },\n"
        "  set __worldDrawn(v) { worldDrawn = v; },\n"
        "};\n"
        "async function refresh() { throw new Error('network down'); }\n"
        "(async () => {\n"
        "  try {\n"
        + live
        + "\n"
        "  } catch (e) { /* refresh's own throw must not escape uncaught */ }\n"
        "  console.log(JSON.stringify({ worldDrawn }));\n"
        "})();\n"
    )
    emitted = _run_node(driver)
    assert emitted["worldDrawn"] is True, (
        "window.__worldDrawn must be set from a finally (or equivalent), "
        "not skipped when refresh() throws"
    )
