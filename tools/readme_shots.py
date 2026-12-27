#!/usr/bin/env python3
"""Offline screenshots for the README, from example data. One command, every picture.

    room-3d      the 3D room (three.js), the whole view
    room-3d-day  the same room in four moments, on one sheet
    room-painted the painted room (PixiJS), today's default, on the same facts
    charts       /charts
    robot-faces  the robot's nine faces, close up, on one sheet

The rooms are photographed with the room lab (tools/room_lab.py): its server,
its fixed clock, and scenes of its kind (`SCENES` here), so two runs give the
same picture. It needs a hardware GPU and refuses to draw without one. The
other pages run on the real app on a throwaway local port, with every storage
read replaced by a seeded fake. The numbers in the pictures are synthetic: a
seeded random walk and made-up events. Caption them "example data".

Nothing here can reach a database or the network:

* DATABASE_URL is removed from the environment, never set;
* core.db.pool.get_pool, ConnectionPool and psycopg.connect are replaced with
  functions that raise, before the app is imported;
* the scheduler, the Binance ingester and CSV snapshots are switched off;
* the server binds 127.0.0.1:8765, not the stack's port 8000.

    poetry run python tools/readme_shots.py [--only room-3d charts] [--out docs/images]
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import random
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
SEED = 20261101
BARS = 250
SYMBOLS = {
    "BTCUSDT": 97_412.0,
    "ETHUSDT": 3_421.5,
}  # where each walk ends, as in the rooms
SIGNAL_P_MIN = 0.52

# name, path, viewport, seconds to wait after the page reports it has drawn
PAGES = [
    ("charts", "/charts?interval=1m", (1280, 800), 3.0),
]
WIDTH = 1280
WEBP_QUALITY = 80
MAX_BYTES = 400 * 1024


def _event(i, minutes_ago, kind, severity, symbol, **payload) -> dict:
    from tools.room_lab import _ev

    return _ev(i, minutes_ago, kind, severity, payload, symbol=symbol)


def room_scenes() -> dict[str, dict]:
    """The README's scenes, in the shape of the room lab's own. Chart, events, trades
    and the day's numbers agree: `moves` bends the candles to what the events say."""
    btc, eth = "BTCUSDT", "ETHUSDT"
    evening = [
        _event(1, 600, "stream_started", 1.0, None),
        _event(
            2,
            350,
            "trader_opened",
            1.0,
            None,
            trade_id=6,
            pair="ETH/USDT",
            open_rate=3404.0,
        ),
        _event(
            3,
            340,
            "trader_opened",
            1.0,
            None,
            trade_id=7,
            pair="BTC/USDT",
            open_rate=97800.0,
        ),
        _event(
            4,
            290,
            "trader_closed",
            1.2,
            None,
            trade_id=6,
            pair="ETH/USDT",
            profit_pct=0.46,
        ),
        _event(5, 130, "volume_anomaly", 4.0, eth, volume_zscore=4.8),
        _event(
            6,
            95,
            "signal_resolved",
            9.0,
            eth,
            direction="down",
            outcome="loss",
            realized_return=0.0009,
        ),
        _event(
            7,
            71,
            "trader_opened",
            1.0,
            None,
            trade_id=8,
            pair="ETH/USDT",
            open_rate=3412.0,
        ),
        _event(
            8,
            44,
            "signal_resolved",
            9.0,
            btc,
            direction="up",
            outcome="win",
            realized_return=0.0012,
        ),
        _event(9, 21, "big_move", 5.0, btc, **{"return": 0.0021}, sigmas=5.4),
        _event(10, 13, "streak", 7.0, eth, direction="up", bars=9),
    ]
    market = dict(
        fear=(52, "Neutral", 6),
        swing={btc: 1.0, eth: 1.0},
        change={btc: 0.4, eth: -0.3},
        wipe={"binance": (12_000.0, 8_000.0), "okx": (3_000.0, 2_000.0)},
    )
    usual = dict(
        events=evening,
        wins=49,
        resolved=100,
        calls=((btc, "up", 0.55, 9), (eth, "down", 0.56, 2)),
        moves={
            btc: ((59, 44, 0.23), (23, 20, 0.21)),
            eth: ((110, 95, 0.075), (22, 13, 0.18)),
        },
        market=market,
    )
    drop = _event(20, 2, "big_move", 13.9, btc, **{"return": -0.05}, sigmas=13.9)
    return {
        "readme-usual": usual,
        "readme-new-guess": dict(usual, calls=((eth, "down", 0.56, 2),)),
        "readme-drop": dict(
            usual,
            events=[*evening, drop],
            emit=[drop],
            prices={btc: 92640.0, eth: 3318.0},
            calls=((btc, "up", 0.55, 6),),
            moves={
                btc: ((59, 44, 0.23), (5, 2, -5.0)),
                eth: ((110, 95, 0.075), (5, 2, -3.1)),
            },
            market=dict(
                fear=(24, "Extreme Fear", 3),
                before=41,
                swing={btc: 2.6, eth: 1.9},
                change={btc: -5.3, eth: -3.4},
                wipe={"binance": (2_400_000.0, 90_000.0), "okx": (800_000.0, 20_000.0)},
            ),
        ),
        "readme-judged": dict(
            usual,
            calls=((btc, "up", 0.55, 15),),
            moves={
                btc: ((59, 44, 0.23), (15, 0, 0.4)),
                eth: ((110, 95, 0.075), (22, 13, 0.18)),
            },
        ),
    }


# Things that happen while the room is watched, in seconds after it has settled.
NEW_GUESS = [
    {"at": 1, "calls": [["BTCUSDT", "up", 0.55, 0], ["ETHUSDT", "down", 0.56, 2]]},
    # A line of the director's own (stream/director/phrases.py, "streak").
    {
        "at": 14,
        "event": {
            "event_type": "commentary_spoken",
            "symbol": None,
            "payload": {
                "character": "optimist",
                "text": "Ethereum has gone up 9 times in a row!",
            },
        },
    },
]
JUDGED = [
    {
        "at": 17,
        "event": {
            "event_type": "signal_resolved",
            "severity": 28.0,
            "payload": {"direction": "up", "outcome": "win", "realized_return": 0.0028},
        },
    },
    {"at": 17.2, "calls": []},
]
# scene, hour, weather, script, seconds to wait, close-ups on
WIDE = ("readme-new-guess", 19.3, "haze:0.4:0.2", NEW_GUESS, 16.5, False)
MOMENTS = [
    ("readme-usual", 13.0, "clear:0.2:0.1", None, 5, False),
    ("readme-usual", 22.0, "rain:0.8:0.3", None, 5, False),
    ("readme-drop", 7.0, "storm:0.9:0.7", None, 5, False),
    ("readme-judged", 21.5, "clear:0.3:0", JUDGED, 24, True),
]
ROOMS = ("room-3d", "room-3d-day", "room-painted", "robot-faces")


def _moment(
    lab, renderer: str, scene, hour, weather, script, seconds, closeups
) -> bytes:
    """The room `seconds` after it has settled, on the lab's fixed clock."""
    from tools import room_lab

    lab.server.hour, lab.server.weather = hour, room_lab.parse_weather(weather)
    lab.server.script = script
    lab.load(
        room_lab.room_path(renderer) + f"&closeups={'on' if closeups else 'off'}",
        freeze=True,
        scene=scene,
        emit=room_lab.scene_events(scene),
        stops=[room_lab.FREEZE_FRAME + round(seconds * 30)],
        emits=room_lab.emit_frames(script),
    )
    if not lab.wait("window.__lab && window.__lab.frozen === true", 120):
        raise RuntimeError(f"{renderer}/{scene} never reached second {seconds}")
    drawn = lab.eval("new URLSearchParams(location.search).get('renderer')")
    if drawn != renderer:
        raise SystemExit(f"REFUSED: {scene} fell back to {drawn}; nothing written")
    time.sleep(0.4)
    return lab.shot()


def sheet(pngs: list[bytes], gutter: int = 8):
    """Four pictures of the 3D room, two by two, each at the size it is really drawn
    (960x480; the page shows every pixel as a 2x2 square), so nothing is smeared."""
    from PIL import Image

    out = Image.new("RGB", (1920 + gutter, 960 + gutter), (10, 12, 18))
    for i, png in enumerate(pngs):
        small = (
            Image.open(io.BytesIO(png)).convert("RGB").resize((960, 480), Image.NEAREST)
        )
        out.paste(small, (i % 2 * (960 + gutter), i // 2 * (480 + gutter)))
    return out


# the robot's nine faces: (name on the sheet, face, a mood that wears it). The moods are
# the page's own (FACE_OF in robot_faces.js); the name is what a newcomer would say.
FACES = [
    ("content", "content", "calm"),
    ("happy", "happy", "elated"),
    ("focused", "focused", "focused"),
    ("thinking", "thinking", "weighing"),
    ("surprised", "surprised", "surprised"),
    ("worried", "worried", "anxious"),
    ("alarmed", "alarmed", "alarmed"),
    ("sad", "sad", "dejected"),
    ("asleep", "asleep", "idle"),
]
# the head and shoulders in the `btc` close-up, in the 960x480 the room is drawn at
FACE_CROP = (237, 146, 432, 290)
# the slumped head leaves a strip of the log panel's text at the left;
# slide its crop past it
FACE_SHIFT = {"sad": 6}
FACE_SCALE = 2
FACE_GUTTER = 8
LABEL_H = 34
# Holds the cut on the close-up and the robot on its feet, arms down, so no hand is in
# front of the glass; the trader and the live feed stand still.
_FREEZE_JS = """(()=>{const w=window.__world3d,p=w.picture(),c=w.cuts(),t=w.trader();
const l=w.live(),r=w.robot();
t.tick=()=>{};l.tick=()=>{};l.feel=()=>{};let cur='wide';
const T=window.__T={view:'wide'};
Object.defineProperty(c,'view',{get:()=>cur});
c.tick=()=>{if(cur!==T.view){if(cur!=='wide')cur='wide';
else{p.cue(T.view,[]);if(p.canCut(T.view))cur=T.view;}}return cur;};
T.go=(o)=>{if(o.view)T.view=o.view;if(o.pose)p.show('trader',o.pose);
 if(o.mood)r.mood(o.mood);if(o.hold)r.hold(o.hold);return 'ok';};return 1;})()"""


def _face_shots(lab) -> list[bytes]:
    """One picture of the `btc` close-up per face, same room, same light, same crop."""
    import json

    from tools import room_lab

    scene, hour, weather = "readme-usual", 13.0, "clear:0.2:0.1"
    lab.server.script, lab.server.hour = None, hour
    lab.server.weather = room_lab.parse_weather(weather)
    stops = [480] + [600 + 90 * i for i in range(len(FACES))]
    lab.load(
        room_lab.room_path("three") + "&closeups=on",
        freeze=True,
        scene=scene,
        stops=stops,
    )
    shots = []
    for i in range(len(stops)):
        if not lab.wait(f"window.__lab && window.__lab.stopped === {i}", 120):
            raise RuntimeError(f"the room never reached stop {i}")
        time.sleep(0.15)
        if i == 0:
            lab.eval(_FREEZE_JS)
        else:
            shots.append(lab.shot())
            shown = lab.eval(
                "JSON.stringify([window.__T.view, window.__world3d.robot().face])"
            )
            if json.loads(shown) != ["btc", FACES[i - 1][2]]:
                name = FACES[i - 1][0]
                raise SystemExit(f"REFUSED: {name} was not on screen: {shown}")
        if i < len(FACES):
            _name, _face, mood = FACES[i]
            go = {"mood": mood, "hold": "stand"}
            if i == 0:
                go |= {"view": "btc", "pose": "watching"}
            lab.eval("window.__T.go(%s)" % json.dumps(go))
        lab.eval("window.__lab.resume(), true")
    return shots


def faces_sheet(pngs: list[bytes]):
    """The nine close-ups, three by three, a name under each. Every picture is cut from
    the 960x480 the room is drawn at and scaled by a whole number."""
    from PIL import Image, ImageDraw, ImageFont

    x0, y0, x1, y1 = FACE_CROP
    w, h = (x1 - x0) * FACE_SCALE, (y1 - y0) * FACE_SCALE
    font = ImageFont.load_default(size=22)
    out = Image.new(
        "RGB",
        (3 * w + 4 * FACE_GUTTER, 3 * (h + LABEL_H) + 4 * FACE_GUTTER),
        (10, 12, 18),
    )
    draw = ImageDraw.Draw(out)
    for i, png in enumerate(pngs):
        dx = FACE_SHIFT.get(FACES[i][0], 0)
        tile = (
            Image.open(io.BytesIO(png))
            .convert("RGB")
            .resize((960, 480), Image.NEAREST)
            .crop((x0 + dx, y0, x1 + dx, y1))
            .resize((w, h), Image.NEAREST)
        )
        x = FACE_GUTTER + i % 3 * (w + FACE_GUTTER)
        y = FACE_GUTTER + i // 3 * (h + LABEL_H + FACE_GUTTER)
        out.paste(tile, (x, y))
        draw.text((x + 6, y + h + 5), FACES[i][0], fill=(235, 238, 245), font=font)
    return out


def _take_rooms(names, out: Path) -> None:
    from PIL import Image

    from tools import room_lab

    room_lab.SCENES.update(room_scenes())
    with room_lab.Lab() as lab:
        for name in names:
            if name == "room-painted":
                png = _moment(lab, "pixi", *WIDE)
                _report(_to_webp(png, out / f"{name}.webp"))
                continue
            if name == "robot-faces":
                img = faces_sheet(_face_shots(lab))
            elif name == "room-3d":
                img = Image.open(io.BytesIO(_moment(lab, "three", *WIDE))).convert(
                    "RGB"
                )
            else:
                img = sheet([_moment(lab, "three", *m) for m in MOMENTS])
            path = out / f"{name}.webp"
            path.parent.mkdir(parents=True, exist_ok=True)
            img.save(path, "WEBP", lossless=True, quality=100, method=6)
            _report(path)


def _report(path: Path) -> None:
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise SystemExit(f"{path.name} is {size} bytes; over the cap")
    print("wrote", path, size, "bytes")


def _refuse_database() -> None:
    """Make a database connection impossible, before anything can try one."""
    for name in ("DATABASE_URL", "MDP_TEST_DATABASE_URL"):
        os.environ.pop(name, None)
    os.environ["SCHEDULER_ENABLED"] = "0"
    os.environ["WS_INGEST_ENABLED"] = "0"
    os.environ["CSV_WRITE_ENABLED"] = "0"
    os.environ["POSTGRES_WRITE_ENABLED"] = "0"

    import psycopg

    import core.db.pool as db

    def refuse(*_args, **_kwargs):
        raise RuntimeError("readme_shots: database access is refused")

    db.get_pool = refuse
    db.ConnectionPool = refuse
    db.connect_read_only = refuse
    psycopg.connect = refuse


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(second=0, microsecond=0)


def make_bars(end: float, rng: random.Random) -> list[dict]:
    """A seeded random walk of 1m bars ending at the current minute and at `end`."""
    t0 = _now() - timedelta(minutes=BARS - 1)
    price, out = 1.0, []
    for i in range(BARS):
        open_ = price
        close = open_ * (1 + rng.gauss(0.00002, 0.0006))
        high = max(open_, close) * (1 + abs(rng.gauss(0, 0.0003)))
        low = min(open_, close) * (1 - abs(rng.gauss(0, 0.0003)))
        out.append(
            {
                "timestamp": (t0 + timedelta(minutes=i)).isoformat(),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": round(rng.uniform(5, 60), 3),
            }
        )
        price = close
    for bar in out:
        for key in ("open", "high", "low", "close"):
            bar[key] = round(bar[key] * end / price, 2)
    return out


def make_signals(bars: list[dict], rng: random.Random) -> list[dict]:
    """Model calls every ~12 bars, resolved 15 bars later, newest first."""
    out = []
    for i in range(5, BARS - 1, 12):
        up = rng.random() < 0.5
        p = round(rng.uniform(SIGNAL_P_MIN, 0.9), 4)
        resolved = i + 15 < BARS
        outcome = None
        if resolved:
            went_up = bars[i + 15]["close"] > bars[i]["close"]
            outcome = "win" if went_up == up else "loss"
        out.append(
            {
                "signal_timestamp": bars[i]["timestamp"],
                "model_version": "example",
                "horizon_bars": 15,
                "direction": "up" if up else "down",
                "probability": p,
                "resolved_at": bars[i + 15]["timestamp"] if resolved else None,
                "outcome": outcome,
            }
        )
    return list(reversed(out))


def make_events(rng: random.Random) -> list[dict]:
    """Made-up world events, newest first, in the shape get_world_events gives."""
    now = _now()
    kinds = ["big_move", "volatility_spike", "streak", "signal_resolved"]
    rows = []
    for n in range(120):
        when = now - timedelta(minutes=2 + 3 * n)
        kind = rng.choices(kinds, weights=[3, 2, 2, 5])[0]
        symbol = rng.choice(list(SYMBOLS))
        payload: dict = {}
        severity = round(rng.uniform(2.0, 4.0), 2)
        if kind == "big_move":
            payload = {"return": round(rng.gauss(0, 0.004), 5), "sigmas": severity}
        elif kind == "streak":
            payload = {
                "bars": rng.randint(4, 8),
                "direction": rng.choice(["up", "down"]),
            }
        elif kind == "signal_resolved":
            win = rng.random() < 0.46
            p = round(rng.uniform(SIGNAL_P_MIN, 0.9), 3)
            severity = round(abs(p - 0.5) * 2 * (1 if win else 2), 3)
            payload = {
                "outcome": "win" if win else "loss",
                "direction": rng.choice(["up", "down"]),
                "probability": p,
                "realized_return": round(
                    abs(rng.gauss(0, 0.0008)) * (1 if win else -1), 5
                ),
            }
        rows.append(
            {
                "id": 1000 - n,
                "occurred_at": when.isoformat(),
                "event_type": kind,
                "symbol": symbol,
                "severity": severity,
                "payload": payload,
            }
        )
    return rows


def _install_fakes() -> None:
    """Replace every storage name the routers imported, then the ledger check."""
    import api.main
    import api.routers.charts as charts
    import api.routers.ops as ops
    import api.routers.sse as sse
    import api.routers.stored as stored
    import api.routers.world as world

    rng = random.Random(SEED)
    bars = {s: make_bars(end, rng) for s, end in SYMBOLS.items()}
    signals = {s: make_signals(bars[s], rng) for s in SYMBOLS}
    events = make_events(rng)

    def get_price_bars(symbol, interval="1m", limit=100):
        return bars.get(symbol.upper(), [])[-limit:]

    def get_signals(symbol, interval="1m", limit=50):
        return signals.get(symbol.upper(), [])[:limit]

    def get_signal_accuracy(symbol, interval="1m", window=50):
        done = [x for x in get_signals(symbol, interval, 500) if x["outcome"]]
        wins = sum(x["outcome"] == "win" for x in done[:window])
        n = min(len(done), window)
        return {
            "symbol": symbol.upper(),
            "interval": interval,
            "window": window,
            "resolved": n,
            "wins": wins,
            "losses": n - wins,
            "hit_rate": wins / n if n else None,
            "current_streak": 1,
            "streak_outcome": done[0]["outcome"] if done else None,
        }

    def get_model_accuracy(symbols, interval="1m", window=50):
        recent = [e for e in events if e["event_type"] == "signal_resolved"][:window]
        wins = sum(e["payload"]["outcome"] == "win" for e in recent)
        return {
            "window": window,
            "resolved": len(recent),
            "wins": wins,
            "losses": len(recent) - wins,
            "hit_rate": wins / len(recent),
            "per_symbol": {},
        }

    def get_world_events(limit=50, event_type=None, symbol=None, since=None):
        rows = [
            e
            for e in events
            if (event_type is None or e["event_type"] == event_type)
            and (symbol is None or e["symbol"] == symbol.upper())
        ]
        return rows[:limit]

    def get_latest_closes(symbols):
        return [
            {
                "symbol": s,
                "timestamp": bars[s][-1]["timestamp"],
                "close": bars[s][-1]["close"],
            }
            for s in symbols
            if s in bars
        ]

    for mod in (world, stored, sse):
        for name, fn in (
            ("get_price_bars", get_price_bars),
            ("get_world_events", get_world_events),
            ("get_model_accuracy", get_model_accuracy),
            ("get_signals", get_signals),
            ("get_signal_accuracy", get_signal_accuracy),
        ):
            if hasattr(mod, name):
                setattr(mod, name, fn)
    charts.get_latest_closes = get_latest_closes
    ops.get_now_playing = lambda: None
    api.main._run_ledger_check = lambda: None


def _to_webp(png: bytes, out: Path) -> Path:
    from PIL import Image

    img = Image.open(io.BytesIO(png)).convert("RGB")
    if img.width > WIDTH:
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "WEBP", quality=WEBP_QUALITY, method=6)
    return out


def _capture(session, path: str, viewport: tuple[int, int], settle: float) -> bytes:
    from tools.shoot import _READY_JS, frame_is_blank

    session.cmd("Page.enable")
    session.cmd(
        "Emulation.setDeviceMetricsOverride",
        width=viewport[0],
        height=viewport[1],
        deviceScaleFactor=1,
        mobile=False,
    )
    session.cmd("Page.navigate", url=BASE + path)
    for _ in range(120):
        time.sleep(0.25)
        value = (
            session.cmd("Runtime.evaluate", expression=_READY_JS, returnByValue=True)
            .get("result", {})
            .get("value")
        )
        if value in ("drawn", "canvas"):
            break
    else:
        raise RuntimeError(f"{path} never reported a drawn frame")
    time.sleep(settle)
    png = base64.b64decode(session.cmd("Page.captureScreenshot", format="png")["data"])
    if frame_is_blank(png):
        raise SystemExit(f"REFUSED: the capture of {path} is blank; nothing written")
    return png


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    names = [*ROOMS, *(page[0] for page in PAGES)]
    parser.add_argument(
        "--only",
        nargs="*",
        choices=names,
        default=names,
        help="the pictures to take; default: all",
    )
    args = parser.parse_args()

    _refuse_database()
    rooms = [name for name in ROOMS if name in args.only]
    if rooms:
        _take_rooms(rooms, args.out)
    pages = [page for page in PAGES if page[0] in args.only]
    if pages:
        _take_pages(pages, args.out)
    return 0


def _take_pages(pages, out: Path) -> None:
    _install_fakes()

    import uvicorn

    from api.main import app
    from tools.shoot import _Session

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    else:
        raise SystemExit("the local server did not start")

    profile = Path(tempfile.mkdtemp(prefix="readme-shots-chrome-"))
    session = _Session(9333, profile)
    try:
        for name, path, viewport, settle in pages:
            png = _capture(session, path, viewport, settle)
            _report(_to_webp(png, out / f"{name}.webp"))
    finally:
        session.close()
        shutil.rmtree(profile, ignore_errors=True)
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
