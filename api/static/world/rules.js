// /world — Pixi-free rules shared by the PixiJS room and any other renderer.
// Moved here, unchanged, from cast.js, scene.js, monitors.js, ambient.js,
// animation.js and swell.js (Sprint 24 T2): expression tables, the reaction
// mirror, the monitor rules, glow geometry, easing, the seeded RNG and the
// swell timings. Nothing in this file touches PIXI, the app, or a layer; the
// DOM is only reached through config.js. Imports its predecessor first to keep
// the original evaluation order (see main.js).

import "./hud.js";
import { WORLD_CONFIG } from "./config.js";

    const REACTIONS = WORLD_CONFIG.reactions;

    // Expression as two axes rather than 19 hand-drawn faces: valence bends
    // the mouth, arousal opens the eyes and lifts the brows. Every mood the
    // reactions registry can emit has an entry (page test enforces it); an
    // unknown one lands on neutral rather than a blank stare.
    const FACE = {
      elated:    { valence:  1.0, arousal: 0.9 },
      relieved:  { valence:  0.7, arousal: 0.2 },
      proud:     { valence:  0.8, arousal: 0.5 },
      eager:     { valence:  0.7, arousal: 0.8 },
      decisive:  { valence:  0.4, arousal: 0.7 },
      focused:   { valence:  0.0, arousal: 0.6 },
      attentive: { valence:  0.1, arousal: 0.5 },
      speaking:  { valence:  0.2, arousal: 0.5 },
      weighing:  { valence: -0.1, arousal: 0.3 },
      idle:      { valence:  0.0, arousal: 0.0 },
      neutral:   { valence:  0.0, arousal: 0.3 },
      surprised: { valence:  0.2, arousal: 1.0 },
      startled:  { valence: -0.2, arousal: 1.0 },
      alert:     { valence:  0.0, arousal: 0.9 },
      anxious:   { valence: -0.5, arousal: 0.8 },
      alarmed:   { valence: -0.7, arousal: 1.0 },
      resigned:  { valence: -0.4, arousal: 0.1 },
      dejected:  { valence: -0.9, arousal: 0.2 },
      grim:      { valence: -0.8, arousal: 0.4 },
      calm:      { valence:  0.1, arousal: 0.2 },
      bullish:   { valence:  0.8, arousal: 0.6 },
      bearish:   { valence: -0.8, arousal: 0.6 },
      panicked:  { valence: -1.0, arousal: 1.0 },
    };

    function faceFor(mood) {
      return FACE[mood];
    }

    // Mirrors world/reactions.reaction_for so the canvas and the server agree
    // on what an event means — the registry itself is injected above.
    function reactionFor(event) {
      let entry = REACTIONS.base[event.event_type] ?? REACTIONS.fallback;
      const payload = event.payload ?? {};
      if (event.event_type === "signal_resolved" && REACTIONS.outcomes[payload.outcome]) {
        entry = REACTIONS.outcomes[payload.outcome];
      } else if (event.event_type === "streak" && REACTIONS.directions[payload.direction]) {
        entry = REACTIONS.directions[payload.direction];
      }
      return entry;
    }

    function historyLine(h) {
      if (!h.total_events) return "";
      // "seen" is deliberate: these are folded over the served window, not the
      // whole table. Overstating them would be the one thing this project
      // refuses to do with its own numbers.
      const parts = [`${h.total_events} events remembered`];
      if (h.longest_streak) {
        parts.push(`longest streak seen ${h.longest_streak.bars} bars`);
      }
      if (h.worst_loss) {
        parts.push(
          `worst loss seen ${(h.worst_loss.realized_return * 100).toFixed(2)}%`);
      }
      if (h.outages) parts.push(`${h.outages} outages`);
      return parts.join(" · ");         /* set via .text: payloads are data */
    }

    const MONITOR_RULES = WORLD_CONFIG.monitor_rules;
    // The rule-reading functions themselves - barsThatFit, isDrawable and
    // staleAlpha. `test_monitors.py` runs these three, as served, in node and
    // compares every answer with world/monitors.py, so the page and the server
    // cannot drift on how many candles fit or when a screen is too old to be
    // believed. `barsThatFit` and `isDrawable` work at the rules' own cell
    // (the cast's 4px grid), not at the page's `CELL`.
    function barsThatFit(widthPx) {
      const usable = widthPx - 2 * MONITOR_RULES.pad_cells * MONITOR_RULES.cell;
      const pitch = (MONITOR_RULES.body_cells + MONITOR_RULES.gap_cells) * MONITOR_RULES.cell;
      return Math.max(0, Math.floor(usable / pitch));
    }
    function isDrawable(rect) {
      return rect.w >= MONITOR_RULES.min_width && rect.h >= MONITOR_RULES.min_height
        && barsThatFit(rect.w) >= MONITOR_RULES.min_bars;
    }
    function staleAlpha(ageSeconds) {
      return ageSeconds > MONITOR_RULES.stale_after_seconds ? MONITOR_RULES.stale_alpha : 1;
    }

    // The tubes' glow: a fixed, room-local accent (the theme's own accent, pinned
    // by test_glow_color_matches_the_shared_accent).
    const GLOW_COLOR = 0xf0b90b;

    // How much wider than the glass its glow spreads.
    const GLOW_SPREAD = 1.8;

    function glowShapes(rect, tubes) {
      const inside = tubes.filter((t) => t.x >= rect.x && t.x <= rect.x + rect.w);
      if (!inside.length) {
        return [{ x: rect.x + rect.w / 2, y: rect.y + rect.h / 2, w: rect.w, h: rect.h }];
      }
      return inside.map((t) => {
        const half = Math.min(t.width * GLOW_SPREAD / 2, t.x - rect.x, rect.x + rect.w - t.x);
        const top = Math.max(rect.y, t.base_y - t.height - t.width / 2);
        const bottom = Math.min(rect.y + rect.h, t.base_y + t.width / 2);
        return { x: t.x, y: (top + bottom) / 2, w: 2 * half, h: bottom - top };
      });
    }

    // The pressure tubes (T10: moved here from room.js and ambient.js so the
    // PixiJS room and the three.js room read ONE rule). A present symbol is
    // never an empty tube: the fill is 190 px at pressure 0 and grows 70 px per
    // unit of |pressure|, capped at the painted housing (`maxHeight`).
    const PILLAR_MIN_PX = 190;
    const PILLAR_PX_PER_PRESSURE = 70;
    // How much of the painted glass shows through the fill.
    const PILLAR_ALPHA = 0.85;
    function pillarHeight(pressure, maxHeight) {
      return Math.min(
        PILLAR_MIN_PX + Math.abs(Number(pressure) || 0) * PILLAR_PX_PER_PRESSURE,
        maxHeight);
    }
    // One cell of gap every two cells: a block per 2 * CELL of height.
    function pillarBlocks(height, cell) {
      return Math.floor(height / (cell * 2));
    }

    // Room-local scale from the eased `lift` (0 at tier 0, ~0.22 at tier 3)
    // to a visible additive alpha. Deliberately not a copy of the ramp
    // itself — retuning this number changes only the tube glow, never the
    // theme vars block or the overlays that read `room_light` directly
    // (KI-019's family).
    const GLOW_LIFT_TO_ALPHA = 3;
    function glowAlpha(lift) {
      return Math.min(1, lift * GLOW_LIFT_TO_ALPHA);
    }
    // ~4 s to cross the ramp: a swell you can watch arrive, not a cut.
    function easeLight(current, target, dt) {
      return current + (target - current) * Math.min(1, dt / 4);
    }

    // Motion curves. `Math.sin(p * PI)` — a symmetric bump — is what every
    // animation here used, and a symmetric curve is most of what makes
    // procedural motion read as procedural: bodies gather before they move and
    // settle after they arrive. These are applied **per animation**, not as a
    // blanket substitution: `anticipate` and `snap` deliberately return
    // negative values, and several animations feed the curve straight into a
    // scale, where a big enough negative would drive it through zero — the bug
    // `turn` already shipped once. Ranges are noted for that reason.
    const EASE = {
      // -0.18 .. 1 — gathers downward before it rises.
      anticipate: (p) => (p < 0.22
        ? -0.18 * Math.sin((p / 0.22) * Math.PI)
        : Math.sin(((p - 0.22) / 0.78) * Math.PI)),
      // -0.15 .. 1 — hits hard in the first sixth, then rings down to nothing.
      snap: (p) => (p < 0.16
        ? Math.sin((p / 0.16) * (Math.PI / 2))
        : Math.cos(((p - 0.16) / 0.84) * Math.PI * 1.5) * Math.exp(-(p - 0.16) * 3.4)),
      // 0 .. 1 — arrives fast and hangs there. A body that drops doesn't bounce.
      settle: (p) => 1 - Math.pow(1 - Math.sin(p * Math.PI), 2),
    };

    const ANIM_DURATION = {
      sleep: 4.0, idle: 3.2, talk: 1.6, wave: 1.4, flicker: 1.0, cheer: 1.2,
    };

    function rng32(seed) {
      let s = seed >>> 0;
      return () => {
        s = (s + 0x6d2b79f5) >>> 0;
        let t = Math.imul(s ^ (s >>> 15), 1 | s);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
      };
    }

    // --- the painted city's blinking window lights (Task 14, shared in S24 T12)
    // A light is a rect measured over painted glass. Each fades on its own
    // period and phase; a shared clock would pulse the skyline in unison. The
    // floor of the fade is dim, not zero: a light that vanishes entirely reads
    // as a rendering glitch. Both rooms import these four; neither restates.
    const AMBIENT_LIGHT_MIN_ALPHA = 0.12;

    // An entry without a usable colour or size degrades that ONE light to unlit.
    function ambientLightValid(light) {
      return !!(light && /^#[0-9a-fA-F]{6}$/.test(light.colour || "")
        && light.w > 0 && light.h > 0);
    }

    function ambientLightPeriod(light) {
      return light.period > 0 ? light.period : 4;
    }

    // `i` is the light's index among the VALID entries, so a reload is
    // reproducible and no two lights start in lockstep.
    function ambientLightPhase(i) {
      return rng32(i + 1)();
    }

    // `t` is the room's running clock in seconds.
    function ambientLightAlpha(t, period, phase) {
      const u = 0.5 + 0.5 * Math.sin((t / period + phase) * Math.PI * 2);
      return AMBIENT_LIGHT_MIN_ALPHA + (1 - AMBIENT_LIGHT_MIN_ALPHA) * u;
    }

    const SWELL_TIER = 3;
    const SWELL_PUSH = 0.055;      // 5.5%: a push-in, not a zoom
    const SWELL_PUSH_S = 0.7;
    const SWELL_HOLD_S = 2.6;
    const SWELL_DECAY_S = 1.8;
    // The floor between two swells. Without it a burst of tier-3 events reads
    // as a strobe, and the room's biggest moment becomes its most annoying one
    // — the dwell guard the director already has, applied to the camera.
    const SWELL_FLOOR_S = 20;
    const CALLOUT_LEAD_S = 0.18;   // the body moves first; the words land after

    function swellEase(x) {
      const t = Math.max(0, Math.min(1, x));
      return t * t * (3 - 2 * t);
    }

    function swellHeadline(event) {
      // Derived from the type, not a second copy of overlay_events.html's
      // HEADLINES map — two hand-kept copies of one vocabulary is how KI-019
      // happened, and a headline that drifts between two surfaces of the same
      // stream is worse than a plain one. Short by construction, which is also
      // what keeps it inside its box (KI-031).
      return (event.event_type || "").replace(/_/g, " ");
    }

    // The candle arithmetic both rooms share: bars -> the rectangles to fill, in
    // draw order (wick, then body, bar by bar), in plate pixels, plus the stale
    // alpha. Pure: `cell` and `snap` come from the caller (world/tiers.js).
    // Nothing to draw (too small, no bars, a flat span) is an empty list.
    function candleLayout(screen, bars, now, cell, snap) {
      const none = { rects: [], alpha: 1, drawn: false };
      if (!isDrawable(screen)) return none;
      if (!bars || !bars.length) return none;
      const shown = bars.slice(-barsThatFit(screen.w));
      const top = Math.max(...shown.map((b) => b.high));
      const bottom = Math.min(...shown.map((b) => b.low));
      const span = top - bottom;
      if (!(span > 0)) return none;          // a flat span would divide by zero
      const newest = Date.parse(shown[shown.length - 1].timestamp);
      const alpha = staleAlpha((now - newest) / 1000);
      const pad = MONITOR_RULES.pad_cells * cell;
      const pitch = (MONITOR_RULES.body_cells + MONITOR_RULES.gap_cells) * cell;
      const plotH = screen.h - 2 * pad;
      const yOf = (price) => snap(screen.y + pad + (top - price) / span * plotH);
      const rects = [];
      shown.forEach((bar, i) => {
        const x = snap(screen.x + pad + i * pitch);
        const up = bar.close >= bar.open;
        const bodyTop = yOf(Math.max(bar.open, bar.close));
        const bodyBottom = yOf(Math.min(bar.open, bar.close));
        rects.push({ x: x + cell, y: yOf(bar.high), w: cell,
                     h: yOf(bar.low) - yOf(bar.high), up });
        rects.push({ x, y: bodyTop, w: MONITOR_RULES.body_cells * cell,
                     h: Math.max(cell, bodyBottom - bodyTop), up });
      });
      return { rects, alpha, drawn: true };
    }

export {
  REACTIONS, FACE, faceFor, reactionFor, historyLine, MONITOR_RULES, barsThatFit,
  isDrawable, staleAlpha, glowShapes, PILLAR_ALPHA, pillarHeight, pillarBlocks,
  GLOW_LIFT_TO_ALPHA, GLOW_COLOR, glowAlpha, easeLight, rng32, EASE, ANIM_DURATION, SWELL_TIER,
  AMBIENT_LIGHT_MIN_ALPHA, ambientLightValid, ambientLightPeriod, ambientLightPhase,
  ambientLightAlpha, candleLayout,
  SWELL_PUSH, SWELL_PUSH_S, SWELL_HOLD_S, SWELL_DECAY_S, SWELL_FLOOR_S,
  CALLOUT_LEAD_S, swellEase, swellHeadline,
};
