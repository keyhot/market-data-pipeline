// /world in three.js: what the hour, the weather and an event do to the picture, put together.
// The page tells it what Python said (`tell`, `happens`); the renderer reads the rest: the
// table of colours and the numbers of the window, the light of the lamps, the beacon.
//
// For the characters there is `light` (see `characterLight`): whoever is painted instead of
// lit can follow the room with it.
import { WORLD_CONFIG } from "../world/config.js";
import { rng } from "./kit.js";
import { makeGlow } from "./glow.js";
import { DOTS, HOURS, LOOKS, hourOf, hourTexture, mixed, roomLight, settled, sharesOf } from "./hours.js";
import { ease, makeLightning, makeWeather } from "./weather.js";

const BOLT_STEPS = 5, EVERY = .12;        // how finely lightning moves; seconds between two drawings of the city
const TURN = 40;                          // seconds the window takes from the colours of one hour to the next's
const orbs = HOURS.map((name) => LOOKS[name].at);
const LAMP_OF = ["chart1", "chart2"];
// What the beacon throws, and the strength of the coin's chart and the rack at the most.
const AMBER = [1.7, .62, .1], RED = [1, .03, .03], CHART = 1.5, HURRY = 3;

/**
 * How the room lights a figure, in five numbers, for a figure whose shader does not read the
 * lamps. `level`: 0 on a calm night, up to 1 by day: how many palette steps it goes up, as a
 * share of one. `tint`: -1 cold window light, 0 none, 1 the warm light of dusk. `glow`: 0 to 1, teal from
 * the big charts. `beacon`: 0 to 1, amber, below 0 as much red. `window`: 0 to 1, the violet
 * of a low sun, from the side of the window.
 */
export function characterLight(shares, gloom, glow) {
  const [, dawn, day, dusk] = shares, keep = 1 - .5 * gloom;
  return { level: Math.min(1, (.45 * dawn + day + .5 * dusk) * keep), tint: (dusk + .4 * dawn - day) * keep,
    glow: Math.max(0, ...glow.charts), beacon: glow.red ? -glow.beacon : glow.beacon,
    window: Math.min(1, (dusk + .3 * dawn) * keep) };
}

export function makeAir({ symbols = WORLD_CONFIG.symbols, time = WORLD_CONFIG.time } = {}) {
  const weather = makeWeather(), lightning = makeLightning(rng(91)), glow = makeGlow(symbols), hour = hourTexture();
  let shares = settled(sharesOf(time)), want = shares, known = false;
  let from = hourOf(shares), to = from, turn = 0;     // the hour in the window, the one that comes, 0 to 1 on the way
  let colours = true, dirty = true, since = 0, drift = 0, bolt = 0;
  const air = {
    weather, glow, hour,
    get shares() { return shares; },
    /** What the window wears: {from, to: of HOURS by number, turn: 0 to 1}. */
    get wears() { return { from, to, turn }; },
    /** `data.room` of a state. The first one is there at once; later ones ease in. */
    tell(room) {
      weather.update(room?.weather);
      want = settled(sharesOf(room?.time));
      if (!known) { shares = want; from = to = hourOf(want); turn = 0; colours = true; }
      known = true;
    },
    happens: (event) => glow.happens(event),
    told: () => glow.told(),
    /** What lit the room is long over. */
    over: () => glow.rest(),
    /** This weather and hour at once and nothing going on; without them a calm, clear night, as the approved picture has it. */
    rest(room = null) {
      weather.rest(room?.weather);
      glow.rest();
      shares = want = settled(sharesOf(room?.time));
      drift = bolt = since = turn = 0;
      from = to = hourOf(shares);
      colours = dirty = true;
    },
    tick(dt) {
      if (weather.tick(dt)) colours = true;
      if (shares.some((s, i) => s !== want[i])) {
        shares = shares.map((s, i) => ease(s, want[i], dt));
        const sum = shares.reduce((a, b) => a + b, 0);
        shares = shares.map((s) => s / sum);
        colours = true;
      }
      // Once begun it goes through; what has come meanwhile is next.
      if (from === to) to = hourOf(want, from);
      if (from !== to) {
        const dots = Math.floor(turn * DOTS);
        turn += dt / TURN;
        if (Math.floor(turn * DOTS) !== dots) colours = true;
        if (turn >= 1) { from = to; turn = 0; }
      }
      glow.tick(dt);
      since += dt;
      const was = Math.floor(drift), now = weather.now;
      drift += dt * (.22 + 2.4 * now.wind);
      const lit = Math.round(lightning.tick(dt, now.storm) * BOLT_STEPS) / BOLT_STEPS;
      if (lit !== bolt || Math.floor(drift) !== was) { bolt = lit; dirty = true; }
    },
    /** Set the window's numbers. -> whether the city has to be drawn again. */
    set(u) {
      if (!(dirty || colours) || since < EVERY && since > 0 && known) return false;
      const now = weather.now;
      if (colours) hour.fill(from, to, Math.floor(turn * DOTS), now);
      colours = dirty = false;
      since = 0;
      // At dawn the towers and the sky are two greys: as much mist as at night would melt them into one.
      u.uAir.value.set(1 + (now.thick - 1) * (1 - .6 * shares[1]), 96 - 74 * now.high, 214 - 70 * now.high);
      u.uSky.value.set(now.cover, mixed(shares, (l) => l.stars) * Math.max(0, 1 - now.cover * 1.1 - now.flat), now.flat * .4 + now.high * .6, LOOKS[HOURS[turn < .5 ? from : to]].below ? 1 : -1);
      u.uBusy.value = mixed(shares, (l) => l.busy) + .25 * now.gloom * (1 - shares[0]);
      u.uDrift.value = Math.floor(drift);
      u.uWet.value.set(now.wet, now.lies);
      u.uBolt.value.set(...lightning.at, bolt);
      const [i] = shares.map((s, k) => k).sort((a, b) => shares[b] - shares[a]), [x, y, r] = orbs[i];
      // It rises and sets by growing out of the haze, not by moving.
      u.uOrb.value.set(x, y, Math.round(r * Math.max(0, Math.min(1, shares[i] * 3 - 1.6)) * (now.flat > .55 ? 0 : 1)), i === 0 ? 1 : 2);
      return true;
    },
    /** What every lamp is multiplied with, by name; and the beacon. */
    lamps() {
      const room = roomLight(shares, weather.now.gloom), all = { ...room, desk: [room.desk, room.desk, room.desk] };
      LAMP_OF.forEach((name, i) => { const k = 1 + CHART * (glow.now.charts[i] ?? 0); all[name] = [k, k, k]; });
      return all;
    },
    beacon: () => (glow.now.red ? RED : AMBER).map((v) => v * glow.now.beacon),
    get hurry() { return 1 + (HURRY - 1) * glow.now.rack; },
    /** How hard the draught moves the leaves. */
    get draught() { return Math.max(0, weather.now.wind - .2) / .8; },
    /** What the robot takes of the room's light: old cream paint is the palest thing in here,
     *  and by day it would outshine the screens. One step of its ramp less, then. */
    get paint() { return 1 - .34 * shares[2] * (1 - .5 * weather.now.gloom); },
    get light() { return characterLight(shares, weather.now.gloom, glow.now); },
  };
  return air;
}
