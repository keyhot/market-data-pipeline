"""World page checks: Sprint 16 Task 10: the page moves onto the surfaces Task 9
declared.

Split from tests/api/test_world_page.py; the helpers shared between these
files live in `_wp_helpers`.
"""

import json
import re

import pytest
from _wp_helpers import (
    _js_block,
    _run_node,
    _world_source,
)
from world_node import (
    function_source,
    needs_node,
)

from world.plate import load_manifest

# --- Sprint 16 Task 10: the page moves onto the surfaces Task 9 declared ---
#
# Task 9 made text placement DATA and proved the data is internally
# consistent (`tests/unit/test_text_layout.py`): every placement lands
# inside the surface it names. It could not prove two things only the PAGE
# can answer, which is what this section is for:
#
#   1. That the page actually READS that data instead of a redefinition
#      that happens to mention `TEXT_PLACEMENTS` somewhere nearby. "Reading
#      a placement does not prove landing inside a surface" - the
#      dispatcher's own ruling against this ticket's brief.
#   2. That the GLYPHS the page draws into a placement's box actually fit
#      it. A placement can be a perfectly valid rectangle, fully inside a
#      perfectly real surface, and still have no room for its own text -
#      Task 9's first-pass `tube-plinth-*` sizing (9-10px surfaces for an
#      8px line) is the shipped example of exactly that failure.
#
# Scope, stated plainly: `banner`/`prices`/`record` are DOM (`#banner`,
# `#nowband`), not single-line canvas text - `banner`'s position is checked
# below (bound via inline style), but none of the three get the glyph-fit
# check, because CSS wraps them and the single-line glyph estimate does not
# apply to wrapped text. `history` is the room's only canvas-drawn label
# left (the `name-*` nameplates came off on 2026-09-24), and gets both
# checks in full.


def _text_placements():
    """The resolved `__TEXT_JSON__` this page was actually served - read
    from the same function `api/routers/world.py` calls, not re-parsed out of the
    HTML, matching `_manifest()`'s own convention above."""
    from world.plate import load_manifest
    from world.text_layout import as_json

    return json.loads(as_json(load_manifest()))


def _text_driver() -> str:
    """`label`/`placedLabel`, run for real against a stub `PIXI.Text` that
    records what it was given rather than rendering anything - the same
    "real arithmetic, stubbed renderer" shape `_layout_driver` already uses
    for `anchorFor`/`pillarGeometry` above."""
    return (
        "class FakeText {\n"
        "  constructor(opts) {\n"
        "    this.text = opts.text; this._size = opts.style.fontSize;\n"
        "  }\n"
        "}\n"
        "const PIXI = { Text: FakeText };\n"
        + function_source("boot.js", "label")
        + "\n"
        + function_source("boot.js", "placedLabel")
        + "\n"
    )


def test_the_room_no_longer_floats_a_symbol_or_mood_label_at_a_fixed_offset():
    """The room's own floating labels, observed 2026-09-01, by call site:
    two per painted tube (symbol, mood) and three writes into the cast's
    `moodTag` (the model's live mood, the trader's live mood, a reaction's
    live mood). `moodTag` itself is NOT deleted - ruling: it is shared with
    the gallery and animation-sheet eval surfaces (`?gallery=1`/`?anims=1`),
    where labelling a specimen by mood is legitimate diagnostic use and
    never goes on air - only the ROOM's own writes into it are gone."""
    body = _world_source()
    assert "label(data.mood" not in body
    assert "label(symbol," not in body
    assert "model.moodTag.text =" not in body
    assert "trader.moodTag.text =" not in body
    assert "target.moodTag.text =" not in body
    # Still shared machinery for the gallery/sheet - not deleted wholesale.
    assert "sample.moodTag.text = mood;" in body
    assert "sample.moodTag.text = anim;" in body
    assert "TEXT_PLACEMENTS" in body


@needs_node
def test_the_history_line_sits_on_the_bottom_band():
    draw_fn = function_source("scene.js", "draw")
    assert "TEXT_PLACEMENTS.history" in draw_fn
    # Was `app.screen.height - 86`, which is why it ran across the tubes.
    # A page-wide ban on `app.screen.height` would be over-broad - other
    # functions legitimately use it for non-text layout - so this is scoped
    # to `draw()` itself, which after this change has no remaining reason to
    # read it at all.
    assert "app.screen.height" not in draw_fn


def test_the_banner_is_bound_to_its_placement_not_only_its_bar_height():
    """`bannerMinHeight()` already sized the bar's own background from
    `PLATE.bands.top` (Task 4) - that is not text, so it is untouched. This
    is the new half: the READABLE line inside that bar binds to
    `TEXT_PLACEMENTS.banner` directly, the same rule every canvas label now
    follows."""
    body = _world_source()
    assert "TEXT_PLACEMENTS.banner" in body
    assert "banner.style.paddingLeft" in body
    assert "banner.style.paddingTop" in body


def _nowband_driver(state: str) -> str:
    """`renderNowBand` against a stub DOM - the page's own strip builder, run.

    Only `document`, `SYMBOLS` and `MOOD_COLOR` are stubbed; the cells and
    their text are the page's, character for character."""
    return (
        """
        class El {
          constructor(tag) {
            this.tag = tag; this.className = ""; this.style = {};
            this.children = []; this._text = "";
          }
          set textContent(value) { this._text = value; this.children = []; }
          get textContent() {
            return this.children.length
              ? this.children.map((c) => c.textContent).join("")
              : this._text;
          }
          appendChild(child) { this.children.push(child); return child; }
        }
        const band = new El("div");
        const document = {
          getElementById: () => band,
          createElement: (tag) => new El(tag),
          createTextNode: (text) => {
            const node = new El("#text");
            node.textContent = text;
            return node;
          },
        };
        const SYMBOLS = ["BTCUSDT", "ETHUSDT"];
        const MOOD_COLOR = {};
        """
        + function_source("hud.js", "formatPrice")
        + "\n"
        + function_source("hud.js", "bandCell")
        + "\n"
        + 'const nowband = document.getElementById("nowband");\n'
        + function_source("hud.js", "renderNowBand")
        + f"\nrenderNowBand({state});\n"
        + "console.log(JSON.stringify({ text: band.textContent }));"
    )


@needs_node
@pytest.mark.parametrize(
    ("state", "expected"),
    [
        # KI-065: Task 10 deleted the trader's `open_trades` / `profit_pct`
        # readout - correctly, it floated beside the figure with no surface under
        # it - and nothing else in the room or the overlays carries it. The show's
        # stated premise is that an AI trades crypto live, loses money and
        # publishes every loss forever; this is the loss. It goes on `#nowband`,
        # beside the model's record, which is where a newcomer already looks.
        pytest.param(
            '{ prices: { BTCUSDT: 118432.5 }, symbols: {},'
            ' model: { accuracy: { wins: 3, losses: 5, hit_rate: 0.375,'
            ' window: 8 } },'
            ' trader: { open_trades: 2, profit_pct: -1.3712, mood: "weighing" } }',
            # "3W 5L": the model's record is untouched beside it.
            ["2 open", "-1.37%", "trader", "3W 5L"],
            id="the_now_band_publishes_the_traders_open_trades_and_pnl",
        ),
        # `state.trader` is null until a `trader_*` event arrives, and those come
        # from the freqtrade sidecar - an opt-in compose profile that is not running
        # on this stack. The cell renders anyway, the way the model's record does
        # when its accuracy is unknown: a named slot with an em dash is honest, an
        # absent slot silently un-publishes the premise again.
        pytest.param(
            "{ prices: {}, symbols: {}, model: {}, trader: null }",
            ["trader —"],
            id="the_now_band_says_dash_when_no_sidecar_is_running",
        ),
    ],
)
def test_the_now_band_trader_cell(state, expected):
    emitted = _run_node(_nowband_driver(state))
    for text in expected:
        assert text in emitted["text"], emitted["text"]


def test_every_declared_text_placement_is_read_by_the_page():
    """KI-070: `floating_text` and `glyph_overflow` validate every placement
    in `manifest.text`, so a placement the page never consults is worse than
    no placement at all - CI reports the "no text in the air" rule satisfied
    over data nothing renders, and a repaint that moves it moves nothing.

    `#nowband` is the case that made this real: the manifest declared
    `prices` and `record` on `band-bottom` while the strip has always been
    CSS-positioned, so the rule was enforced everywhere except where the
    text is largest. Either a placement is read, or it is not declared."""
    code = "\n".join(
        re.sub(r"//.*$", "", line) for line in _world_source().splitlines()
    )
    unread = [
        placement["id"]
        for placement in load_manifest().text
        if f"TEXT_PLACEMENTS.{placement['id']}" not in code
        and f'TEXT_PLACEMENTS["{placement["id"]}"]' not in code
    ]
    assert not unread, (
        "declared but never read, so CI validates a layout the page does not "
        f"draw - bind them or delete them: {unread}"
    )


@needs_node
def test_the_banner_is_padded_from_inside_its_surface_not_from_the_canvas():
    """KI-072: `#banner` is pinned `top: 0; left: 0` and positions its line
    with padding, so it needs the offset INSIDE its surface. `as_json` hands
    out absolute canvas coordinates - correctly; that is what every canvas
    label needs - and the two agree today only because `band-top` starts at
    (0, 0). Move the placement to the desk face and the old code pads a
    top-pinned bar by 1133/669px instead of drawing the line there.

    Runs the page's own binding, with `document` and the placement stubbed."""
    body = _world_source()
    block = re.search(
        r'const banner = document\.getElementById\("banner"\);'
        r".*?banner\.style\.fontSize[^\n]*\n\s*\}",
        body,
        re.S,
    )
    assert block, "the page no longer binds #banner in one readable block"

    driver = (
        "const style = {};\n"
        "const document = { getElementById: () => ({ style }) };\n"
        "function bannerMinHeight() { return 60; }\n"
        # banner moved to `desk-face-trader` (1109, 655): absolute 1133/669,
        # 24/14 inside its own surface.
        "const TEXT_PLACEMENTS = { banner: "
        '{ x: 1133, y: 669, dx: 24, dy: 14, w: 100, h: 30, size: 15 } };\n'
        + block.group(0)
        + "\nconsole.log(JSON.stringify(style));"
    )
    style = _run_node(driver)

    assert style["paddingLeft"] == "24px", (
        "the banner is padded by an absolute canvas coordinate"
    )
    assert style["paddingTop"] == "14px"
    assert style["fontSize"] == "15px"
    assert style["minHeight"] == "60px"


@needs_node
def test_placedLabel_positions_and_sizes_a_label_from_its_placement_alone():
    driver = _text_driver() + """
    const drawn = placedLabel({ x: 12, y: 34, size: 16 }, "HELLO", 0);
    const missing = placedLabel(null, "HELLO", 0);
    console.log(JSON.stringify({
      x: drawn.x, y: drawn.y, size: drawn._size, text: drawn.text,
      missingIsNull: missing === null,
    }));
    """
    emitted = _run_node(driver)
    assert emitted == {
        "x": 12, "y": 34, "size": 16, "text": "HELLO", "missingIsNull": True,
    }


@needs_node
def test_placedLabel_trusts_its_placement_so_the_manifest_check_is_the_real_guard():
    """`placedLabel` must not silently clamp a bad position - if it did, a
    regression in `floating_text` (the manifest-level guard) could break
    with nothing on the page able to show it. Corrupts a real placement
    exactly the way `test_a_label_nudged_off_its_surface_is_caught`
    (`tests/unit/test_text_layout.py`) does - a label nudged off its
    surface (here `history`, the room's last canvas label)
    - resolves it exactly as `as_json` would, and
    confirms the page's own function reproduces the escaped position
    verbatim. That is the proof this ticket's brief was missing: not that
    the page mentions `TEXT_PLACEMENTS`, but that a bad value in it reaches
    the screen unmodified, which is what makes the manifest-level check the
    thing actually protecting the room rather than a redundant assertion
    nothing depends on.
    """
    import dataclasses

    from world.plate import load_manifest
    from world.text_layout import as_json, floating_text

    manifest = load_manifest()
    placements = [dict(p) for p in manifest.text]
    idx = next(i for i, p in enumerate(placements) if p["id"] == "history")
    placements[idx] = dict(placements[idx], y=placements[idx]["y"] - 400)
    poisoned = dataclasses.replace(manifest, text=tuple(placements))

    # Sanity: the manifest-level guard does catch it (established already by
    # test_text_layout.py; re-asserted here only to anchor the claim below).
    assert floating_text(poisoned) == ["history"]

    resolved = json.loads(as_json(poisoned))["history"]
    driver = _text_driver() + f"""
    const drawn = placedLabel({json.dumps(resolved)}, "HISTORY", 0);
    console.log(JSON.stringify({{ x: drawn.x, y: drawn.y }}));
    """
    emitted = _run_node(driver)
    assert emitted == {"x": resolved["x"], "y": resolved["y"]}, (
        "placedLabel did not draw exactly where the (deliberately bad) "
        "resolved placement said - if it clamped or ignored the escaped "
        "value, the manifest-level check above would not be load-bearing"
    )


@needs_node
def test_no_room_label_the_page_actually_draws_overflows_its_own_box():
    """The gap Task 9 could not close: a placement can be a valid box,
    fully inside a real surface, and still have no room for the text it is
    asked to hold. Runs the page's own `historyLine` for a busy-but-
    realistic world (not an adversarial string: a 6-digit event count plus
    3-digit outages pushes even this deliberately conservative estimate to
    782 against a 780px box while real rendering there is still 642-709px, so
    an adversarial case would flag a non-issue), and checks every canvas label the
    room still draws against `glyph_overflow`
    (`tests/unit/test_text_layout.py` covers the estimate itself)."""
    from world.text_layout import glyph_overflow

    placements = _text_placements()
    driver = function_source("scene.js", "historyLine") + """
    const h = {
      total_events: 12345,
      longest_streak: { bars: 9999 },
      worst_loss: { realized_return: -0.9999 },
      outages: 99,
    };
    console.log(JSON.stringify({ history: historyLine(h) }));
    """
    emitted = _run_node(driver)

    drawn = {
        "history": emitted["history"],
    }
    for label_id, text in drawn.items():
        p = placements[label_id]
        assert not glyph_overflow(text, p["size"], p), (
            f"{label_id}: {text!r} at size {p['size']} does not fit its own "
            f"{p['w']}x{p['h']} box"
        )


def test_a_label_whose_text_would_overflow_its_box_is_caught():
    # Mutation check for the check above: the same real, shipped box, with
    # text no reasonable margin would ever fit.
    from world.text_layout import glyph_overflow

    placements = _text_placements()
    p = placements["history"]
    assert glyph_overflow("A LINE NO REASONABLE BAND COULD HOLD " * 4, p["size"], p)


@needs_node
def test_a_built_characters_nametag_is_reachable_from_outside_character():
    """Real bug this ticket shipped once, caught only by `scripts/shoot.py`'s
    screenshot, not by any Node-block test above: `character()` builds
    `nameTag` and adds it to the container, but the returned tracking object
    (`const char = {...}`) never listed it - `model.nameTag.text = ""`
    (this ticket's own new code, run right after `character("MODEL")`)
    threw `Cannot set properties of undefined` in a real browser, because
    every other test here reads fields OFF the extracted function's own
    source rather than off a value the function actually returns.

    Runs the real `const char = {...}` object literal with every free
    variable it references pre-stubbed, and asserts the built object
    actually carries `nameTag` - the same field `model.nameTag.text = ""`
    depends on.
    """
    source = _world_source()
    char_literal = _js_block(source, "const char = {")
    driver = f"""
    const container = {{ y: 5 }}, body = {{}}, head = {{}}, skull = {{}},
      eyeL = {{}}, eyeR = {{}}, mouth = {{}}, browL = {{}}, browR = {{}},
      visor = {{}}, accents = [], style = "bars", stat = {{}}, moodTag = {{}},
      nameTag = {{ text: "TRADER" }}, seed = 1, shadow = {{}},
      figureScale = 1, aim = {{}}, profile = null;
    const FACE_KIND = {{ bars: "circle" }};
    const SHADOW_WIDTH = {{ bars: 10 }};
    function rng32() {{ return () => 0; }}
    {char_literal};
    // The exact call site this ticket added, against the RETURNED object -
    // not the free `nameTag` variable, which would trivially succeed either
    // way and prove nothing about what character() actually hands back.
    char.nameTag.text = "";
    console.log(JSON.stringify({{ hasNameTag: "nameTag" in char }}));
    """
    emitted = _run_node(driver)
    assert emitted["hasNameTag"], (
        "character()'s returned object no longer exposes nameTag - "
        "model.nameTag.text = \"\" / trader.nameTag.text = \"\" would throw"
    )
