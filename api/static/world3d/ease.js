// /world in three.js: two curves everything that moves here shares.
export const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
/** 0 to 1, starting and arriving at a standstill. */
export const smooth = (x) => { const t = clamp(x, 0, 1); return t * t * t * (t * (6 * t - 15) + 10); };
