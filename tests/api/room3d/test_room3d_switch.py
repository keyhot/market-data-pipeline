"""S24 T3: the server decides which renderer /world serves.

The 3D room is the default. The painted (Pixi) room is the way back: asked for by
name, or by a mistyped name, and its page is byte-identical to the one before 3D
existed. The renderer is mapped to a name from a closed set, so nothing from the URL
reaches the page.
"""

import hashlib
import json
import logging
import re

import pytest
from fastapi.testclient import TestClient

from api import main
from api.renderer_choice import (
    FALLBACK_REASONS,
    PAINTED_ONLY_PARAMS,
    PIXI_SCRIPTS,
    THREE_SCRIPTS,
    choose_renderer,
)
from api.templating import WORLD3D_MODULE_DIR, WORLD_MODULE_DIR, world3d_modules

_CONFIG_BLOCK = re.compile(
    r'(<script type="application/json" id="world-config">).*?(</script>)', re.S
)

# sha256 of GET /world on main bc99a7c, which had only the painted room, with the
# JSON config block emptied, default settings. The config block is excluded
# because it is data (plate manifest, watchlist); every other byte of the page
# is pinned.
PIXI_PAGE_DIGEST = "2c8ea32537e7f0916d8f27f6b3819defe7c695c2eb59279b2e652ff09d6caf16"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("WORLD_RENDERER", raising=False)
    return TestClient(main.app)


def _config(page: str) -> dict:
    block = re.search(
        r'<script type="application/json" id="world-config">(.*?)</script>',
        page,
        re.S,
    )
    return json.loads(block.group(1))


@pytest.mark.parametrize("url, env", [
    ("/world?renderer=pixi", None), ("/world", "pixi"), ("/world", "pixie"),
    ("/world?renderer=pixie", None), ("/world?gallery=1", None),
])
def test_the_painted_room_is_byte_identical_to_what_it_was(
        client, monkeypatch, url, env):
    if env:
        monkeypatch.setenv("WORLD_RENDERER", env)
    page = client.get(url).text
    cut = _CONFIG_BLOCK.sub(r"\1\2", page)
    assert hashlib.sha256(cut.encode()).hexdigest() == PIXI_PAGE_DIGEST
    assert PIXI_SCRIPTS in page


@pytest.mark.parametrize("env", [None, "", " "])
def test_with_nothing_set_the_page_is_the_3d_room(client, monkeypatch, env):
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "2026-12-24T12:00")
    if env is not None:
        monkeypatch.setenv("WORLD_RENDERER", env)
    page = client.get("/world").text
    assert THREE_SCRIPTS in page
    assert page == client.get("/world?renderer=three").text


@pytest.mark.parametrize(
    "query, env, want",
    [
        (None, {}, "three"),
        ("", {}, "three"),
        (None, {"WORLD_RENDERER": "pixi"}, "pixi"),
        ("", {"WORLD_RENDERER": "pixi"}, "pixi"),
        ("pixi", {}, "pixi"),
        # A typo is most likely somebody reaching for the way back.
        ("pixie", {}, "pixi"),
        (None, {"WORLD_RENDERER": "pxi"}, "pixi"),
        ("  ", {"WORLD_RENDERER": "three"}, "three"),
        (None, {"WORLD_RENDERER": "three"}, "three"),
        (None, {"WORLD_RENDERER": " THREE "}, "three"),
        ("pixi", {"WORLD_RENDERER": "three"}, "pixi"),
        ("Three", {"WORLD_RENDERER": "pixi"}, "three"),
        ("webgpu", {"WORLD_RENDERER": "three"}, "pixi"),
        (None, {"WORLD_RENDERER": "threejs"}, "pixi"),
        (None, {"WORLD_RENDERER": ""}, "three"),
    ],
)
def test_renderer_choice_table(query, env, want):
    assert choose_renderer(query, env) == want


@pytest.mark.parametrize("param", PAINTED_ONLY_PARAMS)
@pytest.mark.parametrize("env", [{}, {"WORLD_RENDERER": "three"}])
def test_a_view_only_the_painted_room_has_opens_the_painted_room(param, env):
    assert choose_renderer(None, env, {param: "1"}) == "pixi"
    assert choose_renderer("", env, {param: "1"}) == "pixi"
    assert choose_renderer("three", env, {param: "1"}) == "three"    # named: it wins
    assert choose_renderer(None, env, {param: ""}) == "three"
    assert choose_renderer(None, env, {"three_retry": "1"}) == "three"


def test_the_painted_only_views_are_the_ones_the_painted_page_reads():
    """A new `?view=` in the painted room's code must be listed, or its URL opens 3D."""
    read = set()
    for path in WORLD_MODULE_DIR.glob("*.js"):
        read |= set(re.findall(
            r'URLSearchParams\(location\.search\)\s*\.(?:get|has)\("(\w+)"\)',
            path.read_text()))
    assert read - {"boot_retry"} == set(PAINTED_ONLY_PARAMS)


def test_an_unknown_value_is_logged_and_never_an_error(client, caplog, monkeypatch):
    monkeypatch.setenv("WORLD_RENDERER", "bogus")
    with caplog.at_level(logging.WARNING, logger="api.renderer_choice"):
        response = client.get("/world")
    assert response.status_code == 200
    assert PIXI_SCRIPTS in response.text
    assert "renderer" not in _config(response.text)
    assert len([r for r in caplog.records if "unknown renderer" in r.message]) == 1


def test_a_wrong_setting_is_said_once_and_not_on_every_page_load(
        client, caplog, monkeypatch):
    monkeypatch.setenv("WORLD_RENDERER", "once-only")
    with caplog.at_level(logging.WARNING, logger="api.renderer_choice"):
        for _ in range(3):
            client.get("/world")
        said = [r for r in caplog.records if "unknown renderer" in r.message]
        assert len(said) == 1
        client.get("/world?renderer=other-one")
    assert len([r for r in caplog.records if "unknown renderer" in r.message]) == 2


def test_three_page_has_importmap_then_one_module_and_no_pixi(client):
    page = client.get("/world?renderer=three").text
    # It loads nothing of Pixi's; the failure ladder only names its page (T4).
    loaded = re.findall(r'(?:src|href)="([^"]+)"', page)
    assert loaded == ["/static/world3d/main.js"]
    assert "PIXI" not in page
    assert set(re.findall(r"\S*pixi\S*", page)) == {
        'URL("/world?renderer=pixi",', 'fetch("/world?renderer=pixi",'}
    assert "__worldModules" not in page
    importmap = page.index('<script type="importmap">')
    module = page.index('<script type="module"')
    assert importmap < module
    assert page.count('<script type="module"') == 1
    assert '"three": "/static/three-0.188.0/three.module.js"' in page
    assert '"three/addons/": "/static/three-0.188.0/addons/"' in page
    assert '<script type="module" src="/static/world3d/main.js"></script>' in page
    assert 'id="world3d-fallback"' in page
    # the config block precedes both, as it does on the Pixi page
    assert page.index('id="world-config"') < importmap
    assert "__RENDERER_SCRIPTS__" not in page


THREE = {"name": "three", "sign": {
    "lead": "Bitcoin & Ethereum, live:",
    "rest": "the robot is an AI predicting their next move"}, "closeups": True}


@pytest.mark.parametrize("query, env, want", [
    (None, None, True), (None, "off", False), (None, "0", False), (None, " No ", False), (None, "on", True),  # noqa: E501
    (None, "bogus", True), (None, "", True), ("off", "on", False), ("on", "off", True), ("bogus", "off", True),  # noqa: E501
])
def test_the_close_ups_can_be_switched_off_and_an_unknown_value_means_on(
    client, monkeypatch, query, env, want
):
    monkeypatch.delenv("WORLD_CLOSEUPS", raising=False)
    pixi = client.get("/world?renderer=pixi").text
    if env is not None:
        monkeypatch.setenv("WORLD_CLOSEUPS", env)
    params = {} if query is None else {"closeups": query}
    page = client.get("/world", params={"renderer": "three", **params}).text
    assert _config(page)["renderer"]["closeups"] is want and "bogus" not in page
    assert client.get("/world", params={"renderer": "pixi", **params}).text == pixi


def test_config_gains_renderer_only_on_the_three_page(client, monkeypatch):
    assert _config(client.get("/world").text)["renderer"] == THREE
    assert _config(client.get("/world?renderer=three").text)["renderer"] == THREE
    monkeypatch.setenv("WORLD_RENDERER", "three")
    assert _config(client.get("/world").text)["renderer"] == THREE
    pixi = client.get("/world?renderer=pixi").text
    assert PIXI_SCRIPTS in pixi and "renderer" not in _config(pixi)


def test_settings_of_the_old_3d_look_do_no_harm_in_an_old_env_file(
        client, monkeypatch):
    """They are gone (S24 R1); whoever still has them set gets the same two pages."""
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "2026-12-24T12:00")
    urls = ("/world?renderer=pixi", "/world?renderer=three")
    clean = [client.get(url).text for url in urls]
    for name in ("QUALITY", "LOOK", "CAMERA"):
        monkeypatch.setenv(f"WORLD_THREE_{name}", "high")
    assert [client.get(url).text for url in urls] == clean
    old_url = client.get("/world?renderer=three&quality=high&look=mix&camera=still")
    assert old_url.text == clean[1]


def test_only_the_3d_page_hides_the_text_over_the_picture(client):
    """D227: in 3D all words are in the room."""
    rule = re.search(r"<style>([^<{]*)\{ display: none !important; \}</style>",
                     client.get("/world?renderer=three").text)
    assert set(rule[1].replace(" ", "").split(",")) == {
        "#banner", "#speech", "#nowband", "#callout"}
    assert rule[0] not in client.get("/world?renderer=pixi").text


def test_the_page_opens_at_the_right_hour(client, monkeypatch):
    """So that noon is not a night which turns into day when the first state lands."""
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "2026-12-24T12:00")
    told = _config(client.get("/world?renderer=three").text)["time"]
    assert told["hour"] == 12 and told["mix"]["day"] == 1
    assert "time" not in _config(client.get("/world?renderer=pixi").text)


HOSTILE = "\"><script>alert(1)</script>"


def test_nothing_from_the_url_reaches_the_page(client, monkeypatch):
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "2026-12-24T12:00")
    pixi, three = (client.get("/world", params=p).text
                   for p in ({"renderer": "pixi"}, {"renderer": "three"}))
    assert client.get("/world", params={"renderer": HOSTILE}).text == pixi
    for param in ("quality", "closeups", "renderer_fallback"):
        for name, page in (("pixi", pixi), ("three", three)):
            assert client.get(
                "/world", params={"renderer": name, param: HOSTILE}).text == page
    for param in PAINTED_ONLY_PARAMS:
        assert client.get("/world", params={param: HOSTILE}).text == pixi
    assert client.get("/world", params={
        "renderer": "three", "quality": HOSTILE, "closeups": HOSTILE,
        "renderer_fallback": HOSTILE,
    }).text == three


def test_a_fallback_reason_is_logged_only_when_known(client, caplog):
    with caplog.at_level(logging.WARNING, logger="api.renderer_choice"):
        for reason in FALLBACK_REASONS:
            client.get("/world", params={"renderer_fallback": reason})
        logged = [r.message for r in caplog.records]
        assert logged == [
            f"three room fell back to pixi: {r}" for r in FALLBACK_REASONS
        ]
        caplog.clear()
        client.get("/world", params={"renderer_fallback": "bogus\nFAKE LOG LINE"})
        client.get("/world")
        assert caplog.records == []


def test_world3d_imports_stay_same_origin():
    allowed = re.compile(
        r'^(three|three/addons/[\w/.-]+\.js|\./[\w-]+\.js'
        r"|\.\./world/(config|palette|shading|tiers|hud|rules)\.js)$"
    )
    spec = re.compile(
        r'(?:^|\n)\s*(?:import|export)\b[^"\';]*?\bfrom\s*["\']([^"\']+)["\']'
        r'|(?:^|\n)\s*import\s*["\']([^"\']+)["\']'
    )
    files = sorted(WORLD3D_MODULE_DIR.glob("*.js"))
    assert files, "world3d/main.js must exist"
    for path in files:
        source = re.sub(r"//[^\n]*", "", path.read_text())
        assert "import(" not in source, path.name
        for found in spec.findall(source):
            name = found[0] or found[1]
            assert allowed.match(name), f"{path.name} imports {name!r}"


def test_world3d_modules_walks_from_main_and_is_served():
    assert world3d_modules()[-1] == "main.js"
    client = TestClient(main.app)
    response = client.get("/static/world3d/main.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert "__world3dModules" in response.text
