"""Run the three.js room's real modules, and the page's real inline failure
ladder, under node (S24 T4). The sibling of `tests/world_node.py`.

The browser is faked at its own edge: DOM, timers, animation frames, fetch,
EventSource and a WebGL2 context that accepts every call. Everything inside,
three.js included, is the shipped code. In `body`:

    R("stage.js")       a world3d module (await it); W("rules.js") a shared one
    load()              what the page does: inline script, then main.js
    THREE               the vendored library
    clock.advance(ms)   run timers and 60 Hz animation frames (await it);
                        clock.raf = false pauses frames the way OBS does
    net                 {path: handler(options)} answers for fetch; `calls` logs
    gpu                 {renderer, webgl2, floats, lost, clears}; loseContext(),
                        restoreContext()
    nav                 every location.replace(), in order
    sources             every EventSource opened
    el(id)              a DOM element; CONFIG the page's config block
    fakeCanvas()        a 2D canvas that records its calls in `.calls`

`modules={"stage.js": None}` drops a module, a string replaces its text. The trader is
made of flat triangles unless `trader=True`: the real one takes seconds to make. There
is no Worker in node, so his first body is made on the page, as after a fault of the
worker.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

from fastapi.testclient import TestClient

from api import main
from api.templating import WORLD3D_MODULE_DIR, WORLD_MODULE_DIR
from tests.world_node import NODE

THREE_DIR = WORLD_MODULE_DIR.parent / "three-0.188.0"
SHARED = ("config", "palette", "shading", "tiers", "hud", "rules")
THREE_URL = "/world?renderer=three"


def get_page(url: str = THREE_URL, *, env: str = "pixi") -> str:
    """The page as served, with the server's own setting at `env` ("" is unset)."""
    with mock.patch.dict("os.environ", {"WORLD_RENDERER": env}):
        return TestClient(main.app).get(url).text


def _part(page: str, element_id: str) -> str:
    found = re.search(rf'<script[^>]*id="{element_id}">(.*?)</script>', page, re.S)
    assert found, f"the page has no #{element_id}"
    return found.group(1)


def _sandbox(path: Path, modules: dict[str, str | None]) -> None:
    (path / "package.json").write_text('{"type": "module"}')
    (path / "world").mkdir()
    for name in SHARED:
        shutil.copy(WORLD_MODULE_DIR / f"{name}.js", path / "world")
    shutil.copytree(WORLD3D_MODULE_DIR, path / "world3d")
    shutil.copytree(WORLD3D_MODULE_DIR.parent / "pixel", path / "pixel")
    for name, text in modules.items():
        target = path / "world3d" / name
        assert target.exists(), name
        if text is None:
            target.unlink()
        else:
            target.write_text(text)
    # What the page's import map says, in node's words.
    three = path / "node_modules" / "three"
    three.parent.mkdir()
    shutil.copytree(THREE_DIR, three)
    (three / "package.json").write_text(json.dumps({
        "name": "three", "type": "module",
        "exports": {".": "./three.module.js", "./addons/*": "./addons/*"},
    }))


ADVANCE = json.loads(
    (Path(__file__).parent / "noto_sans_advance.json").read_text())


_PRELUDE = r"""
const ROOT = __ROOT__, CONFIG = __CONFIG__, INLINE = __INLINE__, PAGE = __PAGE__;
globalThis.window = globalThis;
const flush = async () => {
  for (let i = 0; i < 4; i++) await new Promise((r) => setImmediate(r));
};

// --- time ---
let nextId = 1;
const timers = new Map();
let rafs = new Map();
const clock = {
  now: 0, raf: true,
  async advance(ms) {
    const end = clock.now + ms;
    while (clock.now < end - 1e-6) {
      clock.now = Math.min(end, clock.now + 1000 / 60);
      for (const [id, t] of [...timers]) {
        if (!timers.has(id) || t.at > clock.now + 1e-6) continue;
        if (t.every) t.at += t.every; else timers.delete(id);
        t.fn();
      }
      if (clock.raf) {
        const batch = rafs;
        rafs = new Map();
        for (const fn of batch.values()) fn(clock.now);
      }
      await flush();
    }
  },
};
const addTimer = (fn, ms, every) => {
  timers.set(nextId, { fn, at: clock.now + (ms || 0), every });
  return nextId++;
};
globalThis.setTimeout = (fn, ms) => addTimer(fn, ms, 0);
globalThis.setInterval = (fn, ms) => addTimer(fn, ms, ms);
globalThis.clearTimeout = globalThis.clearInterval = (id) => timers.delete(id);
globalThis.requestAnimationFrame = (fn) => { rafs.set(nextId, fn); return nextId++; };
globalThis.cancelAnimationFrame = (id) => rafs.delete(id);
Object.defineProperty(globalThis, "performance",
  { value: { now: () => clock.now }, configurable: true });

// --- network and navigation ---
const calls = [], nav = [], sources = [];
const ok = (data) => ({ ok: true, status: 200, json: async () => ({ data }),
                        text: async () => "" });
const net = {
  "/world/state": () => ok({ symbols: {}, prices: {}, model: null, trader: null }),
  "/world/heartbeat": () => ok({}),
  "/world": () => ok({}),
};
globalThis.fetch = async (url, options = {}) => {
  calls.push({ url, at: clock.now, method: options.method ?? "GET",
               body: options.body ? JSON.parse(options.body) : null });
  const handler = net[url.split("?")[0]];
  if (!handler) throw new Error("unexpected request " + url);
  return handler(options);
};
globalThis.EventSource = class {
  constructor(url) { this.url = url; sources.push(this); }
};
const here = new URL(PAGE, "http://127.0.0.4:8000");
globalThis.location = { href: here.href, search: here.search,
                        replace: (url) => nav.push(url) };

// --- the GPU ---
const gpu = { renderer: "AMD Radeon Graphics (radeonsi)", webgl2: true, floats: true,
              lost: false, clears: [] };
const glValues = { UNMASKED_RENDERER_WEBGL: 37446, VERSION: 7938, RENDERER: 7937,
                   SCISSOR_BOX: 3088, VIEWPORT: 2978, COLOR_BUFFER_BIT: 16384 };
const glCalls = {
  isContextLost: () => gpu.lost,
  getExtension: (name) => name === "WEBGL_debug_renderer_info" ? glValues
    : name === "EXT_color_buffer_float" && gpu.floats ? {} : null,
  getParameter: (key) => key === 37446 ? gpu.renderer
    : key === 7938 ? "WebGL 2.0" : key === 7937 ? "WebKit WebGL"
    : key === 3088 || key === 2978 ? [0, 0, 1920, 960] : 16,
  getContextAttributes: () => ({ alpha: false, antialias: false }),
  getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }),
  getProgramParameter: (p, key) => key === glConst("LINK_STATUS") ? true : 0,
  getShaderParameter: () => true,
  getProgramInfoLog: () => "", getShaderInfoLog: () => "",
  getUniformBlockIndex: () => 0, getAttribLocation: () => -1,
  clearColor: (...rgba) => gpu.clears.push(rgba),
};
const names = [];
const glConst = (name) => {
  if (name in glValues) return glValues[name];
  if (!names.includes(name)) names.push(name);
  return 50000 + names.indexOf(name);
};
const gl = new Proxy({}, {
  get: (t, k) => k in glCalls ? glCalls[k]
    : typeof k === "string" && /^[A-Z0-9_]+$/.test(k) ? glConst(k)
    : typeof k === "string" && k.startsWith("create") ? () => ({})
    : () => null,
  has: () => true,
});

// --- the DOM ---
const element = (tag) => Object.assign(new EventTarget(), {
  tag, style: {}, children: [], textContent: "", className: "",
  classList: { add() {}, remove() {} },
  appendChild(child) { this.children.push(child); return child; },
  removeChild(child) { this.children.splice(this.children.indexOf(child), 1); },
  setAttribute() {}, remove() {},
  getContext: (kind) => kind === "2d" ? fakeCanvas().getContext()
    : kind === "webgl2" && gpu.webgl2 ? gl : null,
});
const elements = {};
const el = (id) => elements[id] ??= element("#" + id);
el("world-config").textContent = JSON.stringify(CONFIG);
el("fallback").textContent = "Waking the world…";
globalThis.document = Object.assign(new EventTarget(), {
  hidden: false, getElementById: el, createElement: element,
  createElementNS: (ns, tag) => element(tag),
  createTextNode: (text) => ({ textContent: text }),
});
const canvas = () => el("room").children[0];
const contextEvent = (type) => {
  const event = new Event(type, { cancelable: true });
  canvas().dispatchEvent(event);
  return event;
};
const loseContext = () => { gpu.lost = true; return contextEvent("webglcontextlost"); };
const restoreContext = () => {
  gpu.lost = false; contextEvent("webglcontextrestored");
};
const fakeCanvas = (width = 0, height = 0) => {
  const log = [];
  // Widths from the table under this, so a line can be too long here as it can
  // on the page.
  const canvas = { width, height, calls: log, getContext: () => context };
  const gradient = () => ({ addColorStop() {} });
  const context = new Proxy({
    canvas, createLinearGradient: gradient, createRadialGradient: gradient,
    measureText: (text) => ({ width: textWidth(text, context.font) }),
  }, {
    get: (t, k) => k in t ? t[k] : (...args) => { log.push([k, ...args]); },
    set: (t, k, v) => { t[k] = v; log.push(["set " + String(k), v]); return true; },
  });
  return canvas;
};
// Noto Sans, thousandths of the size: [regular, bold] for " " to "~".
const ADVANCE = __ADVANCE__;
const textWidth = (text, font = "") => [...String(text)].reduce((sum, c) =>
  sum + (ADVANCE[c.charCodeAt(0) - 32]?.[/bold|700/.test(font) ? 1 : 0] ?? 1000), 0)
  * parseFloat(/([\d.]+)px/.exec(font)?.[1] ?? 10) / 1000;

// Quiet, but readable: stdout is the test's one JSON line.
const errors = [];
console.warn = console.error = (...args) => errors.push(args.map(String).join(" "));
process.on("unhandledRejection", (e) => {
  process.stderr.write("UNHANDLED " + (e && e.stack || e) + "\n");
  process.exit(3);
});

const THREE = await import(ROOT + "node_modules/three/three.module.js");
const R = (name) => import(ROOT + "world3d/" + name);
const W = (name) => import(ROOT + "world/" + name);
const load = async () => {
  (0, eval)(INLINE);
  // A browser reports a module that will not load and carries on.
  const loaded = await R("main.js").then(() => true, () => false);
  await flush();
  return loaded;
};
const beats = () => calls.filter((c) => c.url === "/world/heartbeat");
const out = (value) => process.stdout.write(JSON.stringify(value) + "\n");
"""


# The trader's shapes are worked out point by point, which takes seconds. The tests that
# do not look at him get flat ones: everything else of him is the shipped code.
FLAT_SHAPES = """
export const skinRaw = (f, lo, hi) => ({
  P: Float32Array.of(...lo, hi[0], lo[1], lo[2], ...hi),
  N: Float32Array.of(0, 0, 1, 0, 0, 1, 0, 0, 1), I: Uint32Array.of(0, 1, 2) });
"""


def _flat_shapes() -> str:
    text = (WORLD3D_MODULE_DIR / "sdf_core.js").read_text()
    found = re.search(r"^export function skinRaw\(", text, re.M)
    assert found, "sdf_core.js has no skinRaw"
    real = text.replace("export function skinRaw(", "function realSkinRaw(", 1)
    return real + FLAT_SHAPES


def run_room3d(
    body: str,
    *,
    config: dict | None = None,
    url: str = THREE_URL,
    modules: dict[str, str | None] | None = None,
    timeout: int = 60,
    trader: bool = False,
) -> Any:
    page = get_page(THREE_URL)
    cfg = json.loads(_part(page, "world-config")) | (config or {})
    with tempfile.TemporaryDirectory(prefix="room3d-") as tmp:
        root = Path(tmp)
        cheap = {} if trader else {"sdf_core.js": _flat_shapes()}
        _sandbox(root, cheap | (modules or {}))
        prelude = _PRELUDE
        for key, value in {
            "__ROOT__": root.as_uri() + "/",
            "__CONFIG__": cfg,
            "__INLINE__": _part(page, "world3d-fallback"),
            "__PAGE__": url,
            "__ADVANCE__": ADVANCE,
        }.items():
            prelude = prelude.replace(key, json.dumps(value), 1)
        script = root / "driver.mjs"
        script.write_text(prelude + body)
        result = subprocess.run(
            [NODE, str(script)], capture_output=True, text=True, timeout=timeout
        )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])
