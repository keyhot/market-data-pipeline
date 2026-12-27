// /world in three.js: soft bodies, given as a distance to their surface and turned into a
// mesh once.
import { THREE } from "./kit.js";
const { hypot, min, max, abs, sqrt } = Math;
const smin = (a, b, k) => {
  const h = max(k - abs(a - b), 0) / k; return min(a, b) - h * h * k * 0.25;
};
/** capsule whose radius goes from ra to rb */
export const limb = (a, b, ra, rb) => {
  const bx = b[0] - a[0], by = b[1] - a[1], bz = b[2] - a[2], bb = bx * bx + by * by + bz * bz;
  return (x, y, z) => {
    const px = x - a[0], py = y - a[1], pz = z - a[2];
    const t = max(0, min(1, (px * bx + py * by + pz * bz) / bb));
    return hypot(px - bx * t, py - by * t, pz - bz * t) - (ra + (rb - ra) * t); }; };
/** ellipsoid with its own axes */
export const egg = (c, r, ax = [1, 0, 0], ay = [0, 1, 0], az = [0, 0, 1]) => (x, y, z) => {
  const px = x - c[0], py = y - c[1], pz = z - c[2];
  const u = (px * ax[0] + py * ax[1] + pz * ax[2]) / r[0],
    v = (px * ay[0] + py * ay[1] + pz * ay[2]) / r[1],
    w = (px * az[0] + py * az[1] + pz * az[2]) / r[2];
  const k = hypot(u, v, w); return (k - 1) * min(r[0], r[1], r[2]) * (k < 1 ? 1 : 1); };
export const blend = (k, ...f) => (x, y, z) => {
  let d = f[0](x, y, z); for (let i = 1; i < f.length; i++) d = smin(d, f[i](x, y, z), k); return d;
};

// `skin` asks the shape for its distance at every point of a grid. Most of the grid is far
// from the surface, so a whole block of it is skipped when its middle is farther away than
// its corners reach. FAR allows for shapes that claim a little more than the true distance.
const BLOCK = 4, FAR = 1.35, FOLDS = 0.06;

/** The surface of `f` between the corners `lo` and `hi`, in steps of `s` metres. */
export function skin(f, lo, hi, s) {
  const [nx, ny, nz] = [0, 1, 2].map((i) => Math.ceil((hi[i] - lo[i]) / s) + 1);
  const g = new Float32Array(nx * ny * nz), half = (BLOCK - 1) / 2;
  const reach = sqrt(3) * (half + 1) * s * FAR + FOLDS;
  for (let Z = 0; Z < nz; Z += BLOCK) for (let Y = 0; Y < ny; Y += BLOCK) for (let X = 0; X < nx; X += BLOCK) {
    const middle = f(lo[0] + (X + half) * s, lo[1] + (Y + half) * s, lo[2] + (Z + half) * s), far = abs(middle) > reach;
    for (let z = Z; z < min(nz, Z + BLOCK); z++) for (let y = Y; y < min(ny, Y + BLOCK); y++) {
      let i = X + nx * (y + ny * z);
      for (let x = X; x < min(nx, X + BLOCK); x++) g[i++] = far ? middle : f(lo[0] + x * s, lo[1] + y * s, lo[2] + z * s);
    }
  }
  const id = new Int32Array(g.length).fill(-1), P = [], N = [], I = [];
  const at = (x, y, z) => x + nx * (y + ny * z);
  for (let z = 0; z < nz - 1; z++) for (let y = 0; y < ny - 1; y++) for (let x = 0; x < nx - 1; x++) {
    let c = 0, sx = 0, sy = 0, sz = 0, m = 0; const v = [];
    for (let k = 0; k < 8; k++) {
      const q = g[at(x + (k & 1), y + ((k >> 1) & 1), z + (k >> 2))]; v.push(q); if (q < 0) m |= 1 << k;
    }
    if (m === 0 || m === 255) continue;
    for (let a = 0; a < 8; a++) for (let b = 1; b < 8; b <<= 1) {
      const e = a | b;
      if (e === a || (v[a] < 0) === (v[e] < 0)) continue;
      const t = v[a] / (v[a] - v[e]);
      sx += (a & 1) + (b === 1 ? t : 0);
      sy += ((a >> 1) & 1) + (b === 2 ? t : 0);
      sz += (a >> 2) + (b === 4 ? t : 0);
      c++;
      }
    id[at(x, y, z)] = P.length / 3;
    const X = lo[0] + (x + sx / c) * s, Y = lo[1] + (y + sy / c) * s, Z = lo[2] + (z + sz / c) * s,
      h = s * 0.6;
    P.push(X, Y, Z);
    let a = f(X + h, Y, Z) - f(X - h, Y, Z), b = f(X, Y + h, Z) - f(X, Y - h, Z),
      d = f(X, Y, Z + h) - f(X, Y, Z - h);
    const l = hypot(a, b, d) || 1;
    N.push(a / l, b / l, d / l);
  }
  const quad = (a, b, c, d, fl) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    fl ? I.push(a, b, c, a, c, d) : I.push(a, c, b, a, d, c);
  };
  for (let z = 1; z < nz - 1; z++) for (let y = 1; y < ny - 1; y++) for (let x = 1; x < nx - 1; x++) {
    const o = g[at(x, y, z)] < 0;
    if (o !== g[at(x + 1, y, z)] < 0) quad(id[at(x, y - 1, z - 1)], id[at(x, y, z - 1)],
      id[at(x, y, z)], id[at(x, y - 1, z)], o);
    if (o !== g[at(x, y + 1, z)] < 0) quad(id[at(x - 1, y, z - 1)], id[at(x - 1, y, z)],
      id[at(x, y, z)], id[at(x, y, z - 1)], o);
    if (o !== g[at(x, y, z + 1)] < 0) quad(id[at(x - 1, y - 1, z)], id[at(x, y - 1, z)],
      id[at(x, y, z)], id[at(x - 1, y, z)], o);
    }
  const G = new THREE.BufferGeometry();
  G.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  G.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3));
  G.setIndex(I);
  return G;
}
