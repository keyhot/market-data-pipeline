// /world in three.js: the weather outside the window. Python decides it (`data.room.weather`:
// {kind, intensity, wind}); here is what each kind looks like, that it comes and goes slowly,
// and when lightning may come. hours.js turns it into colours, fall.js draws what falls.

// Seconds: about 95% of a change is done after three times this, so one takes a quarter of a minute.
export const EASE = 5;

// [at intensity 0, at intensity 1]
//   cover  how much of the sky is cloud       flat   how much that hides the hour's colours
//   gloom  how much darker it all is          thick  how thick the mist is, 1 on a clear night
//   high   how far up the mist reaches        rain, snow  how much of it falls
//   wet    how wet the roofs are              lies   how much snow lies on them
const KINDS = {
  clear: {},
  haze: { cover: [.35, .5], flat: [.3, .6], thick: [1.8, 2.7], high: [.6, 1] },
  rain: { cover: [.55, 1], flat: [.4, .9], gloom: [.1, .55], thick: [1.15, 1.5], high: [.15, .4], rain: [.3, 1], wet: [.7, 1] },
  snow: { cover: [.7, .95], flat: [.6, .9], gloom: [0, .1], thick: [1.3, 2.2], high: [.3, .7], snow: [.45, 1], lies: [.6, 1] },
  storm: { cover: [1, 1], flat: [.8, 1], gloom: [.75, 1], thick: [1.2, 1.4], high: [.2, .3], rain: [.9, 1], wet: [1, 1], storm: [1, 1] },
};
const REST = { cover: .2, flat: 0, gloom: 0, thick: 1, high: 0, rain: 0, snow: 0, wet: 0, lies: 0, storm: 0, wind: 0 };
// Water and snow go more slowly than they come.
const SLOW = { wet: 3, lies: 2 };

const share = (value) => { const n = Number(value); return n > 0 ? Math.min(1, n) : 0; };

/** Python's weather as one set of numbers. What cannot be read is a clear, still sky. */
export function lookOf(weather) {
  const kind = typeof weather?.kind === "string" && Object.hasOwn(KINDS, weather.kind) ? weather.kind : null;
  const look = { ...REST }, t = kind ? share(weather.intensity) : 0;
  for (const [name, [low, high]] of Object.entries(KINDS[kind] ?? {})) look[name] = low + (high - low) * t;
  if (kind) look.wind = share(weather.wind);
  return look;
}

/** One number on its way to another: the same for the weather and for the hour. */
export function ease(now, want, dt, seconds = EASE) {
  const next = now + (want - now) * (1 - Math.exp(-dt / seconds));
  return Math.abs(next - want) < .004 ? want : next;
}

export function makeWeather() {
  const now = { ...REST };
  let want = null;
  return {
    now,
    /** Python's weather. The first one is there at once, later ones ease in. */
    update(told) {
      const first = want === null;
      want = lookOf(told);
      if (first) Object.assign(now, want);
    },
    /** At once. */
    rest(told) { want = lookOf(told); Object.assign(now, want); },
    /** -> whether anything changed. */
    tick(dt) {
      if (!want) return false;
      let moved = false;
      for (const name of Object.keys(REST)) if (now[name] !== want[name]) {
        now[name] = ease(now[name], want[name], dt, EASE * (want[name] < now[name] ? SLOW[name] ?? 1 : 1));
        moved = true;
      }
      return moved;
    },
  };
}

// Viewer safety. Lightning is a slow light in one cloud: two of them are at least 8 seconds
// apart, each takes 0.9 s to come up, and it reaches `REACH` pixels, never the whole window; its
// tones (`bolt` in hours.js) are two or three steps above the cloud's, not white.
export const LIGHTNING = { rise: .9, hold: .25, fall: 2.4, apart: [9, 24], first: 4 };
export const REACH = 62;

/** -> {tick(dt, storm)}: how bright it is now, 0 to 1; `at`, its column and row. */
export function makeLightning(random) {
  const { rise, hold, fall, apart, first } = LIGHTNING, at = [800, 60], smooth = (t) => t * t * (3 - 2 * t);
  let wait = first, age = Infinity, power = 0;
  return {
    at,
    tick(dt, storm) {
      // Timed from the START of the last one, whatever the weather does meanwhile.
      wait -= dt;
      age += dt;
      if (wait <= 0 && storm > .6) {
        wait = apart[0] + (apart[1] - apart[0]) * random();
        age = 0;
        power = .65 + .35 * random();
        at[0] = Math.round(705 + 195 * random());
        at[1] = Math.round(48 + 40 * random());
      }
      if (age >= rise + hold + fall) return 0;
      return power * (age < rise ? smooth(age / rise) : 1 - smooth(Math.max(0, age - rise - hold) / fall));
    },
  };
}
