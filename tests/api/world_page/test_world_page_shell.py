"""World page checks: the served page and its shell: substitution, same-origin
renderer, boot retry, commentary, now-band, ambient, monitors rules, the newcomer
banner.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import re
from pathlib import Path

from _wp_helpers import (
    _served_config,
    _world_source,
    client,
)
from world_node import (
    needs_node,
    run_world,
    served_config,
)

from world.plate import load_manifest


def test_world_page_renders():
    response = client.get("/world?renderer=pixi")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_no_unsubstituted_placeholders_remain():
    body = _world_source()
    assert "__SYMBOLS__" not in body
    assert not re.search(r"__[A-Z_]+__", body)


def test_watchlist_symbols_are_embedded():
    body = _world_source()
    assert "BTCUSDT" in body


def test_renderer_is_served_same_origin_and_still_version_pinned():
    """The renderer must not depend on a third party at page load.

    A transient unpkg response without `Access-Control-Allow-Origin` left
    `PIXI` undefined and put the "renderer unavailable" card on air for two
    hours. The version stays pinned — it moved from a URL into a filename.
    """
    body = _world_source()
    assert "/static/pixi-8.19.0.min.js" in body
    assert "unpkg.com" not in body
    # SRI is for third-party bytes; same-origin it can only white-frame the
    # stream with no CDN to blame.
    assert "integrity=" not in body


def test_the_vendored_renderer_is_actually_served():
    """A rewired tag proves nothing if the file is missing from the image."""
    response = client.get("/static/pixi-8.19.0.min.js")
    assert response.status_code == 200
    assert len(response.content) > 100_000


def test_the_retry_cap_cannot_be_defeated():
    """Two ways the bounded backoff stops being bounded, both real.

    1. Resetting the counter mid-boot: anything throwing *after* the reset but
       before boot() resolves reaches the catch with a fresh budget, so the
       page reload-loops forever. The reset must come after the room is built.
    2. The counter rides in the URL. `Number("abc")` is NaN, NaN fails every
       comparison, so a junk value would slip past the cap and then increment
       to NaN forever.
    """
    body = _world_source()
    # The reset happens once construction is done, not the moment PIXI answers.
    assert body.index("startAmbient();") < body.index("bootSucceeded();")
    assert body.index("bootSucceeded();") < body.index("subscribe()")
    # A non-integer counter counts as exhausted, never as zero.
    assert "Number.isInteger(raw)" in body


def test_a_failed_boot_retries_instead_of_latching():
    """The fallback used to be terminal: painted once, blank until a human
    refreshed the browser source. Unattended surfaces must self-heal."""
    body = _world_source()
    assert "retryBoot" in body
    assert "boot_retry" in body


def test_page_consumes_state_and_sse_endpoints():
    body = _world_source()
    assert "/world/state" in body
    assert "/stream/world/events" in body


def test_shared_theme_vars_are_injected():
    body = _world_source()
    assert "--bg: #131722" in body        # css_variables() reached the page
    assert '"calm": "#4a90d9"' in body     # MOOD_COLORS superset (pressure mood)


def test_newcomer_banner_is_present():
    """KI-053 (#25): the premise names what a stranger can SEE - the robot,
    and that it predicts - in plain words. The old line ("a model trades live,
    and the world remembers when it's wrong") spoke the project's own
    vocabulary and was not understood; it must not come back."""
    body = _world_source()
    assert "the robot is an AI predicting their next move" in " ".join(body.split())
    assert "the world remembers when it's wrong" not in body


def test_live_event_swell_keys_on_tier():
    # The swell must fire on live SSE events, not just the initial paint: react()
    # scales the nudge by the event's tier. Pin the hook so a refactor can't
    # silently flatten the room back to a constant nudge.
    body = _world_source()
    assert "tierOf(event.event_type, event.severity)" in body


# --- B5: on-screen commentary (the stream is silent, so lines must be READ) ---


def test_commentary_renders_as_on_screen_speech():
    """TTS is a deferred ops step, so `commentary_spoken` is currently invisible
    to a viewer — the personalities don't exist on screen at all. The SSE path
    must route those events to a bubble, not just to the room's nudge."""
    body = _world_source()
    assert "commentary_spoken" in body
    assert "speak(" in body or "renderBubble(" in body


def test_speech_bubbles_use_the_shared_character_palette():
    from world.visuals import CHARACTER_COLORS

    body = _world_source()
    assert "__CHARACTER_COLORS_JSON__" not in body     # substituted
    for hex_colour in CHARACTER_COLORS.values():
        assert hex_colour in body


def test_speech_bubble_text_is_set_as_textcontent():
    """Commentary payloads are data and reach the page over SSE; innerHTML
    would make a crafted payload markup on a 24/7 public stream."""
    body = _world_source()
    assert "innerHTML" not in body
    assert "textContent" in body


# --- B9: always-on now-band (read the whole state in ~2s, no event needed) ---


def test_now_band_is_present_and_always_on():
    """A newcomer arriving during a calm stretch sees no events at all. The
    band is the answer: price, the model's record, and a one-word mood, on
    screen permanently rather than only when something fires."""
    body = _world_source()
    assert 'id="nowband"' in body
    assert "renderNowBand(" in body


def test_now_band_reads_prices_and_accuracy_from_state():
    body = _world_source()
    assert "state.prices" in body
    assert "accuracy" in body


# --- B6: continuous ambient (calm must still move) ---


def test_ambient_runs_every_frame_not_only_on_events():
    """A 55-minute calm stretch used to be a near-frozen frame — the room only
    moved when an event fired. The ambient loop rides the PIXI ticker so calm
    reads alive-but-quiet."""
    body = _world_source()
    assert "app.ticker.add(" in body
    assert "startAmbient(" in body


def test_ambient_amplitude_is_driven_by_market_state():
    """Motion has to be *data*, not decoration: pressure sets the colour
    temperature and agitation sets the drift, so what a viewer sees moving is
    the market moving."""
    body = _world_source()
    assert "pressure" in body and "agitation" in body


def test_no_template_loads_a_script_from_another_origin():
    """The rule is "no external origin in a script tag", not "not unpkg".

    KI-045 was unpkg, but cdnjs, jsdelivr or a raw GitHub URL is the identical
    outage with a different domain: a third party in the on-air load path,
    whose failures are undetectable from here and unfixable. Naming two vendors
    in a grep would let the third one through. Scripts specifically — a font or
    an image that fails to load degrades the frame; a script that fails to load
    blanks it.
    """
    templates = Path(__file__).resolve().parents[3] / "api" / "templates"
    external = re.compile(r'<script[^>]+src="https?://', re.IGNORECASE)
    offenders = [
        p.name for p in templates.glob("*.html") if external.search(p.read_text())
    ]
    assert offenders == [], f"templates loading a remote script: {offenders}"


def test_the_page_reports_that_it_is_still_drawing():
    """KI-046. The count must come from the RENDER loop, not from the timer
    that posts it - a page whose timer fires while its renderer is dead is the
    exact failure this detects.

    Two more regressions the assertions above miss on their own: the posted
    body could carry a hardcoded `frames: 1` instead of the counter -
    `framesDrawn++` would still be in the ticker, `/world/heartbeat` would
    still be in the page, and the test above would stay green while shipping
    a beat that has nothing to do with whether the page is drawing - and the
    posting interval could drift off 15s, the same honest counter posted less
    often, which just as quietly breaks STALE_AFTER=45.0's "three missed
    beats" meaning. The isolated heartbeat window below pins both."""
    body = _world_source()
    assert "/world/heartbeat" in body
    assert "framesDrawn++" in body
    ticker = body.split("app.ticker.add(")[1][:800]
    assert "framesDrawn" in ticker

    heartbeat = body.split('"/world/heartbeat"')[1][:300]
    assert re.search(r"frames:\s*framesDrawn\b", heartbeat), (
        "the posted frame count must be the render-loop counter itself - a "
        "hardcoded literal such as `frames: 1` would pass every assertion "
        "above while shipping exactly the bug KI-046 exists to catch"
    )
    assert "15000" in heartbeat, (
        "the posting cadence must be 15s - STALE_AFTER=45.0 only means "
        "'three missed beats' if the page actually posts that often"
    )


def test_the_monitors_rules_are_injected_rather_than_written_into_the_page():
    """M1: the painted monitors decide nothing. The numbers come from the
    server in the config block, and the functions that read them read nothing
    else (#41 made those page code; test_monitors.py runs them against
    world/monitors.py) - because injecting only the numbers was the half-fix
    that let KI-019 happen.
    """
    from world.monitors import monitor_rules

    # #41: the numbers ride in the config block; the three functions that read
    # them are page code, run against world/monitors.py by test_monitors.py.
    body = _world_source()
    assert _served_config(body)["monitor_rules"] == monitor_rules()
    assert "const MONITOR_RULES = WORLD_CONFIG.monitor_rules;" in body

    # Whatever the template does with them, it must not ship them unsubstituted.
    assert "__MONITOR_RULES_JSON__" not in body
    assert "__MONITOR_JS__" not in body


# --- KI-053 (#25): the banner is the one answer to "what am I looking at?" ---
#
# Sprint 15's newcomer could not say what the room is, with a banner already
# on screen whose whole job was to tell her: 15px, neutral grey, insider words.
# The fix promotes that ONE sanctioned line (no new text object in the room):
# plain names for the markets, the visible robot named as the AI, foreground
# colour, a headline size, and never a second line over the monitors.


def test_the_banner_prefix_names_the_markets_in_plain_words():
    from api.routers.world import _banner_prefix

    assert _banner_prefix(["BTCUSDT", "ETHUSDT"]) == "Bitcoin & Ethereum, live"
    # A watchlist symbol with no name still gets named - by its ticker.
    assert _banner_prefix(["SOLUSDT"]) == "SOL, live"
    assert _banner_prefix(["BTCUSDT", "ETHUSDT", "SOLUSDT"]) == (
        "Bitcoin, Ethereum & SOL, live"
    )
    assert _banner_prefix([]) == "Live"


def test_the_served_config_carries_the_banner_prefix():
    from api.routers.world import _banner_prefix

    config = served_config()
    assert config["banner_prefix"] == _banner_prefix(config["symbols"])


@needs_node
def test_the_page_writes_the_servers_banner_prefix_not_its_own():
    """config.js must draw the words the glyph-fit check measured. Mutation:
    restoring the old `SYMBOLS.map(...).join(" · ")` writes "BTC · ETH — "."""
    written = run_world(
        'await W("config.js"); '
        "console.log(JSON.stringify(globalThis.__bannerSyms.textContent));"
    )
    assert written == "Bitcoin & Ethereum, live — "


def test_the_banner_headline_fits_one_line_inside_the_top_band():
    """Readable at stream resolution, on its surface, on one line. At 720p the
    1920 frame is scaled by 2/3, so 24px is the smallest size that still lands
    at 16px on a viewer's screen (the old 15px landed at 10px). The placement
    must stay inside `bands.top` (the monitors start below it), and the full
    served sentence must fit its box (`_plate_warnings` is empty)."""
    from api.routers.world import _plate_warnings

    manifest = load_manifest()
    banner = next(p for p in manifest.text if p["id"] == "banner")
    assert banner["size"] >= 24
    assert banner["y"] + banner["h"] <= manifest.bands["top"]
    assert _plate_warnings(manifest, ["BTCUSDT", "ETHUSDT"]) == []


def test_the_banner_premise_is_foreground_and_never_wraps():
    page = _world_source()
    banner = re.search(r"#banner\s*\{([^}]*)\}", page).group(1)
    tag = re.search(r"#banner \.tag\s*\{([^}]*)\}", page).group(1)
    assert "var(--fg)" in tag and "var(--neutral)" not in tag
    # A wrapped second line would hang over the ETH monitor's top edge.
    assert "white-space: nowrap" in banner
