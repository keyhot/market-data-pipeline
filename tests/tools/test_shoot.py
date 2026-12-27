import io

import pytest
from PIL import Image

from tools.shoot import frame_is_blank, target_url


def _png(pixels_fn, size=(64, 64)) -> bytes:
    img = Image.new("RGB", size)
    img.putdata([pixels_fn(i) for i in range(size[0] * size[1])])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize("even_rgb, odd_rgb, blank", [
    # The exact failure mode observed on 2026-09-01: the page's background
    # colour and nothing else, because the shot fired before Pixi drew.
    pytest.param((19, 23, 34), (19, 23, 34), True,
        id="a_uniformly_dark_frame_is_blank"),
    # Bands of light and dark: any real frame of this room has both.
    pytest.param((19, 23, 34), (240, 200, 90), False,
        id="a_frame_with_drawn_content_is_not_blank"),
    # A solid white error page has a high mean and no structure. Mean alone
    # would pass it, which is why stddev is also a floor.
    pytest.param((255, 255, 255), (255, 255, 255), True,
        id="a_bright_but_flat_frame_is_still_blank"),
])
def test_frame_blank_detection(even_rgb, odd_rgb, blank):
    png = _png(lambda i: odd_rgb if (i // 64) % 2 else even_rgb)
    assert frame_is_blank(png) is blank


@pytest.mark.parametrize(
    "gate,expected",
    [
        ("world", "http://localhost:8000/world?renderer=pixi"),
        ("gallery", "http://localhost:8000/world?renderer=pixi&gallery=1"),
        ("anims", "http://localhost:8000/world?renderer=pixi&anims=1"),
        ("swell", "http://localhost:8000/world?renderer=pixi&swell=3"),
    ],
)
def test_target_url_maps_each_gate(gate, expected):
    assert target_url("http://localhost:8000", gate) == expected


def test_target_url_rejects_an_unknown_gate():
    with pytest.raises(ValueError, match="unknown gate"):
        target_url("http://localhost:8000", "nope")
