// /world in three.js: the canvas, the loop and its failure guards. What is drawn on it is
// the room's affair (renderer.js).
//
// The loop is the only place that counts frames, and it counts a frame only
// after a picture was finished on a live WebGL context. The heartbeat reports that
// count, so a stopped, throwing or context-less loop cannot look alive
// (KI-046). Every guard ends in `onFail(reason)`, once, with the loop stopped.

import { LinearSRGBColorSpace, NoToneMapping, WebGLRenderer } from "three";

export const FRAME_MS = 1000 / 30;
// A frame may come this much early and still be drawn. Without the slack a
// 30 fps source with a little jitter would miss frames. `due` moves by whole
// periods, so the slack does not raise the average rate.
const EARLY_MS = 12;
// Longer than this without a picture, by the wall clock, is a gap (OBS stops drawing a page
// whose scene is not on program, KI-082; a laptop sleeps): the room's own clock stood still
// and the world's did not. A slow machine or a context being restored takes less.
export const AWAY_MS = 5000;
const MAX_DT = 0.1;
const BAD_FRAMES = 3;
const LOG_CAP = 10;
const RESTORE_MS = 5000;
// Seconds without a new frame, counted by a 1 s timer and not by the clock,
// so waking from suspend is not mistaken for a stall.
const STALL_CHECKS = 15;
// Fewer frames than this in one of those checks, in so many checks running, is a room
// nobody can watch: what a CPU rasteriser makes of it. A minute outlasts a start, a
// story and a busy machine. No frame at all is not slow but stalled, or a source that
// OBS has paused, and starts the count again.
const SLOW_FRAMES = 10, SLOW_CHECKS = 60;

// Names a CPU rasteriser gives itself.
const SOFTWARE = /swiftshader|llvmpipe|softpipe|software|basic render/i;

// -> the renderer's name if it draws on the CPU, else null. Asked again when a lost
// context comes back: after a crash of its GPU process Chromium may restore it on one.
function softwareName(context) {
  const info = context.getExtension("WEBGL_debug_renderer_info");
  const name = String(
    context.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : context.RENDERER));
  return SOFTWARE.test(name) ? name : null;
}

function roomError(reason, message) {
  return Object.assign(new Error(message), { roomReason: reason });
}

export function makeWebGLRenderer(canvas) {
  const context = canvas.getContext("webgl2", {
    alpha: false, antialias: false, depth: false, stencil: false,
    powerPreference: "high-performance",
  });
  if (!context) throw roomError("no-webgl", "WebGL2 is not available");
  const name = softwareName(context);
  if (name) throw roomError("software", "software WebGL: " + name);
  // The kept room is stored in it. Without it every picture is black, and no error says so.
  if (!context.getExtension("EXT_color_buffer_float")) throw roomError("no-webgl", "no float render targets");
  return new WebGLRenderer({ canvas, context });
}

/** `size`: {width, height} in pixels; the page shows each of them as a sharp square. */
export function createStage({ mount, size, makeRenderer = makeWebGLRenderer, onFail }) {
  const canvas = document.createElement("canvas");
  canvas.style.cssText =
    "display:block;width:100%;height:100%;object-fit:contain;image-rendering:pixelated";
  const renderer = makeRenderer(canvas);
  // The palette's bytes in, the same bytes out.
  renderer.outputColorSpace = LinearSRGBColorSpace;
  renderer.toneMapping = NoToneMapping;
  renderer.setPixelRatio(1);
  // The only place the drawn size is set. Not the window's.
  renderer.setSize(size.width, size.height, false);
  renderer.info.autoReset = false;       // a picture is drawn in many passes
  // three.js does not throw when a shader does not link: it leaves out what needed it,
  // frame after frame. It asks once per program, so what it found is kept here until
  // the loop acts on it. A lost context links nothing and proves nothing.
  let broken = null;
  renderer.debug.onShaderError = (gl, program, ...shaders) => {
    if (gl.isContextLost()) return;
    broken = ["shader does not link", gl.getProgramInfoLog(program),
              ...shaders.map((shader) => gl.getShaderInfoLog(shader))].filter(Boolean).join(": ");
    if (logged++ < LOG_CAP) console.error("room:", broken);
  };
  let logged = 0;

  const ticks = [], pictures = [], restores = [], returns = [];
  let afterNext = [];
  let running = false;
  let failed = false;
  let frames = 0;
  let badFrames = 0;
  let due = 0;
  let last = null;
  let seconds = 0;                     // the room's own clock: it stands still while nothing is drawn
  let drawnAt = 0;                     // when the last picture was drawn, by the wall clock
  let request = 0;
  let lost = false;
  let restoreTimer = null;
  let stallTimer = null;
  let seenFrames = 0;
  let quietChecks = 0;
  let slowChecks = 0;
  let pulse = false;
  let pulsePending = false;

  function fail(reason) {
    if (failed) return;
    failed = true;
    stop();
    onFail(reason);
  }

  function frame(now) {
    if (!running) return;
    // Asked for first, so an exception below cannot end the loop.
    request = requestAnimationFrame(frame);
    if (now < due - EARLY_MS) return;
    due = now - due > FRAME_MS ? now + FRAME_MS : due + FRAME_MS;
    const dt = last === null ? 0 : Math.min((now - last) / 1000, MAX_DT);
    last = now;
    // three.js returns from render() in silence on a lost context.
    if (lost || renderer.getContext().isContextLost()) return;
    const gap = Date.now() - drawnAt;
    drawnAt += gap;
    try {
      if (gap > AWAY_MS) for (const back of returns) back(gap);
      renderer.info.reset();
      for (const tick of ticks) tick(dt);
      seconds += dt;
      for (const picture of pictures) picture(seconds);
      if (broken) { fail("render-error"); return; }
    } catch (error) {
      if (logged++ < LOG_CAP) console.error("room frame failed", error);
      if (++badFrames >= BAD_FRAMES) fail("render-error");
      return;
    }
    badFrames = 0;
    frames++;
    const callbacks = afterNext;
    afterNext = [];
    for (const callback of callbacks) callback();
  }

  // OBS stops animation frames for a source whose scene is off program
  // (KI-082), and so does a browser for a hidden tab. That is not a broken
  // room, and Pixi would not draw there either. So a second, separate
  // animation frame says whether the browser is drawing at all; only a browser
  // that draws while this loop does not counts against the loop.
  function checkStall() {
    const browserDraws = pulse, drawn = frames - seenFrames;
    seenFrames = frames;
    pulse = false;
    if (!pulsePending) {
      pulsePending = true;
      requestAnimationFrame(() => { pulse = true; pulsePending = false; });
    }
    const slow = drawn > 0 && drawn < SLOW_FRAMES && !lost && !document.hidden;
    slowChecks = slow ? slowChecks + 1 : 0;
    if (slowChecks >= SLOW_CHECKS) { fail("slow"); return; }
    if (lost || !browserDraws || drawn) {
      quietChecks = 0;
      return;
    }
    if (++quietChecks >= STALL_CHECKS) {
      fail(frames === 0 ? "no-first-frame" : "stalled");
    }
  }

  function start() {
    if (running || failed) return;
    running = true;
    drawnAt = Date.now();              // a page may open while its scene is not on program
    request = requestAnimationFrame(frame);
    stallTimer = setInterval(checkStall, 1000);
  }

  function stop() {
    running = false;
    cancelAnimationFrame(request);
    clearInterval(stallTimer);
    clearTimeout(restoreTimer);
  }

  // three.js listens too, first: it asks the browser to restore the context
  // and rebuilds its own state before `lost` is cleared here.
  canvas.addEventListener("webglcontextlost", () => {
    lost = true;
    clearTimeout(restoreTimer);
    if (!failed) restoreTimer = setTimeout(() => fail("context-lost"), RESTORE_MS);
  });
  canvas.addEventListener("webglcontextrestored", () => {
    clearTimeout(restoreTimer);
    if (failed) return;
    if (softwareName(renderer.getContext())) { fail("software"); return; }
    // Everything the room keeps on the GPU is gone. Making it again may take a second,
    // in one go: no check runs meanwhile, so none can mistake it for a stall.
    try {
      for (const restore of restores) restore(seconds);
    } catch (error) {
      console.error("room: not restored", error);
      fail("render-error");
      return;
    }
    lost = false;
  });
  mount.appendChild(canvas);

  return {
    renderer, start, stop,
    onTick(fn) { ticks.push(fn); },
    // `fn(seconds)` draws the picture.
    onPicture(fn) { pictures.push(fn); },
    // `fn(ms)`: after a gap of so long the next picture is about to be drawn.
    onReturn(fn) { returns.push(fn); },
    // Whether nothing is being drawn at the moment.
    away: () => running && Date.now() - drawnAt > AWAY_MS,
    // `fn(seconds)` makes again what a lost GPU context took along.
    onRestore(fn) { restores.push(fn); },
    // Runs `fn` once, after the next frame that was really drawn.
    afterFrame(fn) { afterNext.push(fn); },
    stats() {
      const { render, memory } = renderer.info;
      return {
        frames, running, width: canvas.width, height: canvas.height,
        calls: render.calls, triangles: render.triangles,
        geometries: memory.geometries, textures: memory.textures,
      };
    },
  };
}
