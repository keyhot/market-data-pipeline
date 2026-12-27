"""Sprint 24 T2: the Pixi-free rules a second renderer shares live in rules.js.

Importing most of api/static/world/ boots the Pixi room (main.js calls boot()).
rules.js and hud.js must therefore load in node with no PIXI, no main.js, and
nothing but each other, tiers, shading, palette and config behind them.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from world_node import run_world  # noqa: E402

from api.templating import WORLD_MODULE_DIR  # noqa: E402

NAMES = (
    "REACTIONS FACE faceFor reactionFor historyLine MONITOR_RULES barsThatFit "
    "isDrawable staleAlpha glowShapes rng32 EASE ANIM_DURATION SWELL_TIER "
    "SWELL_PUSH SWELL_PUSH_S SWELL_HOLD_S SWELL_DECAY_S SWELL_FLOOR_S "
    "CALLOUT_LEAD_S swellEase swellHeadline"
).split()
HUD = "renderNowBand speak bandCell formatPrice".split()
IMPORT = re.compile(r'^import\s+(?:[^"]*?from\s+)?"\./([\w-]+\.js)";', re.M | re.S)


def _closure(name: str, seen=None) -> set[str]:
    seen = set() if seen is None else seen
    if name not in seen:
        seen.add(name)
        text = (WORLD_MODULE_DIR / name).read_text()
        for dep in IMPORT.findall(text):
            _closure(dep, seen)
    return seen


def _without_comments(js: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", js, flags=re.S)


def test_the_shared_modules_reach_no_pixi_module_and_never_name_pixi():
    shared = _closure("rules.js") | _closure("hud.js")
    assert shared == {
        "rules.js", "hud.js", "tiers.js", "shading.js", "palette.js", "config.js",
    }
    # palette.js and shading.js keep Pixi drawing helpers (modelBadge, paint)
    # inside function bodies that a 3D room never calls; importing them is
    # proven side-effect free by the node test below, which has no PIXI.
    for name in shared - {"palette.js", "shading.js"}:
        code = _without_comments((WORLD_MODULE_DIR / name).read_text())
        assert "PIXI" not in code, name


def test_the_shared_modules_import_with_no_pixi_and_do_not_boot_the_room():
    out = run_world(
        f"""
        delete globalThis.PIXI;
        globalThis.window = {{}};
        const rules = await import(SANDBOX + "rules.js");
        const hud = await import(SANDBOX + "hud.js");
        const missing = {NAMES!r}.filter((n) => !(n in rules))
          .concat({HUD!r}.filter((n) => !(n in hud)));
        const before = {{
          pixi: typeof globalThis.PIXI, booted: window.__worldModules === true,
        }};
        // behaviour, not just presence
        const drawn = [
          rules.barsThatFit(400), rules.isDrawable({{ x: 0, y: 0, w: 5, h: 5 }}),
          rules.staleAlpha(1e9), rules.swellEase(0.5), rules.swellHeadline(
            {{ event_type: "big_move" }}),
          rules.rng32(7)() === rules.rng32(7)(),
          rules.reactionFor({{ event_type: "no_such_event" }})
            === rules.REACTIONS.fallback,
          rules.historyLine({{}}), rules.faceFor("calm") === rules.FACE.calm,
        ];
        // the Pixi room's old modules still hand out the very same bindings
        const scene = await W("scene.js"), cast = await W("cast.js");
        const mon = await W("monitors.js"), amb = await W("ambient.js");
        const anim = await W("animation.js"), sw = await W("swell.js");
        const same = [
          scene.reactionFor === rules.reactionFor,
          scene.historyLine === rules.historyLine,
          cast.REACTIONS === rules.REACTIONS, cast.faceFor === rules.faceFor,
          mon.barsThatFit === rules.barsThatFit, mon.isDrawable === rules.isDrawable,
          mon.staleAlpha === rules.staleAlpha, amb.glowShapes === rules.glowShapes,
          anim.rng32 === rules.rng32, anim.ANIM_DURATION === rules.ANIM_DURATION,
          sw.SWELL_TIER === rules.SWELL_TIER,
        ];
        console.log(JSON.stringify({{ missing, before, drawn, same }}));
        """
    )
    assert out["missing"] == []
    assert out["before"] == {"pixi": "undefined", "booted": False}
    assert out["drawn"] == [
        out["drawn"][0], False, out["drawn"][2], 0.5, "big move",
        True, True, "", True,
    ]
    assert all(out["same"]), out["same"]
