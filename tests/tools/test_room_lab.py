"""The room lab's guarantees that need no Chrome: it never writes, it names
what it does not know, its worlds are the real endpoint's shape, and it refuses
software GL. The browser half is exercised every time the lab is run."""

import io
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.world_node import NODE, needs_node
from tools import room_lab


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    server = room_lab.LabServer("calm")
    yield server
    server.close()


def _png(rgb, size=(1920, 960)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, rgb).save(buf, "PNG")
    return buf.getvalue()


def test_a_heartbeat_post_is_recorded_and_never_forwarded(lab):
    def boom(*a, **k):
        raise AssertionError("a POST reached the app")

    lab._client.request = boom       # the only road to the app
    lab._client.get = boom
    req = urllib.request.Request(
        lab.base + "/world/heartbeat", method="POST",
        data=json.dumps({"page": "world", "frames": 7, "renderer": "three"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as answer:
        assert answer.status == 200
    assert lab.heartbeats == [{"page": "world", "frames": 7, "renderer": "three"}]
    assert lab.unexpected == []


def test_any_other_post_is_refused_and_listed(lab):
    req = urllib.request.Request(lab.base + "/world/events", method="POST", data=b"{}")
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req)
    assert err.value.code == 404
    assert lab.unexpected == ["POST /world/events"]


def test_an_unknown_get_is_a_404_and_listed(lab):
    status, _, _ = lab.respond("GET", "/health")
    assert status == 404 and lab.unexpected == ["GET /health"]


def test_the_lab_never_sits_on_the_live_port(lab):
    assert lab.port != 8000


def test_the_world_page_is_served_from_the_app_without_a_lifespan(lab):
    status, ctype, body = lab.respond("GET", "/world?renderer=pixi")
    assert status == 200 and "text/html" in ctype and b"pixi" in body


def _shape(value):
    """Key structure, ignoring values; lists by their first element."""
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return type(value).__name__ if value is not None else "none"


def _real_state(events, accuracy):
    from api.main import app

    with patch("api.routers.world.get_world_events", return_value=events), \
            patch("api.routers.world.get_model_accuracy", return_value=accuracy), \
            patch("api.routers.world.get_price_bars", return_value=[{"close": 1.0}]):
        return TestClient(app).get("/world/state?room=1").json()["data"]


LIVE_SCENES = [n for n, s in room_lab.SCENES.items() if not s.get("state_404")]


@pytest.mark.parametrize("name", LIVE_SCENES)
def test_a_scene_carries_every_key_the_real_endpoint_answers(name):
    spec = room_lab.SCENES[name]
    ours = room_lab.scene_state(name)
    real = _real_state(spec["events"], room_lab._accuracy(spec["wins"]))
    assert set(ours) == set(real)
    assert set(ours["model"]) == set(real["model"])
    assert set(ours["stream"]) == set(real["stream"])
    assert set(ours["history"]) == set(real["history"])
    assert set(ours["prices"]) and set(real["prices"])
    assert _shape(ours["model"]["accuracy"]) == _shape(real["model"]["accuracy"])
    if real["recent"]:
        assert set(ours["recent"][0]) == set(real["recent"][0])


def test_scene_rooms_cover_every_sky_time_and_call_and_calm_is_the_night_reference():
    seen = {"kind": set(), "phase": set(), "call": set()}
    for name in LIVE_SCENES:
        room = room_lab.scene_state(name)["room"]
        seen["kind"].add(room["weather"]["kind"])
        seen["phase"].add(room["time"]["phase"])
        call = room["facts"]["calls"].get("BTCUSDT")
        seen["call"].add(call["direction"] if call else None)
    assert seen["kind"] == {"clear", "haze", "rain", "snow", "storm"}
    assert seen["phase"] == {"night", "dawn", "day", "dusk"}
    assert seen["call"] == {"up", "down", None}
    calm = room_lab.scene_state("calm")["room"]
    assert calm["time"]["phase"] == "night" and calm["weather"]["kind"] == "haze"
    assert room_lab.scene_state("calm")["room"] == calm       # repeatable


def test_the_lab_gives_the_room_only_to_who_asks_like_the_real_endpoint():
    """Else a page that forgot to ask would look fine here and be dark on air."""
    server = room_lab.LabServer("calm")
    try:
        def keys(path):
            return set(json.loads(server.respond("GET", path)[2])["data"])
        assert keys("/world/state?room=1") - keys("/world/state") == {"room"}
        assert "room" in keys("/world/state?room=1&lab_t=2.00")
    finally:
        server.close()


def test_the_hour_option_sets_the_page_and_the_state_alike():
    server = room_lab.LabServer("calm")
    try:
        def told():
            page = server.respond("GET", "/world?renderer=three")[2].decode()
            opens = json.loads(re.search(
                r'id="world-config"[^>]*>(.*?)</script>', page, re.S)[1])["time"]
            state = json.loads(server.respond("GET", "/world/state?room=1")[2])
            return opens, state["data"]["room"]["time"]
        assert told()[0] == told()[1] and told()[0]["phase"] == "night"
        server.hour = room_lab.parse_hour("18:30")
        assert told()[0] == told()[1] and told()[0]["hour"] == 18.5
    finally:
        server.close()
    assert "WORLD_TIME_OVERRIDE" not in os.environ
    assert room_lab.parse_hour("6.25") == 6.25
    for bad in ("25", "noon", "-1"):
        with pytest.raises(SystemExit):
            room_lab.parse_hour(bad)


def test_the_named_states_all_exist_and_mean_what_they_say():
    for name in ("calm", "tier3", "losing", "dormant", "stale", "empty"):
        assert name in room_lab.SCENES
    assert room_lab.scene_state("empty") is None
    assert room_lab.scene_state("dormant")["trader"] is None
    assert room_lab.scene_state("calm")["trader"]["open_trades"] == 0
    assert room_lab.scene_state("trader")["trader"]["open_trades"] == 1
    losing = room_lab.scene_state("losing")
    assert losing["model"]["accuracy"]["hit_rate"] < 0.4
    assert losing["model"]["streak_outcome"] == "loss"
    tier3 = room_lab.scene_state("tier3")
    assert tier3["symbols"]["BTCUSDT"]["tier"] == 3


def test_bars_are_relative_to_the_fixed_instant_and_stale_ones_are_old():
    from datetime import datetime

    def newest(name):
        bar = room_lab.scene_bars(name, "BTCUSDT")[-1]
        then = datetime.fromisoformat(bar["timestamp"])
        return (room_lab.FIXED_NOW - then).total_seconds()

    assert newest("calm") == 0
    assert newest("stale") == 600
    assert room_lab.scene_bars("empty", "BTCUSDT") is None
    again = room_lab.scene_bars("calm", "BTCUSDT")
    assert room_lab.scene_bars("calm", "BTCUSDT") == again


def test_moves_bend_the_candles_and_end_them_at_the_price(monkeypatch):
    spec = dict(room_lab.SCENES["calm"],
                prices={"BTCUSDT": 92_640.0, "ETHUSDT": 3_318.0},
                moves={"BTCUSDT": ((5, 2, -5.0),)})
    monkeypatch.setitem(room_lab.SCENES, "bent", spec)
    straight = [b["close"] for b in room_lab.scene_bars("calm", "BTCUSDT")]
    bars = room_lab.scene_bars("bent", "BTCUSDT")
    closes = [b["close"] for b in bars]
    assert closes[-1] == 92_640.0
    assert room_lab.scene_bars("bent", "ETHUSDT")[-1]["close"] == 3_318.0
    fell = (closes[-3] / closes[-6]) / (straight[-3] / straight[-6]) - 1
    assert abs(fell + 0.05) < 1e-6           # from 5 to 2 minutes before the end
    before = closes[0] / closes[-6] - straight[0] / straight[-6]
    assert abs(before) < 1e-6
    for before, bar in zip([None, *bars], bars):
        assert bar["low"] <= min(bar["open"], bar["close"])
        assert bar["high"] >= max(bar["open"], bar["close"])
        assert before is None or bar["open"] == before["close"]


def test_scenes_are_repeatable():
    assert room_lab.scene_state("losing") == room_lab.scene_state("losing")


def test_the_side_by_side_is_1920_wide_labelled_and_stacked_in_order():
    red, blue = _png((200, 0, 0)), _png((0, 0, 200))
    side = Image.open(io.BytesIO(room_lab.compose_side(red, blue)))
    assert side.width == 1920 and side.height == 960 * 2 + 72
    assert side.getpixel((900, 36 + 100)) == (200, 0, 0)          # pixi on top
    assert side.getpixel((900, 36 + 960 + 36 + 100)) == (0, 0, 200)
    label_bar = side.crop((0, 0, 1920, 36)).getcolors(10000)
    assert len(label_bar) > 1                                       # text was drawn


def test_pixel_diff_sees_one_pixel():
    a = Image.new("RGB", (64, 64), (5, 5, 5))
    b = a.copy()
    b.putpixel((3, 4), (6, 5, 5))
    def enc(im):
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    assert room_lab.pixel_diff(enc(a), enc(a))["differing"] == 0
    assert room_lab.pixel_diff(enc(a), enc(b))["differing"] == 1


@pytest.mark.parametrize("name", [
    "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)))",
    "llvmpipe (LLVM 15.0.7, 256 bits)", "Microsoft Basic Render Driver", None, "",
])
def test_software_or_missing_webgl_is_refused(name):
    with pytest.raises(SystemExit):
        room_lab.require_hardware_gl(name)


def test_a_hardware_renderer_is_accepted():
    name = "ANGLE (AMD, AMD Radeon RX 7800 XT (radeonsi, navi32), OpenGL 4.6)"
    assert room_lab.require_hardware_gl(name) == name


def test_the_page_shim_pins_time_and_blocks_nothing_real():
    src = room_lab.shim_source(freeze=True, freeze_at=150)
    assert '"freeze": true' in src and '"freezeAt": 150' in src
    assert str(int(room_lab.FIXED_NOW.timestamp() * 1000)) in src
    live = room_lab.shim_source(freeze=False)
    assert '"freeze": false' in live


def test_the_page_is_asked_for_by_renderer_only():
    assert room_lab.room_path("three") == "/world?renderer=three"


def _as_png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_a_colour_from_outside_the_palette_and_half_a_pixel_are_noticed():
    known = sorted(room_lab.palette_colours(room_only=True))
    img = Image.new("RGB", (8, 4), known[0])
    img.paste(known[5], (2, 0, 4, 2))
    good = room_lab.palette_check(_as_png(img))
    assert good == {"colours": 2, "foreign_pixels": 0, "square": True}
    img.putpixel((6, 2), tuple(c ^ 1 for c in known[5]))
    bad = room_lab.palette_check(_as_png(img))
    assert bad["foreign_pixels"] == 1 and bad["square"] is False


def test_the_citys_own_colours_are_allowed_in_the_window_and_nowhere_else():
    room = room_lab.palette_colours(room_only=True)
    city = sorted(room_lab.palette_colours() - room)
    assert city and len(room) + len(city) == len(room_lab.palette_colours())
    left, top, right, bottom = room_lab.window_box()
    assert 0 <= left < right <= 1920 and 0 <= top < bottom <= 960
    for colour in city:
        img = Image.new("RGB", (1920, 960), min(room))
        img.paste(colour, (left, top, right, bottom))
        assert room_lab.palette_check(_as_png(img))["foreign_pixels"] == 0
        for x, y in ((left - 2, top), (right, top), (left, bottom), (100, 900)):
            img.paste(colour, (x, y, x + 2, y + 2))
        assert room_lab.palette_check(_as_png(img))["foreign_pixels"] == 4 * 4
    stray = tuple(c ^ 1 for c in city[0])
    img = Image.new("RGB", (1920, 960), min(room))
    img.paste(stray, (left, top, left + 2, top + 2))
    assert room_lab.palette_check(_as_png(img))["foreign_pixels"] == 4


def test_the_difference_picture_marks_exactly_what_differs():
    a = Image.new("RGB", (60, 60), (40, 40, 40))
    b = a.copy()
    b.putpixel((30, 30), (41, 40, 40))
    marked = Image.open(io.BytesIO(room_lab.diff_picture(_as_png(a), _as_png(b))))
    assert [n for n, c in marked.getcolors() if c == (255, 40, 40)] == [1]
    assert marked.getpixel((30, 30)) == (255, 40, 40)
    same = Image.open(io.BytesIO(room_lab.diff_picture(_as_png(a), _as_png(a))))
    assert len(same.getcolors()) == 1


@needs_node
@pytest.mark.parametrize("asks", [1, 2])
def test_the_frame_cap_gives_every_callback_of_a_frame_its_turn(asks):
    """Pixi asks for two callbacks a frame. Held apart, each got every second frame and
    the room ran at 15 fps, which looked like a slow Pixi (S24 S3)."""
    script = """
    let waiting = []; globalThis.window = globalThis;
    window.requestAnimationFrame = (f) => { waiting.push(f); return waiting.length; };
    %s
    const ran = new Array(%d).fill(0);
    ran.forEach((_, i) => { const turn = () => { ran[i]++;
                                                  requestAnimationFrame(turn); };
                            requestAnimationFrame(turn); });
    for (let i = 1; i <= 600; i++) { const now = waiting; waiting = [];
                                     for (const f of now) f(i * 1000 / 60); }
    console.log(JSON.stringify(ran));""" % (room_lab.fps_cap_js(30), asks)
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                          check=True)
    ran = json.loads(done.stdout)
    assert len(ran) == asks and all(299 <= n <= 301 for n in ran)


# --- motion, perf, soak (S24 T5 follow-up) -----------------------------------



class FakeLab:
    """A Lab with a real LabServer and no Chrome. `load` plays the part of the
    page: it POSTs a heartbeat, as every real room does once it has drawn."""

    def __init__(self, server, gl="ANGLE (AMD, Radeon Vega 8 (radeonsi), OpenGL 4.6)",
                 frames_per_read=30):
        self.server = server
        self.gl = gl
        self.chrome_pid = os.getpid()
        self.loads = []
        self.frames = 0
        self.per_read = frames_per_read
        self.stage = 0

    def load(self, path, *, freeze, scene=None, emit=None, stops=None):
        self.loads.append((path, freeze, stops))
        if scene:
            self.server.scene = scene
        self.server.respond("POST", "/world/heartbeat",
                            json.dumps({"page": "world", "frames": 1}).encode())

    def wait(self, js, timeout, poll=0.25):
        return True

    def eval(self, js):
        if "__lab.resume" in js or "__labPlay" in js:
            return True
        self.frames += self.per_read
        return json.dumps({"frames": self.frames, "draws": self.frames * 9,
                           "heap": 1_000_000, "lost": False, "failed": None})

    def shot(self):
        self.stage += 1
        img = Image.frombytes("RGB", (480, 240), os.urandom(480 * 240 * 3))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()


@pytest.fixture
def fake(lab):
    def boom(*a, **k):
        raise AssertionError("a POST reached the app")

    lab._client.request = boom
    return FakeLab(lab)


def test_the_stop_frames_are_a_repeatable_ladder():
    got = room_lab.stop_frames(8, 6, base=150)
    assert got == [150, 156, 162, 168, 174, 180, 186, 192]
    with pytest.raises(SystemExit):
        room_lab.stop_frames(0, 6)


def test_the_page_shim_can_stop_at_many_frames_and_be_resumed():
    src = room_lab.shim_source(freeze=True, stops=[150, 156])
    assert '"stops": [150, 156]' in src
    assert "resume" in src.replace("//", "")


def test_the_contact_sheet_is_a_labelled_grid_of_every_frame():
    frames = [_png((i * 30, 20, 20)) for i in range(8)]
    sheet = Image.open(io.BytesIO(
        room_lab.contact_sheet(frames, cols=4, thumb=(480, 240))))
    assert sheet.size[0] == 4 * 480
    assert sheet.size[1] > 2 * 240          # two rows plus label bars


def test_motion_saves_every_frame_and_a_sheet_and_blocks_the_heartbeat(fake, tmp_path):
    out = room_lab.run_motion(fake, "calm", ["pixi", "three"], tmp_path,
                              frames=8, step=6)
    assert len(list((tmp_path / "three").glob("frame-*.png"))) == 8
    assert (tmp_path / "three" / "sheet.png").exists()
    assert (tmp_path / "pixi" / "sheet.png").exists()
    assert out["frames"] == 8
    assert fake.server.heartbeats and fake.server.unexpected == []


def test_motion_with_an_actor_the_page_cannot_play_says_so(fake, tmp_path):
    fake.eval = lambda js: False if "__labPlay" in js else True
    with pytest.raises(SystemExit, match="__labPlay"):
        room_lab.run_motion(fake, "calm", ["three"], tmp_path,
                            frames=2, step=4, actor="robot", anim="nod")


def test_process_tree_includes_children_and_not_strangers():
    table = {1: 0, 10: 1, 11: 10, 12: 10, 99: 2}
    assert sorted(room_lab.descendants(10, table)) == [10, 11, 12]


def test_cpu_cores_are_ticks_over_wall_time():
    # 200 ticks at 100 Hz = 2 s of CPU over 4 s of wall = 0.5 cores
    assert room_lab.cores_used(0, 200, 4.0, hz=100) == pytest.approx(0.5)


def test_fdinfo_is_parsed_for_engine_time_and_memory():
    text = ("pos:\t0\ndrm-driver:\tamdgpu\ndrm-pdev:\t0000:05:00.0\n"
            "drm-client-id:\t42\ndrm-engine-gfx:\t5000 ns\n"
            "drm-memory-vram:\t100 KiB\ndrm-memory-gtt:\t300 KiB\n")
    got = room_lab.parse_fdinfo(text)
    assert got == {"client": ("0000:05:00.0", "42"), "engine_ns": 5000, "mem_kib": 400}
    assert room_lab.parse_fdinfo("pos:\t0\nflags:\t02\n") is None


def test_the_verdict_grades_against_pixi_and_never_passes_a_software_run():
    rows = {"pixi": {"cores": 0.40, "fps": 30.0},
            "three:low": {"cores": 0.48, "fps": 30.0},      # 1.2x
            "three:high": {"cores": 0.70, "fps": 30.0},     # 1.75x
            "three:slow": {"cores": 0.40, "fps": 20.0}}
    v = room_lab.grade(rows)
    assert (v["three:low"], v["three:high"], v["three:slow"]) == (
        "GREEN", "AMBER", "RED")
    assert v["pixi"] == "BASELINE"


def test_perf_on_software_gl_refuses_before_any_number(fake, tmp_path):
    fake.gl = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))"
    with pytest.raises(SystemExit, match="REFUSED"):
        room_lab.run_perf(fake, ["pixi"], tmp_path, duration=0.01,
                          warmup=0.0, runs=1, sleep=lambda s: None)


def test_perf_runs_interleaved_reports_and_blocks_the_heartbeat(fake, tmp_path):
    out = room_lab.run_perf(fake, ["pixi", "three"], tmp_path,
                            duration=0.01, warmup=0.0, runs=2, sleep=lambda s: None)
    order = [p.split("renderer=")[1].split("&")[0] for p, _, _ in fake.loads]
    assert order == ["pixi", "three", "pixi", "three"]
    assert out["gl"] == fake.gl
    assert set(out["rows"]) == {"pixi", "three"}
    assert (tmp_path / "perf.json").exists()
    assert fake.server.heartbeats and fake.server.unexpected == []
    assert out["measurement"] in (True, False) and "note" in out


def test_perf_can_keep_an_actor_busy_for_the_whole_run(fake, tmp_path):
    """Only in the 3D room, which has the hook, and the report says so."""
    said, plain = [], fake.eval
    fake.eval = lambda js: said.append(js) or ("__labPlay" in js or plain(js))
    out = room_lab.run_perf(fake, ["pixi", "three"], tmp_path,
                            duration=0.01, warmup=0.0, runs=1, sleep=lambda s: None,
                            actor="robot", anims=["walk:home", "wave"], every=2.5)
    asked = [js for js in said if "__labPlay" in js]
    assert len(asked) == 1 and out["busy"] == ["robot", ["walk:home", "wave"], 2.5]
    script = ("let n = 0, step;"
              "const window = { __labPlay: (a, x) => played.push(a + x) }"
              ", played = [], setInterval = (f, ms) => { step = f; n = ms; };"
              f"const ok = {asked[0]}; step(); step();"
              "console.log(JSON.stringify([ok, n, played]))")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                          check=True)
    assert json.loads(done.stdout) == [
        True, 2500, ["robotwalk:home", "robotwave", "robotwalk:home"]]


def test_a_page_that_stops_drawing_is_a_stall():
    steady = [{"frames": n * 30} for n in range(6)]
    assert room_lab.find_stall(steady, patience=2) is None
    dead = steady[:2] + [{"frames": 60}, {"frames": 60}, {"frames": 60}]
    assert room_lab.find_stall(dead, patience=2) == 3
    assert room_lab.find_stall(dead, patience=3) == 4


def test_soak_writes_each_sample_as_it_goes_and_survives_interruption(fake, tmp_path):
    seen = []

    def sleep(s):
        # whatever is on disk at this moment is what an interrupted run keeps
        f = tmp_path / "soak.jsonl"
        seen.append(len(f.read_text().splitlines()) if f.exists() else 0)
        if len(seen) == 3:
            raise KeyboardInterrupt

    out = room_lab.run_soak(fake, "three", "calm", tmp_path,
                            duration=100, interval=10, sleep=sleep)
    assert seen[:3] == [0, 1, 2]
    assert out["interrupted"] is True
    assert len((tmp_path / "soak.jsonl").read_text().splitlines()) == 2
    assert json.loads((tmp_path / "soak.json").read_text())["samples"] == 2


def test_soak_stops_and_says_so_when_the_page_stops_drawing(fake, tmp_path):
    fake.per_read = 0
    out = room_lab.run_soak(fake, "three", "calm", tmp_path,
                            duration=100, interval=10, sleep=lambda s: None)
    assert out["stalled_at_sample"] is not None
    assert out["pass"] is False
    assert fake.server.heartbeats and fake.server.unexpected == []


@pytest.mark.parametrize("mode", ["motion", "perf", "soak"])
def test_every_mode_stops_if_a_post_ever_got_through(fake, tmp_path, mode):
    fake.server.forwarded_posts = 1
    run = {
        "motion": lambda: room_lab.run_motion(fake, "calm", ["three"],
                                              tmp_path, frames=1, step=1),
        "perf": lambda: room_lab.run_perf(fake, ["pixi"], tmp_path,
                                          duration=0, warmup=0, runs=1,
                                          sleep=lambda s: None),
        "soak": lambda: room_lab.run_soak(fake, "three", "calm", tmp_path,
                                          duration=10, interval=10,
                                          sleep=lambda s: None),
    }[mode]
    with pytest.raises(SystemExit, match="leaked"):
        run()


def test_each_lab_gets_its_own_debugging_port_never_a_shared_one():
    import socket

    a, b = room_lab.free_port(), room_lab.free_port()
    assert a != room_lab.CDP_PORT or b != room_lab.CDP_PORT
    with socket.socket() as s:                  # it is really free right now
        s.bind(("127.0.0.1", a))


def test_weather_can_be_given_by_hand_and_reaches_the_page_as_python_would_send_it(lab):
    def told():
        return json.loads(lab.respond("GET", "/world/state?room=1")[2])["data"]["room"]

    own = told()["weather"]
    lab.weather = room_lab.parse_weather("storm:0.9:0.7")
    room = told()
    assert room["weather"] == {"kind": "storm", "intensity": 0.9, "wind": 0.7}
    assert set(own) == set(room["weather"]) and own != room["weather"]
    assert room["facts"] and room["time"]
    with pytest.raises(SystemExit):
        room_lab.parse_weather("rain:lots")


def test_scenes_carry_the_market_facts_and_calm_tier3_packed_differ():
    """T35: every scene is built by the real Python; the three that the drawing
    worker compares carry every new fact with different values, and `packed`
    has the longest strings of the three."""
    keys = ("market_fear", "range_24h", "wiped_out", "change_24h", "panels")
    for name in LIVE_SCENES:
        if room_lab.SCENES[name].get("missing"):     # sources that are not there (R2)
            continue
        facts = room_lab.scene_state(name)["room"]["facts"]
        assert all(k in facts for k in keys), name
        assert facts["market_fear"] and facts["wiped_out"], name
        coins = set(room_lab.SCENES[name].get("coins", room_lab.SYMBOLS))
        assert set(facts["tubes"]) == coins
        old = "bar_age" in room_lab.SCENES[name]            # then a day is not known
        assert set(facts["range_24h"]) == set(facts["change_24h"])
        assert set(facts["range_24h"]) == (set() if old else coins)
        # What a viewer can check: the price stands where the bar says it does.
        for symbol, day in facts["range_24h"].items():
            price = facts["screens"][symbol]["value"]
            assert f"{day['gauge']['value']:,.0f}" == price, (name, symbol)
        assert facts["score"] is not None                       # the score stays
    three = {n: room_lab.scene_state(n)["room"]["facts"]
             for n in ("calm", "tier3", "packed")}

    def fingerprint(f):
        return (f["market_fear"]["number"], f["wiped_out"]["number"],
                f["change_24h"]["BTCUSDT"]["number"], f["tubes"]["BTCUSDT"]["height"])

    assert len({fingerprint(f) for f in three.values()}) == 3

    def longest(f):
        words = [f["market_fear"]["value"], f["wiped_out"]["value"],
                 f["wiped_out"]["detail"], f["range_24h"]["BTCUSDT"]["value"],
                 f["change_24h"]["ETHUSDT"]["value"]]
        return sum(len(w) for w in words)

    assert longest(three["packed"]) == max(longest(f) for f in three.values())
    assert longest(three["packed"]) > longest(three["calm"])


def test_a_script_opens_and_closes_guesses_as_python_would_answer():
    script = [
        {"at": 1, "calls": [["BTCUSDT", "up", 0.55, 2]]},
        {
            "at": 5,
            "event": {
                "event_type": "signal_resolved",
                "payload": {
                    "direction": "up",
                    "outcome": "loss",
                    "realized_return": -0.002,
                },
            },
        },
        {"at": 6, "calls": []},
    ]

    def calls(t):
        return room_lab.scene_state("calm", script, t)["room"]["facts"]["calls"]

    assert calls(0)["BTCUSDT"] is None
    assert calls(2)["BTCUSDT"]["mark"] == "UP?" and calls(7)["BTCUSDT"] is None
    frames = room_lab.emit_frames(script)
    assert [event is None for _, event in frames] == [True, False, True]
    assert frames[1][1]["room"]["verdict"]["mark"] == "WRONG"


def test_a_random_story_judges_only_open_guesses_and_repeats_itself():
    for seed in range(5):
        script = room_lab.story_script(seed, 300)
        assert script == room_lab.story_script(seed, 300)
        assert [i["at"] for i in script] == sorted(i["at"] for i in script)
        open_now, judged, before = {}, 0, {}
        for item in script:
            event = item.get("event", {})
            if event.get("event_type") == "signal_resolved":
                assert open_now[event["symbol"]] == event["payload"]["direction"]
                judged += 1
            if "calls" in item:
                now = {call[0]: call for call in item["calls"]}
                for symbol in now.keys() - open_now.keys():
                    assert now[symbol][3] != before.get(symbol), "the same guess again"
                    before[symbol] = now[symbol][3]
                open_now = {symbol: call[1] for symbol, call in now.items()}
        assert judged >= 6


# --- T24b: per-process cores, software mode, fast soak -----------------------

@pytest.mark.parametrize("cmd,kind", [
    ("chrome --type=renderer --lang=en", "renderer"),
    ("chrome --type=gpu-process --ozone", "gpu"),
    ("chrome --type=utility --utility-sub-type=x", "utility"),
    ("chrome --type=zygote --no-zygote-sandbox", "zygote"),
    ("google-chrome --headless=new about:blank", "browser"),
])
def test_a_chrome_process_is_named_by_its_type(cmd, kind):
    assert room_lab.process_kind(cmd) == kind


def test_rates_split_cores_by_process_type():
    a = {"t": 0.0, "ticks": 0, "pss_kib": 0, "gpu": {"engine_ns": 0, "mem_kib": 0},
         "page": {"frames": 0}, "kinds": {"renderer": 0, "gpu": 0}}
    b = {"t": 2.0, "ticks": 300, "pss_kib": 0, "gpu": {"engine_ns": 0, "mem_kib": 0},
         "page": {"frames": 60}, "kinds": {"renderer": 100, "gpu": 200, "browser": 0}}
    got = room_lab.rates(a, b)
    hz = os.sysconf("SC_CLK_TCK")
    assert got["cores_by_type"]["renderer"] == pytest.approx(100 / hz / 2, abs=1e-3)
    assert got["cores_by_type"]["gpu"] == pytest.approx(200 / hz / 2, abs=1e-3)


def test_soft_mode_swaps_the_gpu_for_swiftshader():
    flags = " ".join(room_lab.GPU_FLAGS["soft"])
    assert "swiftshader" in flags and "--disable-gpu" in flags


def test_perf_on_a_lab_that_asked_for_software_measures_and_says_so(fake, tmp_path):
    fake.gl = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))"
    fake.software = True
    out = room_lab.run_perf(fake, ["pixi"], tmp_path, duration=0.01,
                            warmup=0.0, runs=1, sleep=lambda s: None)
    assert out["software"] is True and out["rows"]["pixi"]["fps"] is not None


def test_a_slope_is_per_thousand_refreshes():
    pts = [(0, 10.0), (1000, 11.0), (2000, 12.0)]
    assert room_lab.slope_per_1000(pts) == pytest.approx(1.0)
    assert room_lab.slope_per_1000([(0, 5.0)]) == 0.0


def _row(i, **kw):
    base = {"refreshes": (i + 1) * 200, "heap_mib": 20.0, "geometries": 80,
            "textures": 50, "programs": 12, "gl_textures": 60, "gl_buffers": 300}
    return {**base, **kw}


def test_fast_soak_passes_when_counts_stand_still_after_the_first_200():
    rows = [_row(i) for i in range(10)]
    v = room_lab.fast_soak_verdict(rows)
    assert v["pass"] is True and v["heap_slope_mib_per_1000"] == pytest.approx(0.0)


def test_fast_soak_fails_when_the_first_sample_differs_from_the_rest():
    rows = [_row(0, programs=9)] + [_row(i) for i in range(1, 10)]
    assert room_lab.fast_soak_verdict(rows)["drifting"] == ["programs"]


@pytest.mark.parametrize("key", ["geometries", "textures", "programs"])
def test_fast_soak_fails_on_any_gpu_count_that_keeps_climbing(key):
    rows = [_row(i, **{key: 50 + i}) for i in range(10)]
    v = room_lab.fast_soak_verdict(rows)
    assert v["pass"] is False and key in v["drifting"]


def _worn(i, sent, **kw):
    return _row(i, geometries=491 + sent, body_geometries=sent, body_most=168, **kw)


def test_the_traders_bodies_may_arrive_one_by_one_and_nothing_else_may():
    rows = [_worn(i, min(150, 27 + 20 * i)) for i in range(10)]
    assert room_lab.fast_soak_verdict(rows)["pass"] is True
    rows[-1]["geometries"] += 1
    one_too_many = rows
    assert room_lab.fast_soak_verdict(one_too_many)["drifting"] == ["geometries"]


def test_the_traders_bodies_have_a_bound_and_it_is_three_to_a_body():
    rows = [_worn(i, 100 + 10 * i) for i in range(10)]
    assert room_lab.fast_soak_verdict(rows)["drifting"] == ["bodies"]


def test_a_soak_with_stories_changes_the_day_and_counts(fake, tmp_path):
    asked, evaluated = [], fake.eval
    fake.extra_js, fake.gc_heap = "", lambda: 12 * 2**20

    def answer(js):
        if "bodies.js" in js:
            asked.append((fake.server.scene, fake.server.hour))
            return json.dumps({
                "geometries": 500 + len(asked) * leak, "textures": 48,
                "gl": {"program": 21}, "bodies": {"sent": 9, "most": 168, "made": 3}})
        return evaluated(js)

    fake.eval = answer
    for leak, drifting in ((0, []), (1, ["geometries"])):
        got = room_lab.run_soak(fake, "three", "calm", tmp_path, duration=3,
                                interval=1, sleep=lambda s: None, stories=True)
        assert got["drifting"] == drifting
    assert len(set(asked)) == 3 and fake.server.script
    lines = (tmp_path / "soak.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    assert rows[0]["heap_mib"] == 12 and rows[-1]["programs"] == 21
    assert rows[0]["scene"] == "calm"


def test_fast_soak_fails_on_a_heap_that_grows_in_the_second_half():
    rows = [_row(i, heap_mib=20.0 + 0.5 * i) for i in range(10)]   # 2.5 MiB / 1000
    v = room_lab.fast_soak_verdict(rows)
    assert v["pass"] is False and v["heap_slope_mib_per_1000"] > 1


class FastLab:
    """No Chrome: a page that answers the chunk and the stats, a heap on demand."""

    def __init__(self, server, heap):
        self.server, self.heap, self.n, self.gl = server, heap, 0, "fake"
        self.software = False
        self.chunks = []

    def load(self, path, *, freeze, scene=None, **kw):
        pass

    def wait(self, js, timeout, poll=0.25):
        return True

    def eval(self, js):
        if "__refresh" in js and "__glLive" not in js:
            self.chunks.append(self.server.scene)
            self.n += 20
            return True
        return json.dumps({"refreshes_done": self.n, "geometries": 80, "textures": 50,
                           "gl": {"program": 12, "texture": 60, "buffer": 300}})

    def gc_heap(self):
        return self.heap(self.n)


def test_fast_soak_drives_the_chunks_and_samples_every_200(lab, tmp_path):
    fake = FastLab(lab, heap=lambda n: 20 * 2**20)
    out = room_lab.run_fast_soak(fake, "three", ["calm", "bull"], tmp_path,
                                 refreshes=400, reactions=120, every=200, chunk=20)
    assert len(out["samples"]) == 2
    assert out["samples"][-1]["refreshes"] == 400
    assert set(fake.chunks) == {"calm", "bull"}          # the fixture changes under it
    assert out["verdict"]["pass"] is True
    assert (tmp_path / "fastsoak.json").exists()


def test_the_frame_cap_holds_callbacks_back_to_the_given_rate():
    src = room_lab.fps_cap_js(30)
    assert "requestAnimationFrame" in src and "29.3333" in src
    assert room_lab.fps_cap_js(60).count("%") == 0
