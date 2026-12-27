"""Sprint 24 T1: three.js is vendored unmodified, same-origin, with its licence.

KI-045: no CDN in the on-air load path. The digests are those of the npm
tarball three-0.188.0 (integrity sha512-GaivmqgA...yamYg==).
"""

import hashlib
import re
import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.requests import Request

from api import main

client = TestClient(main.app)
THREE_DIR = main._STATIC_DIR / "three-0.188.0"
FILES = {
    "LICENSE": (
        "8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc"
    ),
    "addons/postprocessing/EffectComposer.js": (
        "43db079b14ad04853895b5cde151b53b0b5ffa3e259c337aa66b8857b4eba53a"
    ),
    "addons/postprocessing/MaskPass.js": (
        "7cd08eee9d5d6f5578beaddbdcbe9c384f6873810af27f22ab7db3ceeb127aa3"
    ),
    "addons/postprocessing/OutputPass.js": (
        "02e4a261af34de71338185e9e87f0cbe5cba9115608d984363e1269dec1d2272"
    ),
    "addons/postprocessing/Pass.js": (
        "444b409c235ead986893c472e720da1b779a56985c7d10b279c7944b52bd61c5"
    ),
    "addons/postprocessing/RenderPass.js": (
        "817f6c3cdcd0fd41515d112359ea0532568eefb5aabd3b33903957ebca1b8a6a"
    ),
    "addons/postprocessing/ShaderPass.js": (
        "e2500a5913b26bbf5148ceaae644c6edcff06a18b01494ee37bf856353d2ab9d"
    ),
    "addons/postprocessing/UnrealBloomPass.js": (
        "4fabc6540bcda90c47d2b0b8d97f50c080fb945ffa15c31b0d0c594c283cf4f8"
    ),
    "addons/shaders/CopyShader.js": (
        "a33057d5ac91c43304c186ac0e8816e62bb2ed471d3a00ff3018dfd5c0389718"
    ),
    "addons/shaders/LuminosityHighPassShader.js": (
        "cd25408a38ff5bd3b46a99ec7c24b8089e448d66b6aa0e161413cf668259f65d"
    ),
    "addons/shaders/OutputShader.js": (
        "353479f77a8d7e2629d49ccac9fc2f5dbfdda5442e0adf867b00377a2fcb0cb2"
    ),
    "three.core.js": (
        "d1b39908842386771ba74ea324af1e0e9778f9c3667a95fb2e4bef07038519a7"
    ),
    "three.module.js": (
        "39285d39d35cc2200d6f702a4ecdd72289ee905fdc47efee823b3b254221e25d"
    ),
}
JS_TYPES = ("text/javascript", "application/javascript")
IMPORT = re.compile(r"""\bfrom\s+['"]([^'"]+)['"]""")
COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


def _code(path: Path) -> str:
    """Source with comments stripped: the JSDoc cites `from 'three/addons/..'`."""
    return COMMENT.sub("", path.read_text(encoding="utf-8"))


def _digests(root: Path) -> dict[str, str]:
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def test_every_vendored_file_is_the_one_from_the_tarball_and_there_is_no_other():
    assert _digests(THREE_DIR) == FILES


def test_one_changed_byte_in_any_vendored_file_is_noticed(tmp_path: Path):
    copy = tmp_path / "three"
    shutil.copytree(THREE_DIR, copy)
    for name in _digests(THREE_DIR):
        path, whole = copy / name, (THREE_DIR / name).read_bytes()
        path.write_bytes(whole[:-1] + bytes([whole[-1] ^ 1]))
        assert _digests(copy) != FILES, name
        path.write_bytes(whole)
    assert _digests(copy) == FILES


def test_three_is_served_unmodified_as_javascript():
    for name in (name for name in FILES if name.endswith(".js")):
        r = client.get(f"/static/three-0.188.0/{name}")
        assert r.status_code == 200
        assert r.headers["content-type"].split(";")[0] in JS_TYPES
        assert hashlib.sha256(r.content).hexdigest() == FILES[name]


def test_the_licence_ships_with_it():
    r = client.get("/static/three-0.188.0/LICENSE")
    assert r.status_code == 200
    assert "MIT" in r.text


def test_vendored_addons_import_only_three_or_each_other():
    addons = sorted((THREE_DIR / "addons").rglob("*.js"))
    assert addons, "no addons vendored"
    seen = 0
    for path in addons:
        found = IMPORT.findall(_code(path))
        for target in found:
            if target == "three":
                continue
            assert target.startswith("."), (path, target)
            assert (path.parent / target).resolve().is_file(), (path, target)
            seen += 1
    assert seen, "the check saw no relative import to resolve"


def test_three_module_imports_only_its_vendored_core():
    for target in IMPORT.findall(_code(THREE_DIR / "three.module.js")):
        assert target == "./three.core.js", target
    assert (THREE_DIR / "three.core.js").is_file()


def test_no_cdn_reference_in_the_vendored_loader_files():
    for path in [THREE_DIR / "three.module.js", *(THREE_DIR / "addons").rglob("*.js")]:
        assert not re.search(r"""['"]https?://""", _code(path)), path


def test_world3d_modules_revalidate_like_world_modules(tmp_path: Path):
    """world3d/ must be served no-cache, as world/ is (a cached module is a
    stale half of a deploy); the vendored libraries keep their old headers."""
    import anyio

    (tmp_path / "world3d").mkdir()
    (tmp_path / "world3d" / "main.js").write_text("export {};\n")
    (tmp_path / "lib.js").write_text("export {};\n")
    files = main._StaticFiles(directory=tmp_path)

    def get(path):
        scope = {"type": "http", "method": "GET", "path": "/" + path, "headers": []}
        Request(scope)
        return anyio.run(files.get_response, path, scope)

    assert get("world3d/main.js").headers["cache-control"] == "no-cache"
    assert "cache-control" not in get("lib.js").headers
