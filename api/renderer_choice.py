# ruff: noqa: E501  (PIXI_SCRIPTS is page text kept verbatim)
"""Which renderer `/world` serves, and the script tags that go with it (S24 T3).

The 3D room (`three`) is the default: unset or empty means 3D. The painted room
(`pixi`) is the way back, and the page a failing 3D room ends on. An unknown or
mistyped value therefore means Pixi, not the default: nobody has to type
anything to get 3D, so a typo is most likely somebody reaching for the way back.
It is logged and never an error page, because this page is a Browser Source on
air. The choice is made HERE, on the server, from a closed set of names; nothing
the URL says is ever copied into the page, so there is nothing to escape.
"""

import logging
from collections.abc import Mapping
from functools import lru_cache

logger = logging.getLogger("api.renderer_choice")

RENDERERS = ("pixi", "three")
FALLBACK_REASONS = (
    "modules",
    "boot",
    "no-webgl",
    "context-lost",
    "render-error",
    "no-first-frame",
    "stalled",
    "software",
    "slow",
)

DEFAULT_RENDERER = "three"
UNKNOWN_RENDERER = "pixi"
# Views only the painted room has (`api/static/world/boot.js`, `cast.js`): its design
# sheets and test poses. A URL that asks for one and names no renderer means Pixi.
PAINTED_ONLY_PARAMS = ("gallery", "anims", "swell", "style", "void")

ENV_RENDERER = "WORLD_RENDERER"
ENV_CLOSEUPS = "WORLD_CLOSEUPS"

# How `/charts` and `/overlay/events` look: like the 3D room, or as they always did.
# Classic is the default until the owner puts the other one on air.
LOOKS = ("classic", "pixel")
ENV_LOOK = "PAGES_LOOK"
SWITCH = {"on": True, "1": True, "true": True, "yes": True,
          "off": False, "0": False, "false": False, "no": False}


@lru_cache(maxsize=64)
def _say_unknown(name: str, value: str, source: str, used: str) -> None:
    """Once per wrong value, not once per page load; its repr, so a hostile value
    cannot forge a log line."""
    logger.warning("unknown %s %r from the %s; using %s", name, value, source, used)


def _choose(
    name: str,
    allowed: tuple[str, ...],
    default: str,
    query: str | None,
    env_value: str | None,
    unknown: str,
) -> str:
    """Query beats env beats default. An empty value counts as unset; an
    unknown one is logged (once) and answers `unknown`, not the next source down: a typo in
    the URL must not quietly turn into whatever the environment says."""
    for source, raw in (("query", query), ("environment", env_value)):
        if raw is None or not raw.strip():
            continue
        value = raw.strip().lower()
        if value in allowed:
            return value
        _say_unknown(name, raw[:40], source, unknown)
        return unknown
    return default


def choose_renderer(
    query: str | None,
    env: Mapping[str, str],
    params: Mapping[str, str] | None = None,
) -> str:
    """`params`: the page's whole query string, read only for `PAINTED_ONLY_PARAMS`.
    A renderer named in the URL still wins over them."""
    unnamed = query is None or not query.strip()
    if unnamed and params and any(params.get(p) for p in PAINTED_ONLY_PARAMS):
        return "pixi"
    return _choose(
        "renderer", RENDERERS, DEFAULT_RENDERER, query, env.get(ENV_RENDERER),
        unknown=UNKNOWN_RENDERER,
    )


def choose_closeups(query: str | None, env: Mapping[str, str]) -> bool:
    """Whether the 3D room cuts to close-ups (S24 R5). On unless switched off."""
    return SWITCH[_choose("closeups", tuple(SWITCH), "on", query, env.get(ENV_CLOSEUPS),
                          unknown="on")]


def choose_look(query: str | None, env: Mapping[str, str]) -> str:
    """An unknown name means the plain pages, the ones that need nothing."""
    return _choose("look", LOOKS, "classic", query, env.get(ENV_LOOK), unknown="classic")


def log_fallback(reason: str | None) -> None:
    """The Pixi page the three.js room fell back to says why, in the log.
    Only a known reason is logged: the string comes from a URL."""
    if reason in FALLBACK_REASONS:
        logger.warning("three room fell back to pixi: %s", reason)


# What the board above the 3D room's screens says to somebody who has just arrived
# (D227). It has room for one line, so it is shorter than the Pixi page's banner; the
# first half, which names the coins, is the same (`banner_prefix`).
THREE_SIGN = "the robot is an AI predicting their next move"


# Exactly the text `world.html` carried before the switch (byte-identical
# page for Pixi, pinned by a test).
PIXI_SCRIPTS = "\n".join(
    [
        '  <script src="/static/pixi-8.19.0.min.js"></script>',
        '  <script type="module" src="/static/world/main.js"></script>',
        '  <script id="world-boot-fallback">',
        '    // #42: retryBoot lives in the modules, so a module graph that never runs',
        '    // (a module fetch dropped while the API restarts, or a stale module that',
        '    // will not link) would latch "Waking the world…". Retry it from here, on',
        "    // retryBoot's own counter, backoff and cap. main.js sets __worldModules",
        '    // just before boot(), which owns every failure from then on.',
        '    (function () {',
        '      var BACKOFF_MS = [2000, 5000, 15000, 30000, 60000];',
        '      var raw = Number(new URLSearchParams(location.search).get("boot_retry") || 0);',
        '      var attempt = Number.isInteger(raw) && raw >= 0 ? raw : BACKOFF_MS.length;',
        '      setTimeout(function () {',
        '        if (window.__worldModules) return;',
        '        if (attempt >= BACKOFF_MS.length) {',
        '          document.getElementById("fallback").textContent =',
        '            "renderer failed to load — the world is still running";',
        '          return;',
        '        }',
        '        var next = new URL(location.href);',
        '        next.searchParams.set("boot_retry", String(attempt + 1));',
        '        location.replace(next.toString());',
        '      }, 10000 + (BACKOFF_MS[attempt] || 0));',
        '    })();',
        '  </script>',
    ]
)

# The import map is here because the vendored addons import the bare name
# `three`; it must precede every module script. `world3d-fallback` is the ONE
# failure ladder of the 3D page and needs no module to run: one reload of the
# 3D room, then the Pixi page, asked for by name so neither the default nor
# `WORLD_RENDERER=three` can send it back. In 3D all words are inside the room, so
# the Pixi page's text over the picture is off (D227). The retry mark is never taken off the URL: clearing it
# after a good start would let a room that dies later reload forever.
THREE_SCRIPTS = """  <style>#banner, #speech, #nowband, #callout { display: none !important; }</style>
  <script type="importmap">
  {"imports": {
    "three": "/static/three-0.188.0/three.module.js",
    "three/addons/": "/static/three-0.188.0/addons/"
  }}
  </script>
  <script type="module" src="/static/world3d/main.js"></script>
  <script id="world3d-fallback">
    (function () {
      var MODULES_MS = 10000, RETRY_MS = 5000, PROBE_MS = 5000, LIMIT_MS = 10000;
      window.__roomFail = function (reason) {
        if (window.__roomFailed) return;
        window.__roomFailed = reason;
        console.warn("3D room failed: " + reason);
        // Untrusted, like boot_retry: anything but a clean zero is used up.
        var tried = Number(new URLSearchParams(location.search).get("three_retry") || 0);
        // A software renderer, or a slow one, will still be one after a reload.
        var retry = tried === 0 && ["software", "slow"].indexOf(reason) < 0;
        var next = new URL(location.href);
        if (retry) {
          next.searchParams.set("three_retry", "1");
        } else {
          next = new URL("/world?renderer=pixi", location.href);
          next.searchParams.set("renderer_fallback", reason);
        }
        document.getElementById("fallback").textContent = "Waking the world again…";
        // Leave only when the server answers: navigating while the API
        // restarts would put the browser's own error page on air for good.
        // One request at a time, every reply read to the end: an unread one
        // leaks in OBS (KI-118), and this may go on for hours.
        function go() {
          var over = false, limit = new AbortController();
          function done(up) {
            if (over) return;
            over = true;
            clearTimeout(timer);
            if (up) location.replace(next.toString());
            else setTimeout(go, PROBE_MS);
          }
          var timer = setTimeout(function () { limit.abort(); done(false); }, LIMIT_MS);
          fetch("/world?renderer=pixi", { cache: "no-store", signal: limit.signal }).then(function (answer) {
            return answer.text().then(function () { done(answer.ok); });
          }).catch(function () { done(false); });
        }
        setTimeout(go, retry ? RETRY_MS : 0);
      };
      setTimeout(function () {
        if (!window.__world3dModules) window.__roomFail("modules");
      }, MODULES_MS);
    })();
  </script>"""


def scripts_for(renderer: str) -> str:
    return THREE_SCRIPTS if renderer == "three" else PIXI_SCRIPTS
