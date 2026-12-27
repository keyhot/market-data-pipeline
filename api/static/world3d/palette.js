// /world in three.js: the 58 colours of the whole picture, and for every material which
// of them it takes at each of eight steps of light. No other colour is ever drawn.
import { THREE } from "./kit.js";

export const PAL = {
  k0: '#080c16', k1: '#0e1420', k2: '#141b28', k3: '#1a2331', k4: '#222d3d', k5: '#2c394a', k6: '#3a4a5b', k7: '#52667a',
  t2: '#10242e', t3: '#16333d', t4: '#1b464e', t5: '#256264', t6: '#3cada6', t7: '#86dcd0',
  w2: '#1f1a22', w3: '#30272b', w4: '#4a3833', w5: '#6e4f3c', w6: '#a3703f', w7: '#e7a552', w8: '#ffdf9c',
  b2: '#1b2b3e', b3: '#274058', b4: '#38566f', b5: '#4f7489', b6: '#739bab',
  s2: '#4b2f35', s3: '#7d4e49', s4: '#b0735f', s5: '#d79c80',
  h2: '#2c1f22', h3: '#4c3530',
  g2: '#122821', g3: '#1d4231', g4: '#2f6540', g5: '#549150',
  r3: '#5b2630', r5: '#c94f4f', r6: '#ff8273',
  o3: '#5a3329', o4: '#8d5238',
  e3: '#39403d', e4: '#5a6158', e5: '#878b77', e6: '#b6b699',
  c1: '#7d97a5', c2: '#cfdfe0',
  // Night air: the steps between b2, b3, b4 and b5. Only the city uses them.
  a2: '#21354b', a3: '#304c67', a4: '#446680',
  // The other hours, outside only (hours.js). p: the violet to rose of dusk, l: the grey
  // lavender before sunrise, d: the light of an overcast day.
  p2: '#2b2b45', p3: '#46395a', p4: '#6e4b66', p5: '#a1616b',
  l4: '#5c6885', l5: '#8a8b9f', d4: '#61879a', d5: '#8fadb6',
};
// The room itself is drawn in the ones before those: a wet floor must not reflect new blues.
export const ROOM_COLOURS = 47;
export const NAMES = Object.keys(PAL);
export const IDX = Object.fromEntries(NAMES.map((n, i) => [n, i]));

// One step paler, for what stands in the mist outside. What is not here stays as it is.
const PALER = "k0 k1 k2 k3 b2 a2 b3 a3 b4 a4".split(" ");
export const AIR = Object.fromEntries([...PALER.slice(1).map((name, i) => [PALER[i], name]), ["k4", "a2"], ["k5", "b3"], ["k6", "b4"], ["k7", "b5"]]);

// [neutral, teal-lit, warm-lit], eight steps each, and a gain
const T = 'k0 k1 t2 t3 t4 t5 t5 t6', W = 'k0 k1 w2 w3 w4 w5 w6 w7';
export const RAMPS = {
  navy: ['k0 k1 k2 k3 k4 k5 k6 k7', T, W, 1],
  dark: ['k0 k0 k1 k2 k3 k4 k5 k6', 'k0 k0 k1 t2 t3 t4 t5 t5', 'k0 k0 k1 w2 w3 w4 w5 w6', 0.8],
  wall: ['k0 k1 k2 k3 k3 k4 k5 k6', 'k0 k1 k2 t2 t3 t4 t4 t5', 'k0 k1 w2 w3 w3 w4 w5 w6', 1],
  cloth: ['k1 k3 b2 b3 b4 b5 b6 b6', 'k1 k3 b2 b3 t5 b5 b6 b6', 'k1 k3 w3 b3 b4 b5 e5 e6', 2.1],
  jeans: ['k0 k2 k3 b2 b2 b3 b4 b5', 'k0 k2 k3 b2 b2 b3 b4 b5', 'k0 k2 w2 w3 b3 b4 e4 e5', 1.0],
  skin: ['k1 h2 s2 s3 s3 s4 s5 s5', 'k1 h2 s2 s3 s3 s4 s5 s5', 'k1 h2 s2 s3 s4 s5 s5 w8', 1.7],
  hair: ['k0 k1 h2 h2 h3 h3 s2 s3', 'k0 k1 h2 h2 h3 h3 s2 s3', 'k0 k1 h2 h2 h3 h3 w5 w5', 1.1],
  leaf: ['k0 g2 g2 g3 g3 g4 g4 g5', 'k0 g2 g2 g3 g3 g4 g4 g5', 'k0 g2 g3 g3 g4 g4 g5 g5', 2.0],
  pot: ['k0 k1 h2 h2 o3 o3 o4 s4', 'k0 k1 h2 h2 o3 o3 o4 s4', 'k0 k1 h2 o3 o3 o4 s4 w7', 1.6],
  paint: ['k0 k2 k4 e3 e4 e4 e5 e6', 'k0 k2 t2 e3 e4 e4 e5 e6', 'k0 k2 w2 e3 e4 e5 e5 e6', 1.02],
  ochre: ['k0 k1 w2 w3 w4 w5 w5 w6', 'k0 k1 w2 w3 w4 w5 w5 w6', 'k0 k1 w2 w3 w4 w5 w6 w7', 1.4],
  steel: ['k0 k1 k3 k4 k5 k6 k7 c1', 'k0 k1 t2 t3 k5 k6 k7 c1', 'k0 k1 w3 w4 w4 w5 w6 w8', 1.3],
};
export const ROWS = Object.keys(RAMPS);
// In the light of the red beacon (glow.js): what the room is built of takes these, the rest its warm ramp.
const RED = 'k0 k1 h2 h2 s2 r3 r3 r3', RED_LIT = ["navy", "dark", "wall", "steel"];

const texture = (data, w, h, type) => {
  const t = new THREE.DataTexture(data, w, h, THREE.RGBAFormat, type);
  t.needsUpdate = true;
  return t;
};
/** The palette as one row of pixels, for the shaders. */
export function paletteTexture() {
  const data = new Uint8Array(NAMES.length * 4);
  NAMES.forEach((name, i) => data.set([...[1, 3, 5].map((k) => parseInt(PAL[name].slice(k, k + 2), 16)), 255], i * 4));
  return texture(data, NAMES.length, 1, THREE.UnsignedByteType);
}
/** The ramps: a row each for neutral, teal, warm and red light; eight steps, then the gain. */
export function rampTexture() {
  const data = new Float32Array(9 * ROWS.length * 4 * 4);
  ROWS.forEach((name, i) => {
    for (let v = 0; v < 4; v++) {
      const steps = (v < 3 ? RAMPS[name][v] : RED_LIT.includes(name) ? RED : RAMPS[name][2]).split(" ");
      for (let s = 0; s < 9; s++) data[((i * 4 + v) * 9 + s) * 4] = s === 8 ? RAMPS[name][3] : IDX[steps[s]];
    }
  });
  return texture(data, 9, ROWS.length * 4, THREE.FloatType);
}
