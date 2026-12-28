#!/usr/bin/env python3
# ruff: noqa: E501  (the page shim is JavaScript kept on long lines)
"""The room lab: the Pixi room and the three.js room, side by side (S24 T5).

    poetry run python tools/room_lab.py compare [--scene calm|all] [--out DIR]
    poetry run python tools/room_lab.py still [--against PNG]
        the 3D room with the words of its approved picture (room_still.json) and
        nothing moving; with a PNG also what differs from it
    poetry run python tools/room_lab.py motion --scene S [--renderers pixi,three]
        [--frames 8 --step 6] [--actor robot|trader --anim NAME]   (virtual clock)
    poetry run python tools/room_lab.py perf [--configs pixi,three] [--fps-cap 30]
        [--mode gpu|mix] [--duration 62 --warmup 12 --runs 3]      (real clock)
    poetry run python tools/room_lab.py soak [--renderer three] [--stories]
        [--duration 3600 --interval 60]                            (real clock)
    poetry run python tools/room_lab.py check modblock|bootthrow|contextloss|frame
        |software|slow|restoredsoft|badshader|outage
    poetry run python tools/room_lab.py diff DIR_A DIR_B

What it guarantees, because a picture that can lie is worse than none:

* **It serves this worktree**, from an in-process HTTP server that answers
  `/world` and `/static/*` through `TestClient(api.main.app)` (no lifespan, so
  no scheduler, no websocket ingester, no database). It never talks to the
  container on port 8000.
* **Nothing is written anywhere.** `POST /world/heartbeat` is recorded and
  answered 200, never forwarded. Any path the lab does not know is a 404 and
  is listed as unexpected.
* **The world is fixed.** Every scene is a list of world events folded by the
  real `project_state` + `attach_reactions`, with timestamps relative to one
  fixed instant. In the page, `Date`, `performance.now`, `Math.random` and
  `requestAnimationFrame` run on a virtual clock (30 fps, 1:1 with real time),
  and the loop is frozen at a fixed frame once the first state has landed.
* **It refuses software GL.** The unmasked WebGL renderer is read on every run;
  SwiftShader / llvmpipe stops the run (the numbers and pictures would be a
  different machine's).

`--root DIR` serves another checkout's code (e.g. a `git archive` of an older
commit) with the same scenes and the same browser, which is how "is the Pixi
room still pixel-identical" is asked.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.shoot import VIEWPORT, _Session, frame_is_blank  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "data" / "visual-qa" / "s24" / "T5"

# The one instant every scene is relative to, and the page's `Date.now()`.
FIXED_NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)
EMIT_FRAME = 60           # a live event arrives 2 s in (virtual)
FREEZE_FRAME = 150        # 5 s of virtual time at 30 fps
CDP_PORT = 9341

GPU_FLAGS = {
    "gpu": ("--use-gl=angle", "--use-angle=gl-egl", "--ignore-gpu-blocklist"),
    "mix": (
        "--use-gl=angle", "--use-angle=gl-egl", "--ignore-gpu-blocklist",
        "--disable-gpu-compositing",
    ),
    # No GPU at all: SwiftShader draws the WebGL and the compositor runs on the CPU.
    # What an OBS with `BrowserHWAccel=false` gives the page.
    "soft": (
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
        "--disable-gpu",
    ),
}
# In `soft` mode the three.js page refuses the software rasteriser by itself and
# falls back to Pixi (stage.js SOFTWARE). To measure the room's own cost there,
# the lab hides the debug renderer name from it; `check software` shows the
# page's own, unforced behaviour.
HIDE_RENDERER_JS = (
    "(() => { const o = WebGL2RenderingContext.prototype.getExtension;"
    " WebGL2RenderingContext.prototype.getExtension = function (n) {"
    " return n === 'WEBGL_debug_renderer_info' ? null : o.call(this, n); }; })();\n")
def fps_cap_js(fps: float) -> str:
    """Holds requestAnimationFrame callbacks to FPS a second. Headless Chrome
    gives a page 60; an OBS browser source gives it its scene's 30.
    What one animation frame runs is let through or held as a whole: Pixi asks for two
    callbacks a frame, and one of them must not cost the other its turn."""
    gap = 1000 / fps - 4
    return ("(() => { let last = -1e9; const r0 = window.requestAnimationFrame.bind(window);"
            " window.requestAnimationFrame = (f) => r0(function g(t) {"
            " if (t !== last && t - last < %g) { r0(g); return; } last = t; f(t); }); })();\n" % gap)


# Live GL objects by kind, and the page's own `refresh` (a module-local function
# in both renderers, reached through the setInterval that polls it).
GL_COUNT_JS = (
    "(() => { const P = WebGL2RenderingContext.prototype;"
    " const live = window.__glLive = {program: 0, texture: 0, buffer: 0, shader: 0, framebuffer: 0};"
    " for (const k of Object.keys(live)) { const K = k[0].toUpperCase() + k.slice(1);"
    " const c = P['create' + K], d = P['delete' + K];"
    " P['create' + K] = function (...a) { const r = c.apply(this, a); if (r) live[k]++; return r; };"
    " P['delete' + K] = function (o) { if (o) live[k]--; return d.call(this, o); }; }"
    " const si = window.setInterval; window.setInterval = function (f, ms, ...r) {"
    " if (typeof f === 'function' && f.name === 'refresh') window.__refresh = f;"
    " return si.call(this, f, ms, ...r); }; })();\n")
SOFTWARE_GL = re.compile(r"swiftshader|llvmpipe|softpipe|software|basic render", re.I)
# Paths a scene may legitimately ask for. Everything else is "unexpected".
SYMBOLS = ("BTCUSDT", "ETHUSDT")
PRICES = {"BTCUSDT": 97412.0, "ETHUSDT": 3421.5}


def free_port() -> int:
    """A debugging port nobody holds. A fixed one let a second lab (another
    worker's) talk to the first lab's Chrome and navigate its page."""
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def require_hardware_gl(renderer: str | None) -> str:
    """The lab's own refusal: pictures from a CPU rasteriser are not evidence."""
    if not renderer:
        raise SystemExit("REFUSED: the browser has no WebGL2 at all.")
    if SOFTWARE_GL.search(renderer):
        raise SystemExit(
            f"REFUSED: WebGL is software ({renderer!r}). Nothing was measured; "
            "check the GPU flags and that no other Chrome owns the GPU."
        )
    return renderer


# --- the fixed world ---------------------------------------------------------


def _iso(minutes_ago: float) -> str:
    return (FIXED_NOW - timedelta(minutes=minutes_ago)).isoformat()


def _ev(i, minutes_ago, etype, severity, payload=None, symbol="BTCUSDT"):
    return {
        "id": i, "occurred_at": _iso(minutes_ago), "event_type": etype,
        "symbol": symbol, "severity": severity, "payload": payload or {},
    }


def _accuracy(wins: int, resolved: int = 50) -> dict:
    half = {"resolved": resolved // 2, "wins": wins // 2,
            "hit_rate": (wins // 2) / (resolved // 2)}
    return {"window": resolved, "resolved": resolved, "wins": wins,
            "losses": resolved - wins, "hit_rate": wins / resolved,
            "per_symbol": {s: dict(half) for s in SYMBOLS}}


_STREAM = _ev(1, 600, "stream_started", 1.0, symbol=None)
_QUIET = [
    _ev(2, 90, "streak", 7.0, {"direction": "up"}),
    _ev(3, 60, "signal_resolved", 5.0, {"direction": "up", "outcome": "win", "realized_return": 0.0004}),
]
_TRADER_CLOSED = [
    _ev(4, 120, "trader_opened", 1.0,
        {"trade_id": 1, "pair": "BTC/USDT"}, symbol=None),
    _ev(5, 100, "trader_closed", 1.2,
        {"trade_id": 1, "pair": "BTC/USDT", "profit_pct": 0.8}, symbol=None),
]
_TRADER_OPEN = [
    _ev(4, 30, "trader_opened", 1.0,
        {"trade_id": 2, "pair": "BTC/USDT"}, symbol=None),
]
_LOSSES = [
    _ev(10 + n, 50 - 10 * n, "signal_resolved", 40.0,
        {"direction": "up", "outcome": "loss", "realized_return": -0.004}) for n in range(4)
]

_BUSY = [
    _ev(80, 340, "trader_opened", 1.0,
        {"trade_id": 7, "pair": "BTC/USDT", "open_rate": 96850.0}, symbol=None),
    _ev(81, 290, "trader_closed", 1.2,
        {"trade_id": 6, "pair": "ETH/USDT", "profit_pct": 1.84}, symbol=None),
    _ev(82, 130, "volume_anomaly", 4.0, {"volume_zscore": 4.8}, symbol="ETHUSDT"),
    _ev(83, 95, "signal_resolved", 9.0,
        {"direction": "down", "outcome": "loss", "realized_return": 0.0009},
        symbol="ETHUSDT"),
    _ev(84, 71, "trader_opened", 1.0,
        {"trade_id": 8, "pair": "ETH/USDT", "open_rate": 3440.0}, symbol=None),
    _ev(85, 44, "signal_resolved", 9.0,
        {"direction": "up", "outcome": "win", "realized_return": 0.0012}),
    _ev(86, 21, "big_move", 5.0, {"return": 0.0021, "sigmas": 5.4}),
    _ev(87, 13, "streak", 7.0, {"direction": "down", "bars": 9}, symbol="ETHUSDT"),
]


def _verdict(outcome: str, move: float) -> dict:
    return _ev(90, 1, "signal_resolved", 28.0,
               {"direction": "up", "outcome": outcome, "realized_return": move})


# name -> events, model accuracy, bar age in minutes (None: no bars), state_404.
SCENES: dict[str, dict] = {
    "calm": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED], wins=26,
                 at="2026-12-24T01:00", sky_h=0, calls=()),
    "bull": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED,
                         _ev(20, 5, "big_move", 5.0, {"return": 0.01, "sigmas": 5.0})],
                 wins=27, at="2026-12-24T19:30", sky_h=0,
                 calls=(("BTCUSDT", "up", 0.55, 5),)),
    "tier3": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED,
                          _ev(21, 2, "big_move", 13.92,
                              {"return": -0.05, "sigmas": 13.92})],
                  wins=26, at="2026-12-24T07:00", sky_h=0,
                  calls=(("BTCUSDT", "down", 0.58, 3),),
                  emit=[{"id": 21, "occurred_at": _iso(0), "event_type": "big_move",
                         "symbol": "BTCUSDT", "severity": 13.92,
                         "payload": {"return": -0.05, "sigmas": 13.92}}]),
    "losing": dict(events=[_STREAM, *_TRADER_CLOSED, *_LOSSES,
                           _ev(30, 1, "model_losing_streak", 1.33,
                               {"streak": 4, "hit_rate": 0.36, "window": 50})],
                   wins=18, at="2026-12-24T13:00", sky_h=28,
                   calls=(("BTCUSDT", "up", 0.52, 4),)),
    "dormant": dict(events=[_STREAM, *_QUIET], wins=26,      # trader never spoke
                    at="2026-12-24T13:00", sky_h=8, calls=()),
    "trader": dict(events=[_STREAM, *_QUIET, *_TRADER_OPEN], wins=26,
                   at="2026-12-24T22:00", sky_h=0,
                   calls=(("BTCUSDT", "up", 0.53, 20),)),    # past its horizon: due
    "stale": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED], wins=26,
                  bar_age=10, at="2026-12-24T07:00", sky_h=8, calls=()),
    # The longest words and numbers a screen can get, on every screen at once.
    "packed": dict(
        events=[_STREAM,
                *[_ev(40 + n, 90 - n, "trader_opened", 1.0,
                      {"trade_id": 40 + n, "pair": "BTC/USDT"}, symbol=None)
                  for n in range(13)],
                _ev(60, 61, "trader_closed", 12.0,
                    {"trade_id": 40, "pair": "BTC/USDT", "profit_pct": -12.35},
                    symbol=None),
                _ev(61, 59, "signal_resolved", 5.0,
                    {"direction": "down", "outcome": "loss",
                     "realized_return": 0.004}, symbol="ETHUSDT"),
                _ev(62, 4, "big_move", 9.0, {"return": -0.03, "sigmas": 9.0},
                    symbol="ETHUSDT"),
                _ev(63, 3, "volatility_spike", 4.0, {"ratio": 4.0})],
        wins=48, resolved=100, at="2026-12-24T13:00", sky_h=8,
        prices={"BTCUSDT": 1234567.0, "ETHUSDT": 104412.0},
        calls=(("BTCUSDT", "down", 0.55, 0), ("ETHUSDT", "down", 0.55, 0))),
    "empty": dict(events=[], wins=0, state_404=True, no_bars=True),
    # A usual evening with something on every screen (R2), and the same with a guess that
    # is judged while we watch: `right` and `wrong`.
    "normal": dict(events=[_STREAM, *_BUSY], wins=27, at="2026-12-24T22:00", sky_h=0,
                   calls=()),
    "guess": dict(events=[_STREAM, *_BUSY], wins=27, at="2026-12-24T22:00", sky_h=0,
                  calls=(("BTCUSDT", "up", 0.55, 9), ("ETHUSDT", "down", 0.56, 2))),
    "right": dict(events=[_STREAM, *_BUSY, _verdict("win", 0.0028)], wins=27,
                  at="2026-12-24T22:00", sky_h=0, calls=(("BTCUSDT", "up", 0.55, 16),),
                  emit=[_verdict("win", 0.0028)]),
    "wrong": dict(events=[_STREAM, *_BUSY, _verdict("loss", -0.0017)], wins=27,
                  at="2026-12-24T22:00", sky_h=0, calls=(("BTCUSDT", "up", 0.55, 16),),
                  emit=[_verdict("loss", -0.0017)]),
    # Six-digit prices, five open trades, over a billion lost, the longest events (R2).
    "longest": dict(
        events=[_STREAM,
                *[_ev(100 + n, 1300 + n, "trader_opened", 1.0,
                      {"trade_id": 20 + n, "pair": ("BTC/USDT", "ETH/USDT")[n % 2],
                       "open_rate": (141000.0, 99000.0)[n % 2]}, symbol=None)
                  for n in range(6)],
                _ev(110, 1270, "trader_closed", 12.0,
                    {"trade_id": 25, "pair": "ETH/USDT", "profit_pct": -12.35},
                    symbol=None),
                _ev(111, 59, "signal_resolved", 5.0,
                    {"direction": "down", "outcome": "loss",
                     "realized_return": 0.004}, symbol="ETHUSDT"),
                _ev(112, 58, "model_losing_streak", 2.0, {"streak": 14}, symbol=None),
                _ev(113, 57, "volume_anomaly", 9.0, {}),
                _ev(114, 56, "big_move", 9.0, {"return": -0.123}, symbol="ETHUSDT"),
                _ev(115, 55, "streak", 9.0, {"direction": "down", "bars": 12})],
        wins=48, resolved=100, at="2026-12-24T22:00", sky_h=0, bars_at_prices=True,
        prices={"BTCUSDT": 123456.0, "ETHUSDT": 104412.0},
        calls=(("BTCUSDT", "down", 0.55, 0), ("ETHUSDT", "down", 0.55, 0)),
        market=dict(fear=(100, "Extreme Greed", 6), before=100,
                    swing={"BTCUSDT": 12.3, "ETHUSDT": 10.4},
                    change={"BTCUSDT": -12.3, "ETHUSDT": 19.9},
                    wipe={"binance": (7.1e8, 4.9e8)})),
    # Sources that are not there: no fear index, no day for Ethereum, no lost bets.
    "missing": dict(events=[_STREAM, *_QUIET], wins=5, judged=9, resolved=10,
                    at="2026-12-24T22:00", sky_h=0, calls=(),
                    missing=("fear", "ETHUSDT", "wipe")),
    # Three coins on the watchlist (`coins`), which `config/watchlist.yaml` has not.
    "three": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED,
                          _ev(70, 8, "big_move", 5.0, {"return": -0.02, "sigmas": 5.0},
                              symbol="SOLUSDT")],
                  wins=26, at="2026-12-24T01:00", sky_h=0,
                  coins=(*SYMBOLS, "SOLUSDT"),
                  prices={"BTCUSDT": 97412.0, "ETHUSDT": 3421.5, "SOLUSDT": 188.2},
                  calls=(("ETHUSDT", "down", 0.55, 6),),
                  market=dict(fear=(52, "Neutral", 6), wipe={"binance": (12_000.0, 8_000.0)},
                              swing={"BTCUSDT": 1.0, "ETHUSDT": 0.7, "SOLUSDT": 1.7},
                              change={"BTCUSDT": 0.4, "ETHUSDT": -0.3, "SOLUSDT": -2.4})),
    # What a tube says at odds with what just happened: a hard drop on a usual day, and
    # a coin that is quiet now on a wild one.
    "mixed": dict(events=[_STREAM, *_QUIET, *_TRADER_CLOSED,
                          _ev(71, 2, "big_move", 13.92, {"return": -0.008, "sigmas": 13.92})],
                  wins=26, at="2026-12-24T22:00", sky_h=0, calls=(),
                  market=dict(fear=(40, "Fear", 6), wipe={"binance": (12_000.0, 8_000.0)},
                              swing={"BTCUSDT": 1.0, "ETHUSDT": 2.6},
                              change={"BTCUSDT": -0.6, "ETHUSDT": 3.1})),
}
# Per scene, beside the events: `at` is the documented WORLD_TIME_OVERRIDE for the
# sky (a zoneless time is the room's own clock), `sky_h` shifts the clock the QUIET weather
# is drawn on (the weather is seeded per four hours, so this picks another
# block; 0 keeps the lab's own clock, and a market storm or rain ignores it),
# `moves` (per coin) bends the candles to what the events say and ends them at `prices`,
# `calls` are the robot's open guesses as (symbol, direction, probability,
# minutes ago). What each scene shows: calm = night, haze, no call (the reference);
# bull = dusk, rain, up; tier3 = dawn, storm, down; losing = day, snow, up;
# dormant = day, clear, none; trader = night, haze, up that is due; stale = dawn,
# clear, none.
# The market facts (T35) per scene, as simple numbers; `_lab_market` turns them into
# the raw inputs the endpoint reads (cached fear reading, day stats, the hour's
# wipe-outs), and the REAL pure code words them. fear = (number, the site's word,
# hours old); swing = ratio to a usual day per coin; change = percent per coin;
# wipe = {exchange: (up_lost, down_lost)}.
_MARKET_CALM = dict(fear=(52, "Neutral", 6), swing={"BTCUSDT": 1.0, "ETHUSDT": 0.7},
                    change={"BTCUSDT": 0.4, "ETHUSDT": -0.3},
                    wipe={"binance": (12_000.0, 8_000.0), "okx": (3_000.0, 2_000.0)})
_MARKET_STORM = dict(fear=(14, "Extreme Fear", 3),
                     swing={"BTCUSDT": 2.6, "ETHUSDT": 3.1},
                     change={"BTCUSDT": -5.1, "ETHUSDT": -7.4},
                     wipe={"binance": (2_400_000.0, 90_000.0),
                           "okx": (800_000.0, 20_000.0),
                           "bybit": (310_000.0, 5_000.0)})
_MARKET_PACKED = dict(fear=(100, "Extreme Greed", 47),
                      swing={"BTCUSDT": 12.3, "ETHUSDT": 10.4},
                      change={"BTCUSDT": -12.3, "ETHUSDT": 19.9},
                      wipe={"binance": (55_000_000.0, 41_000_000.0),
                            "okx": (9_000_000.0, 8_000_000.0),
                            "bybit": (7_000_000.0, 6_000_000.0),
                            "kraken": (4_000_000.0, 3_000_000.0)})
_MARKET_BY_SCENE = {"tier3": _MARKET_STORM, "packed": _MARKET_PACKED,
                    "losing": dict(_MARKET_STORM, fear=(31, "Fear", 20),
                                   swing={"BTCUSDT": 1.4, "ETHUSDT": 0.6},
                                   change={"BTCUSDT": -1.8, "ETHUSDT": -2.2},
                                   wipe={"binance": (150_000.0, 60_000.0)}),
                    "bull": dict(_MARKET_CALM, fear=(68, "Greed", 8),
                                 change={"BTCUSDT": 2.2, "ETHUSDT": 3.4})}
CALM_AT = SCENES["calm"]["at"]
DEFAULT_SCENES = ("calm", "tier3", "losing", "dormant", "stale", "empty")


def scene_at(spec: dict, script: list | None, t: float | None) -> dict:
    """`spec` as it stands `t` seconds into a motion script: its events have
    happened, and the last item with `calls` says which guesses are open."""
    past = [item for item in script or [] if t is not None and item["at"] <= t]
    if not past:
        return spec
    events = [e for e in (scripted_event(i, item) for i, item in enumerate(past)) if e]
    calls = [item["calls"] for item in past if "calls" in item]
    return {**spec, "events": [*spec["events"], *events],
            "calls": calls[-1] if calls else spec.get("calls", ())}


def scripted_event(i: int, item: dict) -> dict | None:
    """The event of a script's item, complete; None for one that only sets `calls`."""
    if "event" not in item:
        return None
    return {"id": 900 + i, "occurred_at": _iso(0), "symbol": "BTCUSDT",
            "severity": 1.0, "payload": {}, **item["event"]}


def scene_state(name: str, script: list | None = None, t: float | None = None,
                *, room: bool = True) -> dict | None:
    """What `/world/state` answers for a scene, or None for a 404. The same
    composition the endpoint performs (project, attach reactions, accuracy,
    prices), so a scene carries every key the real endpoint does. `room`: with the
    block only the 3D page asks for, which code from before it cannot build."""
    from world.public import attach_reactions, project_state

    spec = scene_at(SCENES[name], script, t)
    if spec.get("state_404"):
        return None
    state = attach_reactions(project_state(spec["events"], now=FIXED_NOW))
    state["model"]["accuracy"] = _accuracy(spec["wins"], spec.get("resolved", 50))
    state["prices"] = dict(spec.get("prices", PRICES))
    if room:
        state["room"] = scene_room(spec, state)
    return state


def _lab_judged(spec: dict) -> list[dict]:
    """The robot's last judged guesses (R2), as the endpoint reads them: `judged` of them,
    100 if not told, of which `wins` percent were right, in an order that is the same
    every run. A verdict the scene sends (`emit`) is the newest of them."""
    count, x, out = spec.get("judged", 100), 7, []
    told = [e["payload"]["outcome"] for e in spec.get("emit") or ()
            if e["event_type"] == "signal_resolved"]
    for i in range(count):
        x = (x * 1103515245 + 12345) % 2**31
        out.append((x, i))
    right = {i for _, i in sorted(out)[:round(count * spec["wins"] * 100
                                              / spec.get("resolved", 50) / 100)]}
    return [{"symbol": SYMBOLS[i % 2], "interval": "1m", "horizon_bars": 15,
             "signal_timestamp": FIXED_NOW - timedelta(minutes=60 + 35 * i),
             "direction": "up",
             "outcome": told[i] if i < len(told) else "win" if i in right else "loss"}
            for i in range(count)]


def _lab_market(spec: dict):
    """(fear, day_stats, wipeout) for a scene: the raw inputs of the T35 facts."""
    m = spec.get("market") or _MARKET_BY_SCENE.get(
        next((n for n, sc in SCENES.items() if sc is spec or sc["events"] == spec["events"][:len(sc["events"])]
              and sc.get("at") == spec.get("at")), ""), _MARKET_CALM)
    number, word, hours = m["fear"]
    fear = {"number": number, "classification": word, "before": m.get("before", 58),
            "as_of": FIXED_NOW - timedelta(hours=hours),
            "fetched_at": FIXED_NOW - timedelta(minutes=10)}
    bars, daily = {}, {}
    prices, age = spec.get("prices", PRICES), timedelta(minutes=spec.get("bar_age", 0) + 1)
    for symbol, ratio in m["swing"].items():
        # A day that ends at the price on the monitor, came to it from `pct` away, and
        # reached further than that by what the swing leaves, more of it below.
        pct, last = m["change"][symbol] / 100, prices[symbol]
        first = last / (1 + pct)
        usual = max(0.02, abs(pct) * 1.1 / ratio)
        spare = first * usual * ratio - abs(last - first)
        bars[symbol] = {"high": max(first, last) + 0.4 * spare,
                        "low": min(first, last) - 0.6 * spare,
                        "count": 1441 - round(age.total_seconds() / 60),
                        "first_open": first, "last_close": last,
                        "first_ts": FIXED_NOW - timedelta(hours=24),
                        "last_ts": FIXED_NOW - age}
        daily[symbol] = [{"open": 100.0, "high": 100.0 * (1 + usual), "low": 100.0}
                         for _ in range(31)]
    shape = m.get("shape", (3, 2, 5, 4, 2, 6, 9, 5, 7, 18, 11, 6))
    venues = {v: {"covered": 60, "up_lost": up, "down_lost": down, "missing": 0,
                  "steps": [(up + down) * part / sum(shape) for part in shape]}
              for v, (up, down) in m["wipe"].items()}
    return fear, {"bars": bars, "daily": daily}, {"minutes": 60, "venues": venues}


def scene_room(spec: dict, state: dict) -> dict:
    """The `room` block for a scene, built by the REAL code (world.room and the
    pieces it assembles) from the scene's own state on the lab's fixed clock, so
    it cannot drift from the shape the endpoint serves. Only the inputs the
    endpoint reads from the database or the environment are given here: the open
    calls, the time-of-day override and the weather clock. No environment is
    touched (the lab serves from threads)."""
    from world.daylight import daylight_for
    from world.public import build_room_block
    from world.weather import weather_for

    calls = [
        {"symbol": sym, "interval": "1m", "horizon_bars": 15, "direction": way,
         "probability": prob,
         "signal_timestamp": FIXED_NOW - timedelta(minutes=ago)}
        for sym, way, prob, ago in spec.get("calls", ())
    ]
    from world.trader_events import TRADER_EVENT_TYPES, book_of

    fear, day_stats, wipeout = _lab_market(spec)
    his = [e for e in spec["events"] if e["event_type"] in TRADER_EVENT_TYPES]
    gone = spec.get("missing", ())             # sources that could not be read
    if "fear" in gone:
        fear = None
    if "wipe" in gone:
        wipeout = None
    for symbol in set(gone) & set(SYMBOLS):
        day_stats["bars"].pop(symbol, None)
    room = build_room_block(state, now=FIXED_NOW, open_calls=calls,
                            watched=spec.get("coins", SYMBOLS), fear=fear, day_stats=day_stats,
                            wipeout=wipeout, judged=_lab_judged(spec),
                            trades=book_of(sorted(his, key=lambda e: e["occurred_at"],
                                                  reverse=True)),
                            clock=FIXED_NOW, price_times={
                                s: _iso(spec.get("bar_age", 0))
                                for s in spec.get("coins", SYMBOLS)})
    room["time"] = daylight_for(FIXED_NOW, override=spec.get("at"))
    if spec.get("sky_h"):
        room["weather"] = weather_for(
            state, FIXED_NOW + timedelta(hours=spec["sky_h"]))
    return room


def clock_text(hour: float) -> str:
    """A time of day, 0 to 24, as WORLD_TIME_OVERRIDE takes it."""
    minutes = round(hour * 60) % 1440
    return f"2026-12-24T{minutes // 60:02d}:{minutes % 60:02d}"


def hour_block(hour: float) -> dict:
    """What Python would serve as `room.time` at that hour."""
    from world.daylight import daylight_for

    return daylight_for(FIXED_NOW, override=clock_text(hour))


def scene_bars(name: str, symbol: str) -> list[dict] | None:
    """120 one-minute candles ending `bar_age` minutes before FIXED_NOW. A
    seeded walk, so the picture is the same every run."""
    spec = SCENES[name]
    if spec.get("no_bars"):
        return None
    seed = sum(map(ord, symbol))
    price = 97400.0 if symbol.startswith("BTC") else 3420.0
    if spec.get("bars_at_prices"):
        price = spec["prices"][symbol]
    out = []
    x = seed
    for i in range(120):
        x = (x * 1103515245 + 12345) % 2**31
        step = ((x / 2**31) - 0.5) * price * 0.0016
        o, c = price, price + step
        hi = max(o, c) + abs(step) * 0.4
        lo = min(o, c) - abs(step) * 0.4
        out.append({
            "timestamp": _iso(spec.get("bar_age", 0) + (119 - i)),
            "open": round(o, 2), "high": round(hi, 2), "low": round(lo, 2),
            "close": round(c, 2), "volume": 10.0 + i % 7,
        })
        price = c
    if "moves" in spec:
        bend_bars(out, spec.get("prices", PRICES)[symbol], spec["moves"].get(symbol, ()))
    return out


def bend_bars(bars: list[dict], price: float, moves) -> None:
    """Makes the candles tell what a scene's events say. `moves`: (from, to, percent), a
    steady move between those two minutes before the last candle; the last one closes at
    `price`, so that chart, trades and day all speak of the same money."""
    ends = price / bars[-1]["close"]

    def factor(age: float) -> float:
        f = ends
        for start, stop, percent in moves:
            done = min(1.0, max(0.0, (start - age) / (start - stop)))
            f *= (1 + percent / 100 * done) / (1 + percent / 100)
        return f

    for i, bar in enumerate(bars):
        age = len(bars) - 1 - i
        up = max(bar["open"], bar["close"])
        over, under = bar["high"] - up, min(bar["open"], bar["close"]) - bar["low"]
        o, c = bar["open"] * factor(age + 1), bar["close"] * factor(age)
        bar.update(open=round(o, 2), close=round(c, 2), high=round(max(o, c) + over, 2),
                   low=round(min(o, c) - under, 2))


# --- the server --------------------------------------------------------------


class LabServer:
    """Serves one scene at a time. `client_get` is the only road to the app and
    it only ever carries GETs; a POST cannot reach it."""

    def __init__(self, scene: str = "calm", *, rules=None):
        os.environ.pop("DATABASE_URL", None)
        os.environ["POSTGRES_WRITE_ENABLED"] = "0"
        os.environ["SCHEDULER_ENABLED"] = "false"
        os.environ["WS_INGEST_ENABLED"] = "false"
        from fastapi.testclient import TestClient

        from api.main import app

        self._client = TestClient(app)        # no `with`: the lifespan never runs
        self._lock = threading.Lock()
        self.scene = scene
        self.weather: dict | None = None      # in place of the scene's own
        self.hour: float | None = None        # the same for the time of day
        self.script: list | None = None       # a motion script: the world goes on
        self.rules = list(rules or [])        # [(path_prefix, "503" | callable)]
        self.requests: list[str] = []
        self.heartbeats: list[dict] = []
        self.unexpected: list[str] = []
        self.forwarded_posts = 0
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        if self.http.server_address[1] == 8000:
            raise SystemExit("REFUSED: the lab must never sit on port 8000")
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def client_get(self, path: str, **env):
        coins = SCENES.get(self.scene, {}).get("coins")
        listed = patch("api.routers.world.load_watchlist", return_value=SimpleNamespace(
            tickers=[SimpleNamespace(symbol=s, market="crypto", predict=True)
                     for s in coins])) if coins else contextlib.nullcontext()
        with self._lock, patch.dict(os.environ, env), listed:
            return self._client.get(path)

    def close(self):
        self.http.shutdown()
        self.http.server_close()

    def respond(self, method: str, path: str, body: bytes = b""):
        """(status, content_type, bytes). Pure routing, no socket: the tests
        drive this directly as well as over HTTP."""
        self.requests.append(f"{method} {path}")
        route = urlsplit(path).path
        if method == "POST":
            if route == "/world/heartbeat":
                try:
                    self.heartbeats.append(json.loads(body or b"{}"))
                except ValueError:
                    self.heartbeats.append({"unparsed": True})
                return 200, "application/json", b'{"status":200,"data":{}}'
            self.unexpected.append(f"{method} {path}")
            return 404, "application/json", b"{}"
        for prefix, action in self.rules:
            if route.startswith(prefix):
                if action == "503":
                    return 503, "text/plain", b"lab: unavailable"
                got = self.client_get(path)
                return (got.status_code, got.headers.get("content-type", ""),
                        action(got.content))
        if route == "/world" or route.startswith("/static/"):
            # The page is served with the hour it opens at: the scene's, not the wall's.
            at = (clock_text(self.hour) if self.hour is not None
                  else SCENES[self.scene].get("at", CALM_AT))
            got = self.client_get(path, WORLD_TIME_OVERRIDE=at)
            return got.status_code, got.headers.get("content-type", ""), got.content
        if route == "/world/state":
            t = re.search(r"[?&]lab_t=(-?[\d.]+)", path)
            asked = bool(re.search(r"[?&]room=1(&|$)", path))    # as the real endpoint does
            state = scene_state(self.scene, self.script, float(t[1]) if t else None, room=asked)
            if state is None:
                return 404, "application/json", b'{"detail":"No world events"}'
            if asked and self.weather:
                state["room"]["weather"] = self.weather
            if asked and self.hour is not None:
                state["room"]["time"] = hour_block(self.hour)
            return 200, "application/json", json.dumps(
                {"status": 200, "data": state}).encode()
        m = re.fullmatch(r"/bars/([A-Za-z]+)", route)
        if m:
            bars = scene_bars(self.scene, m.group(1).upper())
            if bars is None:
                return 404, "application/json", b'{"detail":"No bars"}'
            return 200, "application/json", json.dumps(
                {"status": 200, "data": {"ticker": m.group(1).upper(),
                                         "interval": "1m", "count": len(bars),
                                         "bars": bars}}).encode()
        if route.startswith("/stream/"):
            return 204, "text/plain", b""
        self.unexpected.append(f"{method} {path}")
        return 404, "text/plain", b"lab: unknown path"

    def _handler(self):
        lab = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _go(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                status, ctype, data = lab.respond(method, self.path, body)
                self.send_response(status)
                if data:
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if data:
                    self.wfile.write(data)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

        return Handler


# --- the page shim -----------------------------------------------------------

SHIM = r"""
(() => {
const cfg = window.__labCfg || {};
const L = window.__lab = { frame: 0, pending: 0, lastFetch: 0, frozen: false,
  draws: 0, sources: [], seeded: !!cfg.freeze };
// A fake SSE: handlers attach, __emit delivers. Headless Chrome hangs on the
// real one (feedback_screenshotting_the_world_page).
window.EventSource = function () {
  this.readyState = 1; this.onmessage = null; this.onerror = null;
  this.listeners = [];
  this.addEventListener = (t, f) => { if (t === "message") this.listeners.push(f); };
  this.removeEventListener = () => {}; this.close = () => {};
  L.sources.push(this);
};
window.__emit = (ev) => {
  const m = { data: JSON.stringify(ev) };
  for (const s of L.sources) { if (s.onmessage) s.onmessage(m); s.listeners.forEach(f => f(m)); }
};
const f0 = window.fetch.bind(window);
const gates = [];
// Seconds into the script: the world the server answers with goes on with the page.
L.t = () => cfg.freeze ? (L.frame - (cfg.base || 0)) / 30 : L.t0 ? (performance.now() - L.t0) / 1000 : -1;
window.fetch = (...a) => { let url = String(a[0] && a[0].url || a[0]);
  if (cfg.scripted && url.includes("/world/state")) { url += (url.includes("?") ? "&" : "?") + "lab_t=" + L.t().toFixed(2); a[0] = url; }
  L.pending++; return f0(...a).then(
  async (r) => { if (cfg.freeze) await new Promise((go) => gates.push({ go, state: url.includes("/world/state") })); return r; }
).finally(() => { L.pending--; L.lastFetch = L.frame; }); };
for (const n of ["drawArrays","drawElements","drawArraysInstanced","drawElementsInstanced"]) {
  const o = WebGL2RenderingContext.prototype[n];
  WebGL2RenderingContext.prototype[n] = function (...a) { L.draws++; return o.apply(this, a); };
}
if (!cfg.freeze) {                     // live mode: real clock, real frames
  // A frame is a rAF callback that drew something (fps for perf and soak).
  L.frames = 0; let seen = 0; const raf0 = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (f) => raf0((t) => { const r = f(t); if (L.draws !== seen) { seen = L.draws; L.frames++; } return r; });
  L.play = (items) => { L.t0 = performance.now(); items.forEach(([at, e]) => setTimeout(() => {
    if (e) window.__emit({ ...e, occurred_at: new Date().toISOString() }); else window.__world3d?.refresh(); }, at * 1000 + 50)); return true; };
  return;
}
const stops = cfg.stops || (cfg.freezeAt != null ? [cfg.freezeAt] : []);
L.si = 0; L.stopped = -1;
// The clock of a held picture has nothing to do with the real one, on which the worker that
// makes the trader's bodies rests: here it does not, so that he has them when it is taken.
if (window.Worker) { const send = Worker.prototype.postMessage;
  Worker.prototype.postMessage = function (m, ...a) { return send.call(this, m && m.rest ? { ...m, rest: 0 } : m, ...a); }; }
// motion: the clock holds at each stop and runs on when python calls resume().
L.resume = () => { L.frozen = false; arm(); };
let s = 1234567 >>> 0;                 // mulberry32
Math.random = () => { s = (s + 0x6D2B79F5) >>> 0; let t = s;
  t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const RD = Date, T0 = cfg.now, BASE = 1000; let vt = 0;
class FD extends RD { constructor(...a) { if (a.length === 0) super(T0 + vt); else super(...a); }
  static now() { return T0 + vt; } }
window.Date = FD;
performance.now = () => BASE + vt;
const raf = window.requestAnimationFrame.bind(window);
let q = new Map(), id = 1, armed = false, lastReal = -1e9;
function arm() { if (!armed) { armed = true; raf(pump); } }
function pump() {
  armed = false;
  if (L.frozen) return;
  const r = RD.now();
  if (r - lastReal < 30) { arm(); return; }       // 30 fps, 1:1 with real time
  lastReal = r; L.tick = (L.tick || 0) + 1;
  // Virtual time does not start until the first /world/state answer is let
  // through, so how long the modules took to load (real time) cannot shift any
  // animation's phase. After that, answers land on whole virtual seconds, so a
  // tween that starts when data arrives starts on the same frame every run.
  if (!L.started) {
    const g = gates.findIndex((x) => x.state);
    if (g >= 0 && L.tick % 30 === 0) { L.started = true; gates.splice(g, 1)[0].go(); }
  }
  if (L.started) {
    vt += 1000 / 30; L.frame++;
    if (L.frame % 30 === 0) while (gates.length) gates.shift().go();
  }
  if (cfg.emitAt != null && L.frame === cfg.emitAt) (cfg.emit || []).forEach(window.__emit);
  (cfg.emits || []).forEach(([f, e]) => { if (L.frame === f) { if (e) window.__emit(e); else window.__world3d?.refresh(); } });
  const cur = q; q = new Map();
  for (const f of cur.values()) { try { f(BASE + vt); } catch (e) { setTimeout(() => { throw e; }); } }
  if (L.si < stops.length && L.frame >= stops[L.si] && window.__worldDrawn
      && (L.si > 0 || (L.pending === 0 && L.frame - L.lastFetch >= 10))) {
    L.stopped = L.si++; L.frozen = true; return;
  }
  arm();                       // the clock runs even while nothing asks for a frame
}
window.requestAnimationFrame = (f) => { q.set(id, f); arm(); return id++; };
window.cancelAnimationFrame = (i) => { q.delete(i); };
})();
"""

_RENDERER_JS = (
    "(() => { const g = document.createElement('canvas').getContext('webgl2');"
    " if (!g) return null; const x = g.getExtension('WEBGL_debug_renderer_info');"
    " return String(g.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : g.RENDERER)); })()"
)


def scene_events(scene: str) -> list | None:
    """The scene's live events, with the words the stream would send along."""
    events = SCENES[scene].get("emit")
    try:
        from world.public import stage_event
    except ImportError:        # `--root` at code from before the 3D room: events went out plain
        return events
    return events and [stage_event(event, now=FIXED_NOW) for event in events]


def shim_source(*, freeze: bool, freeze_at: int | None = None,
                emit: list | None = None, stops: list[int] | None = None,
                emits: list | None = None, scripted: bool = False) -> str:
    cfg = {"scripted": scripted, "base": FREEZE_FRAME, "freeze": freeze, "freezeAt": freeze_at, "stops": stops, "emits": emits or [],
           "now": int(FIXED_NOW.timestamp() * 1000),
           "emit": emit or [], "emitAt": EMIT_FRAME if emit else None}
    return f"window.__labCfg = {json.dumps(cfg)};\n" + SHIM


# --- the browser -------------------------------------------------------------


class Lab:
    """One Chrome, one server. A context manager so nothing outlives the run."""

    def __init__(self, *, scene="calm", mode="gpu", rules=None, root_note=""):
        self.server = LabServer(scene, rules=rules)
        self.profile = Path(tempfile.mkdtemp(prefix="room-lab-chrome-"))
        try:
            self.session = _Session(
                free_port(), self.profile,
                extra_args=(*GPU_FLAGS[mode], "--mute-audio",
                            "--disable-background-networking",
                            "--disable-extensions", "--disable-component-update"),
            )
        except Exception:
            self.server.close()
            shutil.rmtree(self.profile, ignore_errors=True)
            raise
        self.chrome_pid = self.session._proc.pid
        s = self.session
        s.cmd("Page.enable")
        s.cmd("Runtime.enable")
        s.cmd("Emulation.setDeviceMetricsOverride", width=VIEWPORT[0],
              height=VIEWPORT[1], deviceScaleFactor=1, mobile=False)
        self.software = mode == "soft"
        self.gl = self.eval(_RENDERER_JS)
        if not self.software:
            require_hardware_gl(self.gl)
        self.hide_software = self.software
        self.extra_js = ""
        self._script = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.session.close()
        self.server.close()
        shutil.rmtree(self.profile, ignore_errors=True)

    def eval(self, js: str):
        r = self.session.cmd("Runtime.evaluate", expression=js,
                             returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"page script failed: {r['exceptionDetails']}")
        return r.get("result", {}).get("value")

    def load(self, path: str, *, freeze: bool, scene: str | None = None,
             emit: list | None = None, stops: list[int] | None = None,
             emits: list | None = None):
        if scene:
            self.server.scene = scene
        if self._script:
            self.session.cmd("Page.removeScriptToEvaluateOnNewDocument",
                             identifier=self._script)
        self._script = self.session.cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            source=(HIDE_RENDERER_JS if self.hide_software else "") + self.extra_js
            + shim_source(freeze=freeze, freeze_at=FREEZE_FRAME if freeze else None,
                               emit=emit, stops=stops, emits=emits,
                               scripted=self.server.script is not None),
        )["identifier"]
        self.session.cmd("Page.navigate", url=self.server.base + path)

    def wait(self, js: str, timeout: float, poll: float = 0.25):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.eval(js):
                    return True
            except RuntimeError:
                pass
            time.sleep(poll)
        return False

    def gc_heap(self) -> int:
        """Collects garbage over CDP and returns the page's used JS heap in bytes."""
        self.session.cmd("HeapProfiler.collectGarbage")
        return int(self.session.cmd("Runtime.getHeapUsage")["usedSize"])

    def shot(self) -> bytes:
        import base64

        return base64.b64decode(
            self.session.cmd("Page.captureScreenshot", format="png")["data"])

    def frame(self, path: str, scene: str) -> bytes:
        """A frozen, repeatable frame of `path` in `scene`."""
        self.load(path, freeze=True, scene=scene)
        if not self.wait("window.__lab && window.__lab.frozen === true", 60):
            state = self.eval("JSON.stringify({l: window.__lab && "
                              "{f: window.__lab.frame, p: window.__lab.pending}, "
                              "d: !!window.__worldDrawn})")
            raise RuntimeError(f"{path} never froze on a drawn frame: {state}")
        time.sleep(0.4)
        png = self.shot()
        if frame_is_blank(png):
            raise SystemExit(f"REFUSED: the capture of {path} ({scene}) is blank.")
        return png


def room_path(renderer: str) -> str:
    return f"/world?renderer={renderer}"


def parse_weather(text: str) -> dict:
    """`kind:intensity:wind` -> the block Python would send."""
    kind, _, rest = text.partition(":")
    intensity, _, wind = rest.partition(":")
    try:
        return {"kind": kind, "intensity": float(intensity or 0.5), "wind": float(wind or 0)}
    except ValueError:
        raise SystemExit(f"--weather wants kind:intensity:wind, got {text!r}") from None


def parse_hour(text: str) -> float:
    """`12`, `6.5` or `18:30` -> hours."""
    hours, _, minutes = text.partition(":")
    try:
        hour = float(hours) + float(minutes or 0) / 60
    except ValueError:
        hour = -1.0
    if not 0 <= hour <= 24:
        raise SystemExit(f"--hour wants 0 to 24 or HH:MM, got {text!r}")
    return hour


def compare_frame(lab: Lab, scene: str, renderers, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    got, labels = {}, {}
    for name in renderers:
        lab.server.scene = scene
        lab.load(room_path(name), freeze=True, scene=scene, emit=scene_events(scene))
        if not lab.wait("window.__lab && window.__lab.frozen === true", 60):
            raise RuntimeError(f"{name} never froze in {scene}")
        time.sleep(0.4)
        png = lab.shot()
        if frame_is_blank(png):
            raise SystemExit(f"REFUSED: {name}/{scene} capture is blank.")
        got[name] = png
        labels[name] = name.upper()
        if name == "three":
            drawn = json.loads(lab.eval("JSON.stringify(window.__world3d.stats())"))
            labels[name] += f" {drawn['width']}x{drawn['height']}"
            print(f"{scene}: palette {palette_check(png)}, first frame "
                  f"{drawn['firstFrameMs']} ms on the lab's clock, bakes {drawn['bakes']}")
        (out / f"{name}.png").write_bytes(png)
    if {"pixi", "three"} <= set(got):
        (out / "side.png").write_bytes(compose_side(
            got["pixi"], got["three"], (labels["pixi"], labels["three"])))
    return got


def _world3d(name: str) -> str:
    return (REPO / "api" / "static" / "world3d" / name).read_text()


def palette_colours(room_only: bool = False) -> set[tuple[int, int, int]]:
    """The colours of the whole picture, or only the room's own: palette.js lists those
    first and says how many they are. The rest are the city's."""
    text = _world3d("palette.js")
    table = re.search(
        r"export const PAL = \{(.*?)\};", _world3d("colours.js"), re.S
    ).group(1)
    listed = [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
              for h in re.findall(r"#([0-9a-fA-F]{6})", table)]
    own = int(re.search(r"export const ROOM_COLOURS = (\d+);", text).group(1))
    return set(listed[:own] if room_only else listed)


def window_box() -> tuple[int, int, int, int]:
    """Left, top, right, bottom of the window in the 1920x960 picture (renderer.js)."""
    left, top, width, height = map(int, re.search(
        r"const WINDOW = \[(\d+), H - (\d+), (\d+), (\d+)\];", _world3d("renderer.js")).groups())
    # `H - n` is the lower edge counted from the bottom, so n is the same edge from the top.
    return 2 * left, 2 * (top - height), 2 * (left + width), 2 * top


def palette_check(png: bytes) -> dict:
    """What pixel art must be: only the palette's colours, the city's own ones nowhere but
    in the window, and every pixel of the drawing a whole square of the 1920x960 picture."""
    from PIL import Image, ImageChops

    img = Image.open(io.BytesIO(png)).convert("RGB")
    counts = img.getcolors(maxcolors=2_000_000) or []
    room = palette_colours(room_only=True)
    city = palette_colours() - room
    left, top, right, bottom = window_box()
    seen = img.crop((min(left, img.width), min(top, img.height),
                     min(right, img.width), min(bottom, img.height)))
    within = (seen.getcolors(maxcolors=2_000_000) or []) if min(seen.size) else []
    small = img.resize((img.width // 2, img.height // 2), Image.NEAREST)
    squares = small.resize(img.size, Image.NEAREST)
    return {"colours": len(counts),
            "foreign_pixels": sum(n for n, c in counts if c not in room)
            - sum(n for n, c in within if c in city),
            "square": ImageChops.difference(img, squares).getbbox() is None}


STILL = REPO / "tools" / "room_still.json"


def run_still(lab: Lab, out: Path, against: Path | None) -> dict:
    """The page itself, given the approved picture's words and held still."""
    out.mkdir(parents=True, exist_ok=True)
    lab.frame(room_path("three"), "calm")
    lab.eval(f"(window.__world3d.still({STILL.read_text()}), true)")
    time.sleep(0.5)
    png = lab.shot()
    (out / "still.png").write_bytes(png)
    result = {"gl": lab.gl, "image": str(out / "still.png"), "palette": palette_check(png)}
    if against:
        want = against.read_bytes()
        result["against"] = {"image": str(against), **pixel_diff(want, png)}
        (out / "still-diff.png").write_bytes(diff_picture(want, png))
    return result


def diff_picture(a_png: bytes, b_png: bytes) -> bytes:
    """B in grey, with every pixel that is not A's in red and a ring round it."""
    from PIL import Image, ImageChops, ImageFilter

    a, b = (Image.open(io.BytesIO(p)).convert("RGB") for p in (a_png, b_png))
    r, g, bl = ImageChops.difference(a, b).split()
    mask = ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v else 0)
    wide = mask.filter(ImageFilter.MaxFilter(17))
    ring = ImageChops.subtract(wide, wide.filter(ImageFilter.MinFilter(3)))
    img = b.convert("L").point(lambda v: v // 2 + 20).convert("RGB")
    img.paste((255, 200, 60), mask=ring)
    img.paste((255, 40, 40), mask=mask)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def compose_side(pixi_png: bytes, three_png: bytes, labels=("PIXI", "THREE")) -> bytes:
    """Two frames stacked, one label bar above each, 1920 wide."""
    from PIL import Image, ImageDraw, ImageFont

    a, b = (Image.open(io.BytesIO(p)).convert("RGB") for p in (pixi_png, three_png))
    bar = 36
    canvas = Image.new("RGB", (a.width, a.height + b.height + 2 * bar), (10, 12, 18))
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    draw = ImageDraw.Draw(canvas)
    y = 0
    for label, img in zip(labels, (a, b)):
        draw.text((12, y + 6), label, fill=(230, 230, 230), font=font)
        canvas.paste(img, (0, y + bar))
        y += bar + img.height
    buf = io.BytesIO()
    canvas.save(buf, "PNG")
    return buf.getvalue()


def pixel_diff(a_png: bytes, b_png: bytes) -> dict:
    from PIL import Image, ImageChops

    a, b = (Image.open(io.BytesIO(p)).convert("RGB") for p in (a_png, b_png))
    if a.size != b.size:
        return {"same_size": False, "differing": None, "size": (a.size, b.size)}
    box = ImageChops.difference(a, b).getbbox()
    if box is None:
        return {"same_size": True, "differing": 0, "bbox": None}
    # Any channel counts: a luma conversion would round a 1-step red change to 0.
    r, g, bl = ImageChops.difference(a, b).split()
    worst = ImageChops.lighter(ImageChops.lighter(r, g), bl)
    return {"same_size": True, "differing": a.width * a.height - worst.histogram()[0],
            "bbox": box}


# --- failure checks ----------------------------------------------------------


def _load_log(server: LabServer) -> list[str]:
    return [r.split(" ", 1)[1] for r in server.requests
            if r.startswith("GET /world") and not r.startswith("GET /world/")]


# What goes wrong in the 3D page's own browser, before its modules run; the Pixi page it
# ends on is left alone. The GPU, its shader compiler and its context loss are real.
_ON_THREE = "if (!location.search.includes('renderer=pixi')) { %s }\n"
BROWSER_FAILURES = {
    # Four animation frames a second, which is what a CPU rasteriser makes of the room.
    "slow": """const r0 = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = (f) => setTimeout(() => r0(f), 240);""",
    # The context goes after 3 s and comes back under a CPU rasteriser's name.
    "restoredsoft": """const P = WebGL2RenderingContext.prototype, get = P.getParameter; let soft = false;
      P.getParameter = function (k) { return soft && k === 37446 ? 'ANGLE (Google, SwiftShader)' : get.call(this, k); };
      setTimeout(() => { const c = document.querySelector('#room canvas').getContext('webgl2');
        const e = c.getExtension('WEBGL_lose_context'); e.loseContext();
        setTimeout(() => { soft = true; e.restoreContext(); }, 1000); }, 3000);""",
    # The driver refuses the shaders that turn light into colours.
    "badshader": """const P = WebGL2RenderingContext.prototype, src = P.shaderSource;
      P.shaderSource = function (s, t) { src.call(this, s, /tRamp/.test(t) ? t + '\\n not glsl' : t); };""",
}


def check_failure(case: str, out: Path) -> dict:
    """Nothing set, so `/world` is the 3D room: a 3D module missing, boot throwing or the browser
    failing (`BROWSER_FAILURES`): the page must end on the Pixi room after one 3D
    retry at most. Real time, real GPU."""
    os.environ.pop("WORLD_RENDERER", None)
    rules = []
    if case in BROWSER_FAILURES:
        pass
    elif case == "modblock":
        rules = [("/static/world3d/stage.js", "503")]
    elif case == "bootthrow":
        def mutate(data: bytes) -> bytes:
            text = data.decode()
            if "buildPicture(stage);" not in text:
                raise SystemExit("lab: world3d/main.js changed; update bootthrow")
            return text.replace(
                "buildPicture(stage);",
                'throw new Error("lab: boot exception");').encode()
        rules = [("/static/world3d/main.js", mutate)]
    else:
        raise SystemExit(f"unknown failure case {case!r}")
    out.mkdir(parents=True, exist_ok=True)
    with Lab(scene="calm", rules=rules) as lab:
        if case in BROWSER_FAILURES:
            lab.extra_js = _ON_THREE % BROWSER_FAILURES[case]
        lab.load("/world", freeze=False)
        landed = lab.wait("location.search.includes('renderer_fallback')", 120, 1)
        lab.wait("!!window.__worldDrawn", 40)
        time.sleep(2)
        loads = _load_log(lab.server)
        final = lab.eval("location.pathname + location.search")
        drawn = lab.eval("!!window.__worldDrawn")
        canvases = lab.eval("document.querySelectorAll('canvas').length")
        png = lab.shot()
        (out / f"fail-{case}.png").write_bytes(png)
        return {
            "case": case, "gl": lab.gl, "landed_on_pixi": bool(landed),
            "final_url": final, "loads": loads,
            "three_retry_loads": sum("three_retry=1" in x for x in loads),
            "pixi_drawn": drawn, "canvases": canvases,
            "heartbeats": lab.server.heartbeats[-2:],
            "unexpected": lab.server.unexpected,
            "image": str(out / f"fail-{case}.png"),
        }


def check_outage(out: Path) -> dict:
    """The 3D room after its server has been silent for longer than the facts keep:
    a frame before, one after, and one after the next good answer."""
    out.mkdir(parents=True, exist_ok=True)
    with Lab(scene="calm") as lab:
        lab.load(room_path("three"), freeze=False)
        lab.wait("!!window.__worldDrawn", 60)
        shots = {}

        def keep(name):
            time.sleep(2)
            (out / f"outage-{name}.png").write_bytes(lab.shot())
            shots[name] = str(out / f"outage-{name}.png")

        keep("before")
        lab.server.rules = [("/world/state", "503"), ("/bars/", "503")]
        # The page's stopwatch reads the wall clock: ten minutes go by at once.
        lab.eval("(() => { const d = Date.now; Date.now = () => d() + 600000; return true; })()")
        time.sleep(22)                                   # the charts ask every 20 s
        keep("after")
        lab.server.rules = []
        lab.eval("window.__world3d.refresh().then(() => true)")
        time.sleep(22)
        keep("back")
        return {"gl": lab.gl, "images": shots, "unexpected": lab.server.unexpected,
                "failed": lab.eval("window.__roomFailed || null")}


_CONTEXT_JS = """
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const c = document.querySelector('#room canvas');
  const gl = c.getContext('webgl2');
  const ext = gl.getExtension('WEBGL_lose_context');
  const before = window.__world3d.stats().frames;
  ext.loseContext();
  await sleep(1500);
  const lostSeen = gl.isContextLost();
  const during = window.__world3d.stats().frames;
  ext.restoreContext();
  await sleep(4000);
  return JSON.stringify({before, during, lostSeen, after: window.__world3d.stats().frames,
    restored: !gl.isContextLost(), failed: window.__roomFailed || null,
    url: location.pathname + location.search});
})()
"""


def check_contextloss(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    with Lab(scene="calm") as lab:
        lab.load("/world?renderer=three", freeze=False)
        lab.wait("window.__world3d && window.__world3d.stats() && "
                 "window.__world3d.stats().frames > 20", 60)
        result = json.loads(lab.eval(_CONTEXT_JS))
        time.sleep(1)
        png = lab.shot()
        (out / "context-restored.png").write_bytes(png)
        result.update(gl=lab.gl, blank=frame_is_blank(png),
                      image=str(out / "context-restored.png"),
                      unexpected=lab.server.unexpected)
        return result


def check_frame(out: Path) -> dict:
    """The 3D room in a real browser, at rest and while things move: the palette and
    nothing else, in whole squares, baked once, with nothing reported as broken."""
    out.mkdir(parents=True, exist_ok=True)
    with Lab(scene="calm") as lab:
        lab.extra_js = ("window.__said = []; for (const k of ['error', 'warn']) { const f = console[k];"
                        " console[k] = (...a) => { window.__said.push(a.map(String).join(' ').slice(0, 300)); f(...a); }; }\n")
        lab.load(room_path("three"), freeze=False)
        lab.wait("!!window.__worldDrawn", 60)
        frames = []
        for i in range(4):
            time.sleep(1.5)
            png = lab.shot()
            (out / f"frame-{i}.png").write_bytes(png)
            frames.append(palette_check(png))
        return {"gl": lab.gl, "frames": frames, "said": lab.eval("window.__said"),
                "stats": json.loads(lab.eval("JSON.stringify(window.__world3d.stats())")),
                "failed": lab.eval("window.__roomFailed || null"),
                "unexpected": lab.server.unexpected}


# --- motion, perf, soak ------------------------------------------------------
#
# Every page these modes open goes through `Lab.load`, so it talks to the
# LabServer, which records `POST /world/heartbeat` and answers 200 itself: a
# heartbeat tells the watchdog a live on-air renderer exists, and these pages
# are not that. `_no_forwarded_posts` is the closing check in each mode.

PAGE_STATS_JS = (
    "JSON.stringify({frames: (window.__lab||{}).frames||0, draws: (window.__lab||{}).draws||0,"
    " heap: (performance.memory||{}).usedJSHeapSize||0,"
    " lost: !!(window.__roomLost), failed: window.__roomFailed||null})"
)
NOT_A_MEASUREMENT = ("another Chrome or OBS is running on this machine, so these "
                     "numbers prove only that the tool works")


FAST_SCENES = ("calm", "bull", "tier3", "losing")


def check_software_fallback(out: Path) -> dict:
    """What the three.js page does on a CPU rasteriser, untouched: does it stay
    or hand itself to Pixi? Reads the URL it ends up on."""
    out.mkdir(parents=True, exist_ok=True)
    with Lab(scene="calm", mode="soft") as lab:
        lab.hide_software = False
        lab.load(room_path("three"), freeze=False)
        lab.wait("location.search.includes('renderer_fallback')", 30)
        lab.wait("!!window.__worldDrawn", 30)
        got = lab.eval("JSON.stringify({search: location.search,"
                       " canvas: !!document.querySelector('#room canvas'),"
                       " pixi: typeof PIXI !== 'undefined', drawn: !!window.__worldDrawn})")
        result = {"gl": lab.gl, "page": json.loads(got)}
    (out / "software.json").write_text(json.dumps(result, indent=2))
    return result


def _no_forwarded_posts(lab) -> None:
    server = lab.server
    bad = [u for u in server.unexpected if u.startswith("POST")]   # a favicon GET is harmless
    if server.forwarded_posts or bad:
        raise SystemExit(f"REFUSED: the lab leaked a request: posts forwarded "
                         f"{server.forwarded_posts}, unexpected {bad}")


def stop_frames(frames: int, step: int, base: int = FREEZE_FRAME) -> list[int]:
    """Virtual frame numbers a motion run stops at: the settled room, then every
    `step` frames after it."""
    if frames < 1 or step < 1:
        raise SystemExit("motion: --frames and --step must be at least 1")
    return [base + i * step for i in range(frames)]


def emit_frames(script: list | None, base: int = FREEZE_FRAME) -> list:
    """A motion script, [{"at": seconds after the settled frame, "event": {...}}], as
    [virtual frame, event] pairs for the page shim. The page receives each event through
    the same handler as the real stream (`window.__emit`). An event with no
    `occurred_at` gets the lab's fixed "now", and each gets the words Python puts on it
    for the 3D room, as the real stream's do. An item with `calls` instead ([symbol,
    direction, probability, minutes ago], ...) sets the open guesses the next
    `/world/state` answers with; the 3D page asks for it there and then (null)."""
    from world.public import stage_event

    out = []
    for i, item in enumerate(script or []):
        event = scripted_event(i, item)
        out.append([base + round(item["at"] * 30), event and stage_event(event, now=FIXED_NOW)])
    return out


def emit_seconds(script: list) -> list:
    """The same pairs with seconds, for a page on the real clock (`__lab.play`)."""
    return [[item["at"], event] for item, (_, event) in zip(script, emit_frames(script), strict=True)]


def story_script(seed: int, seconds: float, *, events: bool = True) -> list:
    """Random guesses and their verdicts for both coins, some of them close together,
    a few that are never judged, and (`events`) everything else that can happen in
    between: a motion script for a long run on the real clock."""
    import random

    rng, out, open_calls = random.Random(seed), [], {}
    due = {symbol: 4 + 9 * i for i, symbol in enumerate(SYMBOLS)}
    others = [("big_move", 12), ("streak", 14), ("volatility_spike", 8), ("gap_open", 3),
              ("trader_opened", 2), ("trader_closed", 14), ("model_losing_streak", 3),
              ("stream_dropped", 3), ("commentary_spoken", 1)]
    t, more, made = 0.0, 3.0, 0
    while t < seconds:
        t = min([more, *due.values()])
        if t == more:
            more = t + 0.3 + rng.random() * 9
            kind, top = rng.choice(others)
            if events:
                out.append({"at": t, "event": {
                    "event_type": kind, "severity": rng.random() * top,
                    "symbol": None if kind.startswith(("trader", "stream", "model")) else rng.choice(SYMBOLS),
                    "payload": {"direction": "up", "swing_pct": rng.uniform(-2, 2), "profit_pct": 1.0,
                                "text": "A line about the market.", "character": rng.choice(["model", "trader"])}}})
            continue
        symbol = min(due, key=due.get)
        if symbol not in open_calls:                      # the robot guesses
            # Another minute each time: the lab's clock stands still, and a page takes two
            # guesses made at the same moment for one it has already seen.
            made += 1
            open_calls[symbol] = [symbol, rng.choice(["up", "down"]), 0.55, 1 + made % 5]
            due[symbol] = t + rng.uniform(16, 45)
        else:                                             # and is judged, or not
            way = open_calls.pop(symbol)[1]
            due[symbol] = t + rng.uniform(2, 25)
            if rng.random() < 0.85:
                right = rng.random() < 0.5
                move = rng.random() * 0.006 + 1e-4
                out.append({"at": t, "event": {
                    "event_type": "signal_resolved", "symbol": symbol, "severity": move * 1e4,
                    "payload": {"direction": way, "outcome": "win" if right else "loss",
                                "realized_return": move if (way == "up") == right else -move}}})
        out.append({"at": t + 0.2, "calls": [list(c) for c in open_calls.values()]})
    return sorted(out, key=lambda item: item["at"])


def contact_sheet(frames: list[bytes], cols: int = 4, thumb=(480, 240)) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    bar = 22
    rows = -(-len(frames) // cols)
    sheet = Image.new("RGB", (cols * thumb[0], rows * (thumb[1] + bar)), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
    for i, png in enumerate(frames):
        x, y = (i % cols) * thumb[0], (i // cols) * (thumb[1] + bar)
        draw.text((x + 6, y + 3), f"frame {i}", fill=(230, 230, 230), font=font)
        sheet.paste(Image.open(io.BytesIO(png)).convert("RGB").resize(thumb), (x, y + bar))
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    return buf.getvalue()


def run_motion(lab, scene: str, renderers, out: Path, *, frames: int = 8,
               step: int = 6, actor: str | None = None, anim: str | None = None,
               script: list | None = None) -> dict:
    """`frames` virtual-clock frames, `step` apart, for each renderer: single
    PNGs and a contact sheet in OUT/<renderer>/. Frame 0 is the settled room;
    with --actor/--anim the page's `window.__labPlay(actor, anim)` is called
    right after it, so the rest show the animation. Two runs are identical."""
    stops = stop_frames(frames, step)
    lab.server.script = script
    done = {}
    for name in renderers:
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        lab.load(room_path(name), freeze=True, scene=scene,
                 emit=None if script else scene_events(scene), stops=stops,
                 **({"emits": emit_frames(script)} if script else {}))
        shots = []
        for i in range(frames):
            if not lab.wait(f"window.__lab && window.__lab.stopped === {i}", 90):
                raise RuntimeError(f"{name}: the clock never reached stop {i}")
            time.sleep(0.15)
            png = lab.shot()
            if frame_is_blank(png):
                raise SystemExit(f"REFUSED: {name}/{scene} frame {i} is blank.")
            (d / f"frame-{i:02d}.png").write_bytes(png)
            shots.append(png)
            if i == 0 and actor:
                played = lab.eval(f"typeof window.__labPlay === 'function' && "
                                  f"(window.__labPlay({json.dumps(actor)}, "
                                  f"{json.dumps(anim)}), true)")
                if not played:
                    raise SystemExit(f"motion: {name} has no window.__labPlay hook, so "
                                     f"{actor}/{anim} cannot be played. The actor's "
                                     "ticket must expose it.")
            lab.eval("window.__lab.resume && (window.__lab.resume(), true)")
        (d / "sheet.png").write_bytes(contact_sheet(shots))
        done[name] = str(d)
    _no_forwarded_posts(lab)
    return {"frames": frames, "step": step, "stops": stops, "dirs": done, "gl": lab.gl}


# -- process-tree and GPU readings (Linux /proc, amdgpu fdinfo) --


def process_table() -> dict[int, int]:
    """pid -> ppid for every process."""
    table = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                tail = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
                table[int(d)] = int(tail[1])
            except (OSError, IndexError, ValueError):
                pass
    return table


def descendants(root: int, table: dict[int, int]) -> list[int]:
    out, todo = [], [root]
    while todo:
        pid = todo.pop()
        out.append(pid)
        todo += [p for p, pp in table.items() if pp == pid and p not in out]
    return out


def process_kind(cmdline: str) -> str:
    """browser / renderer / gpu / utility / zygote ...: Chrome's own `--type=`."""
    m = re.search(r"--type=([\w-]+)", cmdline)
    if not m:
        return "browser"
    return {"gpu-process": "gpu"}.get(m.group(1), m.group(1))


def tree_ticks_by_kind(pids) -> dict[str, int]:
    out: dict[str, int] = {}
    for pid in pids:
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf8", "ignore")
        except OSError:
            continue
        kind = process_kind(cmd)
        out[kind] = out.get(kind, 0) + tree_ticks([pid])
    return out


def tree_ticks(pids) -> int:
    total = 0
    for pid in pids:
        try:
            tail = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            total += int(tail[11]) + int(tail[12])
        except (OSError, IndexError, ValueError):
            pass
    return total


def tree_pss_kib(pids) -> int:
    total = 0
    for pid in pids:
        try:
            for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1])
        except (OSError, ValueError):
            pass
    return total


def cores_used(ticks_a: int, ticks_b: int, seconds: float, hz: int | None = None) -> float:
    hz = hz or os.sysconf("SC_CLK_TCK")
    return (ticks_b - ticks_a) / hz / max(seconds, 1e-6)


def parse_fdinfo(text: str) -> dict | None:
    """One DRM client's engine time (ns) and memory (KiB), or None for a file
    that is not a GPU one."""
    kv = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
    kv = {k.strip(): v.strip() for k, v in kv.items()}
    if "drm-client-id" not in kv:
        return None
    engine = sum(int(v.split()[0]) for k, v in kv.items()
                 if k.startswith("drm-engine-") and v.split()[0].isdigit())
    mem = sum(int(v.split()[0]) for k, v in kv.items()
              if k in ("drm-memory-vram", "drm-memory-gtt") and v.split()[0].isdigit())
    return {"client": (kv.get("drm-pdev", ""), kv["drm-client-id"]),
            "engine_ns": engine, "mem_kib": mem}


def tree_gpu(pids) -> dict:
    """Engine nanoseconds and memory summed over distinct DRM clients in the
    tree (a client shared by several fds counts once). None when unreadable."""
    seen: dict = {}
    for pid in pids:
        try:
            for fd in os.listdir(f"/proc/{pid}/fdinfo"):
                try:
                    got = parse_fdinfo(Path(f"/proc/{pid}/fdinfo/{fd}").read_text())
                except OSError:
                    continue
                if got:
                    seen[got["client"]] = got
        except OSError:
            pass
    if not seen:
        return {"engine_ns": None, "mem_kib": None}
    return {"engine_ns": sum(g["engine_ns"] for g in seen.values()),
            "mem_kib": sum(g["mem_kib"] for g in seen.values())}


def card_memory_mib() -> dict:
    """Whole-card VRAM and GTT in use (amdgpu sysfs), for context."""
    out = {}
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        for key in ("mem_info_vram_used", "mem_info_gtt_used"):
            try:
                out[f"{card.name}.{key[9:]}"] = int((card / "device" / key).read_text()) // 2**20
            except (OSError, ValueError):
                pass
    return out


def card_busy_percent() -> float | None:
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        try:
            return float((card / "device" / "gpu_busy_percent").read_text())
        except (OSError, ValueError):
            pass
    return None


def contention(own_pid: int) -> list[int]:
    """Other browsers or OBS on the machine: their pids (not ours, never touched)."""
    mine = set(descendants(own_pid, process_table()))
    found = []
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) not in mine:
            try:
                args = Path(f"/proc/{d}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf8", "ignore")
            except OSError:
                continue
            if "remote-debugging-port" in args or re.search(r"(^|/)obs( |$)", args):
                found.append(int(d))
    return found


class Meter:
    """Counters at one instant; `rates(a, b)` turns two of them into numbers."""

    def __init__(self, lab):
        self.lab = lab

    def read(self) -> dict:
        pids = descendants(self.lab.chrome_pid, process_table())
        page = json.loads(self.lab.eval(PAGE_STATS_JS) or "{}")
        return {"t": time.monotonic(), "ticks": tree_ticks(pids), "pss_kib": tree_pss_kib(pids),
                "gpu": tree_gpu(pids), "page": page, "procs": len(pids),
                "kinds": tree_ticks_by_kind(pids)}


def rates(a: dict, b: dict) -> dict:
    dt = max(b["t"] - a["t"], 1e-6)
    ga, gb = a["gpu"]["engine_ns"], b["gpu"]["engine_ns"]
    return {
        "seconds": round(dt, 2),
        "fps": round((b["page"].get("frames", 0) - a["page"].get("frames", 0)) / dt, 2),
        "cores": round(cores_used(a["ticks"], b["ticks"], dt), 3),
        "cores_by_type": {k: round(cores_used(a.get("kinds", {}).get(k, 0), v, dt), 3)
                          for k, v in b.get("kinds", {}).items()},
        "gpu_busy_pct": None if ga is None or gb is None else round((gb - ga) / 1e9 / dt * 100, 1),
        "gpu_mem_mib": None if b["gpu"]["mem_kib"] is None else round(b["gpu"]["mem_kib"] / 1024, 1),
        "pss_mib": round(b["pss_kib"] / 1024, 1),
        "js_heap_mib": round(b["page"].get("heap", 0) / 2**20, 2),
        "frames": b["page"].get("frames", 0),
        "lost": bool(b["page"].get("lost")), "failed": b["page"].get("failed"),
    }


def grade(rows: dict[str, dict]) -> dict[str, str]:
    """GREEN: at most 1.25x Pixi's cores and 28+ fps; AMBER: up to 2x; else RED."""
    base = rows.get("pixi", {}).get("cores")
    out = {}
    for name, r in rows.items():
        if name == "pixi":
            out[name] = "BASELINE"
        elif not base or r["fps"] < 28:
            out[name] = "RED" if r["fps"] < 28 else "UNGRADED"
        else:
            ratio = r["cores"] / base
            out[name] = "GREEN" if ratio <= 1.25 else "AMBER" if ratio <= 2 else "RED"
    return out


def busy_script(actor: str, anims, every: float) -> str:
    """Keeps an actor of the page at it: its `anims` in turn, for ever."""
    return (f"typeof window.__labPlay === 'function' && ((list, n) => {{ "
            f"const next = () => window.__labPlay({json.dumps(actor)}, "
            f"list[n++ % list.length]); next(); "
            f"setInterval(next, {every * 1000:g}); return true; }})"
            f"({json.dumps(list(anims))}, 0)")


def event_script(seed: int = 987654, mean: float = 4.0) -> str:
    """Keeps the page's stream busy: seeded random events of every kind, tier 3 among them,
    about one every `mean` seconds, through the same handler as the real SSE
    (`window.__emit`). Both renderers get the same ones."""
    return ("(() => { let seed = %d; const rnd = () => (seed = (seed * 1664525 + 1013904223) %% 4294967296) / 4294967296;"
            " const types = [['big_move', 12], ['streak', 14], ['volatility_spike', 8], ['signal_resolved', 70],"
            " ['trader_opened', 2], ['trader_closed', 14], ['model_losing_streak', 3], ['gap_open', 3],"
            " ['commentary_spoken', 1]]; let n = 0;"
            " const next = () => setTimeout(() => { const [type, top] = types[Math.floor(rnd() * types.length)],"
            " symbol = /^trader/.test(type) ? null : rnd() < 0.5 ? 'BTCUSDT' : 'ETHUSDT';"
            " window.__emit({ id: 7000 + n++, event_type: type, symbol, severity: rnd() * top,"
            " occurred_at: new Date().toISOString(), payload: { outcome: rnd() < 0.5 ? 'win' : 'loss', direction: 'up',"
            " text: 'Line ' + n + ' about the market.', character: rnd() < 0.5 ? 'model' : 'trader' } }); next(); },"
            " %d + rnd() * %d); next(); return true; })()") % (seed, mean * 500, mean * 1000)


def run_perf(lab, configs, out: Path, *, duration: float = 62,
             warmup: float = 12, runs: int = 3, sleep=time.sleep, scene: str = "calm",
             actor: str | None = None, anims=(), every: float = 4, events: bool = False,
             stories: bool = False) -> dict:
    """Real clock. CONFIGS like ["pixi", "three"], interleaved
    `runs` times (A B C A B C ...), each `warmup` s then `duration` s. With an
    actor its `anims` are played in turn, one every `every` seconds, for the
    whole run: two walks close together are a robot that never stands still.
    `stories` plays the same guesses, verdicts and events to every configuration."""
    gl = lab.gl if getattr(lab, "software", False) else require_hardware_gl(lab.gl)
    other = contention(lab.chrome_pid)
    out.mkdir(parents=True, exist_ok=True)
    meter = Meter(lab)
    script = story_script(33, warmup + duration) if stories else None
    lab.server.script = script
    runs_by: dict[str, list[dict]] = {}
    for _ in range(runs):
        for name in configs:
            lab.load(room_path(name), freeze=False, scene=scene)
            lab.wait("!!window.__worldDrawn", 60)
            if actor and name == "three" and not lab.eval(busy_script(actor, anims, every)):
                raise SystemExit("perf: the page has no window.__labPlay hook")
            if events:
                lab.eval(event_script())
            if script:
                lab.eval(f"window.__lab.play({json.dumps(emit_seconds(script))})")
            sleep(warmup)
            a = meter.read()
            sleep(duration)
            runs_by.setdefault(name, []).append(rates(a, meter.read()))
    rows = {}
    for label, rs in runs_by.items():
        mid = lambda k: sorted(r[k] for r in rs if r[k] is not None)  # noqa: E731
        med = lambda k: (mid(k) or [None])[len(mid(k)) // 2]  # noqa: E731
        rows[label] = {k: med(k) for k in ("fps", "cores", "gpu_busy_pct", "gpu_mem_mib",
                                           "pss_mib", "js_heap_mib")}
        kinds = sorted({k for r in rs for k in r["cores_by_type"]})
        rows[label]["cores_by_type"] = {
            k: sorted(r["cores_by_type"].get(k, 0.0) for r in rs)[len(rs) // 2] for k in kinds}
        rows[label]["runs"] = rs
    _no_forwarded_posts(lab)
    result = {"gl": gl, "software": bool(getattr(lab, "software", False)),
              "scene": scene, "mode_note": "median of runs", "rows": rows,
              "busy": [actor, list(anims), every] if actor else None,
              "grades": grade({k: v for k, v in rows.items() if v["fps"] is not None
                               and v["cores"] is not None}),
              "other_gpu_users": other, "measurement": not other,
              "note": ("a measurement" if not other else "NOT A MEASUREMENT: " + NOT_A_MEASUREMENT),
              "card_memory_mib": card_memory_mib(), "card_busy_pct": card_busy_percent()}
    (out / "perf.json").write_text(json.dumps(result, indent=2, default=str))
    return result


def find_stall(samples: list[dict], patience: int = 3) -> int | None:
    """Index of the sample at which the frame count has stood still for
    `patience` samples in a row, else None."""
    run = 1
    for i in range(1, len(samples)):
        run = run + 1 if samples[i]["frames"] == samples[i - 1]["frames"] else 1
        if run >= patience:
            return i
    return None


# A soak with stories goes through these, one a sample: scene, weather, hour. The scenes are
# there for the market they bring: he sleeps, works and is tense.
SOAK_DAYS = (("calm", "clear", 1.0), ("tier3", "storm:1:0.9", 7.0), ("normal", "rain:0.6:0.3", 13.0),
             ("losing", "snow:0.8:0.4", 18.25), ("bull", "haze:0.9:0.1", 6.75), ("guess", "clear", 22.0),
             ("calm", "snow:1:0.2", 12.0), ("stale", "storm:0.7:0.6", 18.5), ("trader", "haze:0.4:0", 17.75))


def run_soak(lab, renderer: str, scene: str, out: Path, *, duration: float = 3600,
             interval: float = 60, sleep=time.sleep, patience: int = 3,
             stories: bool = False) -> dict:
    """Real clock. A sample every `interval` s, appended and fsynced to
    OUT/soak.jsonl the moment it is taken; OUT/soak.json is the summary, also
    written on Ctrl-C or a stall. Pass: no stall, no context loss, 28+ fps, PSS
    growth under 20 MiB/h after the first 10 min (only judged on 30+ min runs).
    `stories`: guesses, verdicts and events all the time, another scene, weather and hour
    with every sample, and the page's GPU objects in it, which have to stand still too."""
    gl = lab.gl if getattr(lab, "software", False) else require_hardware_gl(lab.gl)
    other = contention(lab.chrome_pid)
    out.mkdir(parents=True, exist_ok=True)
    jsonl = out / "soak.jsonl"
    jsonl.write_text("")
    if stories:
        lab.extra_js += GL_COUNT_JS
        lab.server.script = story_script(77, duration + interval)
    lab.load(room_path(renderer), freeze=False, scene=scene)
    lab.wait("!!window.__worldDrawn", 60)
    if stories:
        lab.eval(f"window.__lab.play({json.dumps(emit_seconds(lab.server.script))})")
    meter = Meter(lab)
    prev = meter.read()
    samples, counts, stalled, interrupted = [], [], None, False
    started = time.monotonic()
    try:
        for i in range(max(1, math.ceil(duration / interval))):
            if stories:
                lab.server.scene, weather, lab.server.hour = SOAK_DAYS[i % len(SOAK_DAYS)]
                lab.server.weather = parse_weather(weather)
                lab.eval("window.__refresh()")
            sleep(interval)
            cur = meter.read()
            row = {"i": i, "elapsed_s": round(time.monotonic() - started, 1), **rates(prev, cur)}
            if stories:
                row |= {"scene": lab.server.scene, "weather": weather, "hour": lab.server.hour,
                        **read_counts(lab)}
            prev = cur
            samples.append(row)
            counts.append({"frames": row["frames"]})
            with open(jsonl, "a") as fh:
                fh.write(json.dumps(row) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            if row["lost"] or row["failed"]:
                break
            stalled = find_stall(counts, patience)
            if stalled is not None:
                break
    except KeyboardInterrupt:
        interrupted = True
    fps = [s["fps"] for s in samples]
    late = [s for s in samples if s["elapsed_s"] >= 600]
    growth = None
    if len(late) >= 2 and late[-1]["elapsed_s"] > late[0]["elapsed_s"]:
        growth = round((late[-1]["pss_mib"] - late[0]["pss_mib"])
                       / ((late[-1]["elapsed_s"] - late[0]["elapsed_s"]) / 3600), 1)
    lost = any(s["lost"] or s["failed"] for s in samples)
    judged = duration >= 1800 and not interrupted
    drifting = drifting_counts(samples) if stories else []
    ok = (stalled is None and not lost and bool(samples) and min(fps) >= 28
          and not drifting and (growth is None or growth < 20))
    _no_forwarded_posts(lab)
    result = {"gl": gl, "renderer": renderer, "scene": scene,
              "samples": len(samples), "interrupted": interrupted,
              "stalled_at_sample": stalled, "context_lost_or_failed": lost,
              "min_fps": min(fps) if fps else None, "pss_growth_mib_per_h": growth,
              "drifting": drifting if stories else "not counted",
              "pass": ok and judged if judged else (False if stalled is not None or lost else None),
              "pass_note": "judged" if judged else "run too short/interrupted to pass or fail",
              "other_gpu_users": other, "measurement": not other,
              "note": ("a measurement" if not other else "NOT A MEASUREMENT: " + NOT_A_MEASUREMENT)}
    (out / "soak.json").write_text(json.dumps(result, indent=2, default=str))
    return result


def slope_per_1000(points) -> float:
    """Least-squares slope of (refreshes, value) pairs, per 1,000 refreshes."""
    if len(points) < 2:
        return 0.0
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    den = sum((x - mx) ** 2 for x, _ in points)
    return sum((x - mx) * (y - my) for x, y in points) / den * 1000 if den else 0.0


COUNT_KEYS = ("geometries", "textures", "programs")


def drifting_counts(samples: list[dict]) -> list[str]:
    """Which counts do not stand still. `geometries` is taken without the trader's own:
    those are allowed to grow, up to three for each body there is (`bodies` if they pass it)."""
    def flat(key):
        return len({s[key] - (s.get("body_geometries", 0) if key == "geometries" else 0)
                    for s in samples}) <= 1

    return [*[k for k in COUNT_KEYS if not flat(k)],
            *["bodies" for s in samples[-1:] if s.get("body_geometries", 0) > s.get("body_most", 0)]]


def fast_soak_verdict(samples: list[dict]) -> dict:
    """Pass: the GPU counts are flat after the first sample (200 refreshes), and the JS
    heap slope over the second half is under 1 MiB per 1,000 refreshes."""
    drifting = drifting_counts(samples)
    half = samples[len(samples) // 2:]
    slope = slope_per_1000([(s["refreshes"], s["heap_mib"]) for s in half])
    return {"pass": bool(samples) and not drifting and slope < 1.0,
            "drifting": drifting, "heap_slope_mib_per_1000": round(slope, 3)}


# What the page keeps on the GPU. The trader's bodies go there one by one, each when he
# first wears it, so `geometries` climbs for as long as there are bodies he has not worn.
# `bodies` says how many of them are his (three.js listens to every geometry it has sent),
# and `most` how many that can ever be: three to a body, and bodies.js lists the bodies.
COUNTS_JS = (
    "(async () => { const w = window.__world3d, stats = w ? w.stats() : {}; let bodies = null;"
    " if (w && w.picture()) { const { SPECS } = await import('/static/world3d/bodies.js'),"
    " made = Object.values(w.picture().movers.trader),"
    " his = new Set(made.flatMap((b) => [...b.shape.children, b.caster].map((o) => o.geometry)));"
    " bodies = { made: made.length, most: 3 * SPECS.length,"
    " sent: [...his].filter((g) => g._listeners && (g._listeners.dispose || []).length).length }; }"
    " return JSON.stringify({ refreshes_done: window.__fastDone || 0, geometries: stats.geometries ?? null,"
    " textures: stats.textures ?? null, bodies, closeUps: (w && w.cuts && w.cuts()?.shown) ?? null, gl: window.__glLive || {} }); })()"
)


def read_counts(lab) -> dict:
    """The page's heap after a collection, and its GPU objects by kind."""
    heap = lab.gc_heap()
    page = json.loads(lab.eval(COUNTS_JS) or "{}")
    live, bodies = page.get("gl", {}), page.get("bodies") or {}
    return {"heap_mib": round(heap / 2**20, 3), "geometries": page.get("geometries"),
            "body_geometries": bodies.get("sent", 0), "body_most": bodies.get("most", 0),
            "bodies_made": bodies.get("made", 0), "textures": page.get("textures"),
            "programs": live.get("program"), "gl_textures": live.get("texture"),
            "gl_buffers": live.get("buffer"), "gl_shaders": live.get("shader"),
            "close_ups": page.get("closeUps")}


def fast_chunk_js(n: int, reactions: int, first_id: int, seed: int) -> str:
    """N back-to-back refreshes of the page's own `refresh`, with REACTIONS events
    spread through them, then the running total is kept in `window.__fastDone`."""
    return ("(async () => { let seed = %d; const rnd = () => (seed = (seed * 1664525 + 1013904223) %% 4294967296) / 4294967296;"
            " const types = [['big_move', 12], ['streak', 14], ['volatility_spike', 8], ['signal_resolved', 70],"
            " ['trader_opened', 2], ['trader_closed', 14], ['model_losing_streak', 3], ['gap_open', 3]];"
            " if (typeof window.__refresh !== 'function') throw new Error('no refresh hook');"
            " for (let k = 0; k < %d; k++) { await window.__refresh();"
            " if (Math.floor((k + 1) * %d / %d) > Math.floor(k * %d / %d)) {"
            " const [type, top] = types[Math.floor(rnd() * types.length)],"
            " symbol = /^trader/.test(type) ? null : rnd() < 0.5 ? 'BTCUSDT' : 'ETHUSDT';"
            " window.__emit({ id: %d + k, event_type: type, symbol, severity: rnd() * top,"
            " occurred_at: new Date().toISOString(), payload: { outcome: rnd() < 0.5 ? 'win' : 'loss',"
            " direction: 'up', text: 'Line about the market.', character: rnd() < 0.5 ? 'model' : 'trader' } }); } }"
            " window.__fastDone = (window.__fastDone || 0) + %d; return true; })()"
            ) % (seed, n, reactions, n, reactions, n, first_id, n)


def run_fast_soak(lab, renderer: str, scenes: list[str], out: Path, *,
                  refreshes: int = 2000, reactions: int = 600, every: int = 200,
                  chunk: int = 20, scene_for=None) -> dict:
    """Fast: REFRESHES calls of the page's `refresh` and REACTIONS events, the
    served fixture changing every chunk (calm, bull, ...), a forced GC and a
    reading of the heap and the GPU object counts every EVERY refreshes."""
    gl = lab.gl if getattr(lab, "software", False) else require_hardware_gl(lab.gl)
    out.mkdir(parents=True, exist_ok=True)
    lab.extra_js = GL_COUNT_JS
    lab.load(room_path(renderer), freeze=False, scene=scenes[0])
    lab.wait("!!window.__worldDrawn", 60)
    done, samples = 0, []
    per_chunk = max(1, round(reactions * chunk / refreshes))
    while done < refreshes:
        lab.server.scene = scenes[(done // chunk) % len(scenes)]
        lab.eval(fast_chunk_js(chunk, per_chunk, 9000 + done, 1234 + done))
        done += chunk
        if done % every == 0:
            samples.append({"refreshes": done, **read_counts(lab)})
    _no_forwarded_posts(lab)
    result = {"gl": gl, "renderer": renderer, "refreshes": done,
              "reactions": per_chunk * (done // chunk), "scenes": scenes,
              "samples": samples, "verdict": fast_soak_verdict(samples)}
    (out / "fastsoak.json").write_text(json.dumps(result, indent=2, default=str))
    return result


# --- command line ------------------------------------------------------------


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["compare", "still", "check", "diff", "motion", "perf", "soak"])
    p.add_argument("target", nargs="*", help="check: case name; diff: DIR_A DIR_B")
    p.add_argument("--scene", default="calm", help="a scene name, or 'all'")
    p.add_argument("--mode", choices=sorted(GPU_FLAGS), default="gpu")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--renderers", default="pixi,three")
    p.add_argument("--root", type=Path, default=None,
                   help="serve another checkout's code (default: this worktree)")
    p.add_argument("--not-a-measurement", action="store_true",
                   help="perf/soak: mark the result unmeasured (GPU shared with others)")
    p.add_argument("--frames", type=int, default=8, help="motion: frames in the strip")
    p.add_argument("--step", type=int, default=6, help="motion: virtual frames between shots")
    p.add_argument("--actor", default=None,
                   help="motion, perf: robot|trader (needs the page hook)")
    p.add_argument("--anim", default=None,
                   help="animation name for --actor; perf: several, with commas between")
    p.add_argument("--script", type=Path, default=None,
                   help="motion: JSON [{at: seconds, event: {...}}], events the page "
                        "receives as if from the stream")
    p.add_argument("--events", action="store_true",
                   help="perf: feed both renderers seeded random events, one every ~4 s")
    p.add_argument("--stories", action="store_true",
                   help="perf: guesses, verdicts and events, the same for every renderer")
    p.add_argument("--every", type=float, default=4,
                   help="perf: seconds between one --anim and the next")
    p.add_argument("--configs", default="pixi,three",
                   help="perf: the renderers, interleaved")
    p.add_argument("--renderer", choices=["pixi", "three"], default="three", help="soak: renderer")
    p.add_argument("--duration", type=float, default=None,
                   help="perf: seconds per run (62); soak: total seconds (3600)")
    p.add_argument("--warmup", type=float, default=12, help="perf: warm-up seconds")
    p.add_argument("--runs", type=int, default=3, help="perf: interleaved repeats")
    p.add_argument("--interval", type=float, default=60, help="soak: seconds between samples")
    p.add_argument("--fps-cap", type=float, default=None,
                   help="perf/soak: hold every page to this many frames a second (OBS gives 30)")
    p.add_argument("--fast", action="store_true",
                   help="soak: 2,000 refreshes and 600 reactions at once, GC and counts every 200")
    p.add_argument("--against", type=Path, default=None,
                   help="still: a PNG to compare with")
    p.add_argument("--weather", type=parse_weather, default=None,
                   help="kind:intensity:wind in place of the scene's own weather")
    p.add_argument("--hour", type=parse_hour, default=None,
                   help="time of day the server sends, 12 or 18:30, in place of the scene's own")
    args = p.parse_args(argv)
    args.out = args.out.resolve()      # before --root changes the directory

    if args.root:
        root = args.root.resolve()
        sys.path.insert(0, str(root))
        os.chdir(root)
    if args.command == "diff":
        a, b = (Path(t).resolve() for t in args.target)
        bad = 0
        for f in sorted(a.glob("*/pixi.png")):
            other = b / f.parent.name / "pixi.png"
            r = pixel_diff(f.read_bytes(), other.read_bytes())
            print(f"{f.parent.name:10s} differing_pixels={r['differing']} {r.get('bbox')}")
            bad += bool(r["differing"])
        return 1 if bad else 0

    import api
    print("serving code from", Path(api.__file__).resolve().parents[1])
    if args.command == "check":
        case = (args.target or ["modblock"])[0]
        if case == "software":
            result = check_software_fallback(args.out)
        elif case == "contextloss":
            result = check_contextloss(args.out)
        elif case == "frame":
            result = check_frame(args.out)
        elif case == "outage":
            result = check_outage(args.out)
        else:
            result = check_failure(case, args.out)
        print(json.dumps(result, indent=2, default=str))
        return 0
    if args.command in ("motion", "perf", "soak"):
        if args.scene not in SCENES:
            raise SystemExit(f"unknown scene {args.scene!r}; one of {sorted(SCENES)}")
        with Lab(scene=args.scene, mode=args.mode) as lab:
            print("renderer:", lab.gl)
            lab.server.weather, lab.server.hour = args.weather, args.hour
            if args.fps_cap:
                lab.extra_js += fps_cap_js(args.fps_cap)
            if args.command == "motion":
                result = run_motion(lab, args.scene, [r for r in args.renderers.split(",") if r],
                                    args.out / args.scene / "motion",
                                    frames=args.frames, step=args.step, actor=args.actor,
                                    anim=args.anim,
                                    script=json.loads(args.script.read_text()) if args.script else None)
            elif args.command == "perf":
                result = run_perf(lab, [c for c in args.configs.split(",") if c],
                                  args.out / "perf", duration=args.duration or 62,
                                  warmup=args.warmup, runs=args.runs, scene=args.scene,
                                  actor=args.actor, every=args.every, events=args.events,
                                  stories=args.stories,
                                  anims=(args.anim or "idle").split(","))
            elif args.fast:
                result = run_fast_soak(
                    lab, args.renderer,
                    [n for n in FAST_SCENES if n in SCENES] if args.scene == "all"
                    else [args.scene], args.out / "soak")
            else:
                result = run_soak(lab, args.renderer, args.scene, args.out / "soak",
                                  duration=args.duration or 3600, interval=args.interval,
                                  stories=args.stories)
            if args.not_a_measurement and "measurement" in result:
                result["measurement"] = False
                result["note"] = "NOT A MEASUREMENT: " + NOT_A_MEASUREMENT
                (args.out / args.command / f"{args.command}.json").write_text(
                    json.dumps(result, indent=2, default=str))
            print(json.dumps(result, indent=2, default=str))
        return 0
    if args.command == "still":
        against = args.against and args.against.resolve()
        with Lab(mode=args.mode) as lab:
            print(json.dumps(run_still(lab, args.out, against), indent=2, default=str))
        return 0
    scenes = list(DEFAULT_SCENES) if args.scene == "all" else [args.scene]
    for s in scenes:
        if s not in SCENES:
            raise SystemExit(f"unknown scene {s!r}; one of {sorted(SCENES)}")
    renderers = [r for r in args.renderers.split(",") if r]
    with Lab(mode=args.mode) as lab:
        print("renderer:", lab.gl)
        lab.server.weather, lab.server.hour = args.weather, args.hour
        for s in scenes:
            compare_frame(lab, s, renderers, args.out / s)
            print("wrote", args.out / s)
        if lab.server.unexpected:
            print("UNEXPECTED requests:", lab.server.unexpected)
        print("heartbeats recorded, never forwarded:", len(lab.server.heartbeats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
