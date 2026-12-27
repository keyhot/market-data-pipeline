"""The README's pictures: example data that agrees with itself, pixel for pixel."""

import io
import re
from datetime import datetime

import pytest
from PIL import Image

from tools import readme_shots, room_lab

ROOT = readme_shots.ROOT
READMES = [ROOT / "README.md", ROOT / "docs" / "README-details.md"]


@pytest.fixture
def scenes(monkeypatch):
    made = readme_shots.room_scenes()
    for name, spec in made.items():
        monkeypatch.setitem(room_lab.SCENES, name, spec)
    return made


NAMES = ["readme-usual", "readme-new-guess", "readme-drop", "readme-judged"]


@pytest.mark.parametrize("name", NAMES)
def test_the_chart_ends_at_the_price_and_the_day_holds_every_candle(scenes, name):
    state = room_lab.scene_state(name)
    _, day, _ = room_lab._lab_market(scenes[name])
    for symbol in room_lab.SYMBOLS:
        bars = room_lab.scene_bars(name, symbol)
        assert bars[-1]["close"] == state["prices"][symbol]
        assert min(b["low"] for b in bars) >= day["bars"][symbol]["low"]
        assert max(b["high"] for b in bars) <= day["bars"][symbol]["high"]


def _moved(name: str, symbol: str, start: int, end: int) -> float:
    closes = [b["close"] for b in room_lab.scene_bars(name, symbol)]
    return closes[-1 - end] / closes[-1 - start] - 1


def test_the_verdicts_are_what_the_candles_did(scenes):
    told = readme_shots.JUDGED[0]["event"]["payload"]
    now = _moved("readme-judged", "BTCUSDT", 15, 0)
    assert now == pytest.approx(told["realized_return"], abs=1e-4)
    for name in NAMES:
        for event in scenes[name]["events"]:
            if event["event_type"] == "signal_resolved":
                then = datetime.fromisoformat(event["occurred_at"])
                ago = round((room_lab.FIXED_NOW - then).total_seconds() / 60)
                moved = _moved(name, event["symbol"], ago + 15, ago)
                said = event["payload"]["realized_return"]
                assert moved == pytest.approx(said, abs=2e-4)


def test_the_example_record_does_not_look_like_skill(scenes):
    assert all(s["wins"] * 2 < s["resolved"] for s in scenes.values())


def test_what_the_trader_says_is_a_line_of_the_director():
    from stream.director.phrases import PHRASES

    said = readme_shots.NEW_GUESS[1]["event"]["payload"]
    bank = PHRASES[said["character"]]["streak"][1]
    assert said["text"] in [
        line.format(symbol="Ethereum", direction="up", bars=9) for line in bank
    ]


def test_the_sheet_keeps_every_pixel_of_the_drawing():
    small = Image.new("RGB", (960, 480), (1, 2, 3))
    small.putpixel((7, 9), (250, 0, 0))
    buf = io.BytesIO()
    small.resize((1920, 960), Image.NEAREST).save(buf, "PNG")
    sheet = readme_shots.sheet([buf.getvalue()] * 4, gutter=8)
    assert sheet.size == (1928, 968)
    for x, y in ((7, 9), (975, 9), (7, 497), (975, 497)):
        assert sheet.getpixel((x, y)) == (250, 0, 0)
        assert sheet.getpixel((x + 1, y)) == (1, 2, 3)


@pytest.mark.parametrize("page", READMES, ids=lambda p: p.name)
def test_every_picture_and_local_link_exists(page):
    text = page.read_text()
    targets = re.findall(r"\]\(([^)\s]+)\)", text)
    local = [t.split("#")[0] for t in targets if not re.match(r"https?:|#", t)]
    assert local
    assert [t for t in local if not (page.parent / t).exists()] == []


def test_no_picture_is_left_that_no_page_shows():
    shown = "".join(page.read_text() for page in READMES)
    names = {p.name for p in (ROOT / "docs" / "images").iterdir()}
    assert [n for n in sorted(names) if f"images/{n}" not in shown] == []
    made = {*readme_shots.ROOMS, *(page[0] for page in readme_shots.PAGES)}
    assert {n.removesuffix(".webp") for n in names} == made


def test_the_faces_sheet_names_all_nine_and_keeps_whole_pixels():
    faces = (ROOT / "api/static/world3d/robot_faces.js").read_text()
    drawn = set(re.findall(r"^  (\w+): \{ ink:", faces, re.M))
    assert {face for _, face, _ in readme_shots.FACES} == drawn
    assert len(readme_shots.FACES) == 9
    assert isinstance(readme_shots.FACE_SCALE, int)
    shot = Image.new("RGB", (960, 480), (9, 9, 9))
    shot.putpixel((300, 200), (250, 0, 0))
    buf = io.BytesIO()
    shot.resize((1920, 960), Image.NEAREST).save(buf, "PNG")
    out = readme_shots.faces_sheet([buf.getvalue()] * 9)
    x0, y0, x1, y1 = readme_shots.FACE_CROP
    k, g = readme_shots.FACE_SCALE, readme_shots.FACE_GUTTER
    assert out.width == 3 * (x1 - x0) * k + 4 * g
    px, py = g + (300 - x0) * k, g + (200 - y0) * k
    for dx in range(k):
        for dy in range(k):
            assert out.getpixel((px + dx, py + dy)) == (250, 0, 0)
