// /world in three.js: which of the 58 colours (colours.js) every material takes at each of
// eight steps of light.
import { THREE } from "./kit.js";
import { PAL } from "./colours.js";

export { PAL };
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
