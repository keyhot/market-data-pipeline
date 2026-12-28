import re
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app
from core.watchlist import TickerJobSpec, Watchlist

client = TestClient(app)


def _watchlist(symbols=("BTCUSDT", "ETHUSDT"), predict=True):
    return Watchlist(
        interval_seconds=300,
        tickers=tuple(
            TickerJobSpec(s, "1d", market="crypto", predict=predict)
            for s in symbols
        ),
        events=(),
    )


def test_overlay_signals_renders_predict_symbols():
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        response = client.get("/overlay/signals")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '[["BTCUSDT", "Bitcoin"], ["ETHUSDT", "Ethereum"]]' in response.text
    assert "__COINS__" not in response.text


def test_overlay_signals_excludes_non_predict_and_invalid_symbols():
    watchlist = Watchlist(
        interval_seconds=300,
        tickers=(
            TickerJobSpec("BTCUSDT", "1d", market="crypto", predict=True),
            TickerJobSpec("AAPL", "1d", predict=False),
            TickerJobSpec("BAD SYMBOL!", "1d", market="crypto", predict=True),
        ),
        events=(),
    )
    with patch("api.routers.world.load_watchlist", return_value=watchlist):
        response = client.get("/overlay/signals")

    assert '[["BTCUSDT", "Bitcoin"]]' in response.text


def test_overlay_events_renders():
    response = client.get("/overlay/events")

    assert response.status_code == 200
    assert "/stream/world/events" in response.text
    assert "textContent" in response.text  # XSS-safe rendering marker


def test_overlay_events_carries_shared_theme_and_tier_swell():
    body = client.get("/overlay/events").text
    assert "--bg: #131722" in body       # shared palette reached the overlay
    assert ".tier-3" in body             # the shared swell ramp is injected
    # The swell fires on the live SSE path, not just initial paint.
    assert "tier-${tierOf(e.event_type, e.severity)}" in body
    assert not re.search(r"__[A-Z_]+__", body)  # every placeholder substituted


def test_every_known_event_type_has_an_overlay_headline():
    """The JS HEADLINES map has a silent fallback, so a new salience rule
    renders as raw `market broadcast_live` on a live 24/7 stream and no test
    notices. Same registry invariant world/reactions.py is held to, on the
    other side of the SSE boundary."""
    from world.salience import KNOWN_EVENT_TYPES

    body = client.get("/overlay/events").text
    missing = sorted(
        etype
        for etype in KNOWN_EVENT_TYPES
        if not re.search(rf"\b{etype}:\s*\(e\)", body)
    )
    assert missing == [], f"event types with no overlay headline: {missing}"


def test_overlay_signals_uses_shared_palette_vars():
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        body = client.get("/overlay/signals").text
    assert "--bg: #131722" in body
    assert "var(--up)" in body and "var(--down)" in body


# --- B3: overlay & typography polish -------------------------------------
#
# Both overlays are mounted at more than one size by `stream/obs/scene.py`
# (`/overlay/events` at 480x840 and 960x1080; `/overlay/signals` at 1920x120
# and 960x120), and they are read by a newcomer who has never seen the project.
# These pin the parts of "polish" that a screenshot can't grade.


def _css_rules(body: str) -> dict[str, str]:
    """Crude `selector -> declarations` split of a page's <style> block. Enough
    to assert *which* rule owns a property, which is the thing that goes wrong
    here (see KI-019: two surfaces inventing their own copy of a server rule)."""
    style = re.search(r"<style>(.*?)</style>", body, re.S).group(1)
    style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)   # comments aren't selectors
    # Drop at-rule blocks whole: their nested rules share selectors with the
    # base rules, and a flat scan would hand back the override instead.
    style = re.sub(r"@[\w-]+[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", style)
    return {
        selector.strip(): declarations
        for selector, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", style)
    }


def test_event_rows_refresh_their_age_from_one_shared_timer():
    """KI-022. A row's `… ago` was written once and never rewritten, and OBS
    keeps a browser source's page loaded for the life of the process — so the
    rail has been telling viewers on a 24/7 stream that a six-hour-old event
    happened `0s ago`. The timestamp must be kept on the row and re-rendered
    on ONE interval for all rows (one timer, not one per row)."""
    body = client.get("/overlay/events").text
    assert "dataset.occurredAt" in body       # the truth stays on the row
    assert body.count("setInterval(") == 1    # one shared tick, not per row
    assert re.search(r"setInterval\(\s*refreshAges", body)


def test_age_styling_never_touches_the_tier_ramp_properties():
    """`visuals.tier_styles_css` owns transform / opacity / box-shadow /
    font-weight — that ramp IS the swell. A second rule setting any of them
    silently fights the server's severity signal, which is KI-019 one surface
    over, so age must fade on a disjoint property (colour)."""
    tier_owned = ("transform", "opacity", "box-shadow", "font-weight")
    rules = _css_rules(client.get("/overlay/events").text)
    aging = {sel: decl for sel, decl in rules.items() if "stale" in sel}
    assert aging, "no age-fade rule found"
    for selector, declarations in aging.items():
        for prop in tier_owned:
            assert prop not in declarations, f"{selector} fights the tier ramp"


def test_the_entry_animation_does_not_fight_the_tier_scale():
    """A keyframe on the row itself overrides the tier `transform: scale()`
    for its whole duration (animation beats transition), so the newest and
    most dramatic row is the one rendered at the wrong size. The motion goes
    on an inner element instead, where it composes."""
    rules = _css_rules(client.get("/overlay/events").text)
    fresh = {sel: decl for sel, decl in rules.items() if ".fresh" in sel}
    assert fresh, "no entry animation found"
    for selector, declarations in fresh.items():
        if "animation" in declarations:
            assert selector.strip() != ".event.fresh", (
                "the entry animation is on the row that carries the tier scale"
            )


def test_the_feed_fills_whatever_source_it_is_mounted_in():
    """Mounted at 480 wide on chart-focus and 960 wide on event-focus. A fixed
    `max-width: 480px` throws away half of the event-focus source."""
    rules = _css_rules(client.get("/overlay/events").text)
    feed = rules["#feed"]
    assert "max-width: 480px" not in feed
    assert "width: 100%" in feed


def test_the_rail_trims_rows_it_cannot_show_rather_than_clipping_them():
    """Mounted 480x840 and 960x1080: headlines wrap at the narrow one and don't
    at the wide one, so a fixed row count is wrong at one of them — and wrong
    here means `overflow: hidden` slicing a row through the middle of its text
    with nothing saying it did. The count is measured against the source."""
    body = client.get("/overlay/events").text
    # Bounding rects, not scrollHeight: the tier ramp scales the row past its
    # layout box, and a swelling bottom row is exactly the one worth measuring.
    assert "getBoundingClientRect().bottom > feed.getBoundingClientRect()" in body
    assert "feed.children.length > 1" in body     # never empties the rail


def test_overlay_events_uses_the_shared_surface_var():
    """The row background was a literal sitting beside vars for every other
    colour — the palette is only one source of truth if the page uses it."""
    body = client.get("/overlay/events").text
    assert "var(--surface)" in body
    page = re.sub(r":root\s*\{[^}]*\}", "", body, count=2)   # minus the palette
    assert "#1e222d" not in page   # the literal the var replaced


def test_both_overlays_say_what_they_are_showing():
    """Newcomer legibility beyond the /world banner: a viewer arriving mid-
    stream sees a rail of rows and a strip of dots with nothing naming either."""
    events = client.get("/overlay/events").text
    assert "Live events" in events
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        signals = client.get("/overlay/signals").text
    assert "Robot's guesses" in signals
    assert "newest on the right" in signals   # the dots, named


def test_signal_cells_share_the_strip_width():
    """1920 wide on two scenes, 960 on a third, and a third predict symbol
    would silently overflow the fixed 260px cells."""
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        rules = _css_rules(client.get("/overlay/signals").text)
    assert "flex: 1" in rules[".cell"]
    assert "min-width: 260px" not in rules[".cell"]


def test_neither_overlay_nests_the_theme_block_in_another_rule():
    """`visuals.css_variables()` already emits a complete `:root { … }`. B10
    wrapped it in a second one and the standby card rendered white-on-white
    with a green suite. Same pin, both stream surfaces."""
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        pages = [client.get("/overlay/events").text,
                 client.get("/overlay/signals").text]
    for body in pages:
        assert "{:root{" not in re.sub(r"\s+", "", body)


def test_the_strip_drops_the_caption_before_the_number():
    """At the 960-wide mount the row ran out of room and ellipsised its END —
    losing the count, the honest record this strip exists to show, while
    keeping the caption that explains the dots. Priority is explicit now."""
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        body = client.get("/overlay/signals").text
    narrow = re.findall(r"@container[^{]*\{(.*?)\n    \}", body, re.S)
    assert ".dotlabel { display: none; }" in narrow[0]     # the widest step first
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", "".join(narrow))
    assert not any(".count" in name and "display: none" in rule for name, rule in rules)


def test_the_rail_says_when_it_cannot_reach_the_world():
    """An empty rail reads the same whether the market is quiet or the feed is
    broken — and it is the surface a viewer uses to decide the stream is alive.
    Found live: the rail rendered its header and nothing else, for hours,
    saying nothing. Same rule as KI-020: the failure names itself."""
    body = client.get("/overlay/events").text
    assert "can't reach the world" in body
    assert "nothing has happened yet" in body


def test_the_live_feed_is_not_chained_to_the_first_fetch():
    """`initial().then(open the EventSource)` means one bad response leaves the
    rail permanently dead, and nobody refreshes a source that looks quiet."""
    body = client.get("/overlay/events").text
    assert "initial().then(" not in body
    assert re.search(r'const source = new EventSource\("/stream/world/events"\)', body)


def test_each_overlay_paints_its_own_surface():
    """OBS injects `body { background-color: rgba(0, 0, 0, 0); }` into every
    browser source, so a page whose only background is on `body` reaches the
    stream transparent. Found by looking at the program output: the rail's
    rows had live candles running through them."""
    rules = _css_rules(client.get("/overlay/events").text)
    assert "background" in rules["#rail"]
    with patch("api.routers.world.load_watchlist", return_value=_watchlist()):
        strip = _css_rules(client.get("/overlay/signals").text)
    assert "background" in strip["#strip"]


def test_the_age_timer_survives_the_row_that_has_no_age():
    """The note row carries no timestamp and no `.age` span, so an unguarded
    `querySelector(".age").textContent` throws every tick — an error loop in
    the exact state the note exists for."""
    body = client.get("/overlay/events").text
    assert 'const age = row.querySelector(".age");' in body
    assert "if (!age || !row.dataset.occurredAt) continue;" in body


# --- OBS throws the body background away (KI-029) ----------------------------

_OBS_MOUNTED_TEMPLATES = (
    "charts.html",
    "overlay_events.html",
    "overlay_signals.html",
    "world.html",
    "standby.html",
)


def _style_rules(template: str):
    """(selector, declarations) for each rule in the template's <style> block."""
    import re
    from pathlib import Path

    css = re.search(
        r"<style>(.*?)</style>",
        Path("api/templates", template).read_text(),
        re.S,
    ).group(1)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


def test_no_broadcast_page_relies_on_the_body_background():
    """OBS injects `body { background-color: rgba(0,0,0,0) }` into every browser
    source, so a page that paints its background on `body` paints nothing and
    the black OBS canvas shows through wherever no element covers it.

    Both overlays learned this and carry a wrapper that paints itself.
    `/charts` never did: on air, its 6px grid padding and its ~28px symbol
    title row were pure `(0,0,0)` — a 34px black bar across the top of the home
    frame, measured in the live program output on 2026-08-20 (KI-029)."""
    for template in _OBS_MOUNTED_TEMPLATES:
        painters = [
            selector.strip()
            for selector, body in _style_rules(template)
            if "background" in body and selector.strip() != "body"
        ]
        assert painters, (
            f"{template} paints its background only on body, which OBS drops"
        )


def test_the_rail_reserves_room_for_the_biggest_swell():
    """KI-031: `.tier` scales a row from `left center`, and `transform` does not
    reflow — so a full-width card at tier 3 renders 22% wider than the rail and
    the overflow is simply clipped. Measured on the live program frame on
    2026-08-20: `model lost on BTCUSDT (called up` cut mid-word, on the home
    scene. The swell made the highest-severity headlines the only unreadable
    ones — the exact inverse of KI-019, which had made them the only ones that
    never swelled at all.

    So a row at rest is sized to `100% / max-scale`: the biggest swell lands
    exactly on the rail's right edge instead of past it."""
    import re
    from pathlib import Path

    css = Path("api/templates/overlay_events.html").read_text()
    event_rule = re.search(r"\.event \{[^}]*\}", css).group(0)
    assert "var(--tier-max-scale)" in event_rule, (
        "the rail sizes its rows against a hard-coded number, or not at all"
    )


def test_the_log_of_the_pixel_column_is_worded_by_python():
    event = {"id": 7, "event_type": "signal_resolved", "symbol": "ETHUSDT",
             "severity": 2.0, "occurred_at": "2026-12-28T12:00:00+00:00",
             "payload": {"direction": "up", "outcome": "win", "probability": 0.6}}
    with patch("api.routers.world.get_world_events", return_value=[event]):
        data = client.get("/world/log").json()["data"]
    assert data["lines"][0]["text"] == "Robot's Ethereum up guess was right"
    with patch("api.routers.world.get_world_events", side_effect=RuntimeError("down")):
        assert client.get("/world/log").status_code == 503
