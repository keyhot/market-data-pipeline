// /world in three.js: the shapes behind sdf.js with no three.js in it, so a Web Worker can load it.
// Soft bodies as signed distance functions, meshed once with surface nets.
const { hypot, min, max, abs, sin, exp, sqrt } = Math;
export const smin = (a, b, k) => { const h = max(k - abs(a - b), 0) / k; return min(a, b) - h * h * k * 0.25; };
/** capsule whose radius goes from ra to rb */
export const limb = (a, b, ra, rb) => { const bx = b[0] - a[0], by = b[1] - a[1], bz = b[2] - a[2], bb = bx * bx + by * by + bz * bz;
  return (x, y, z) => { const px = x - a[0], py = y - a[1], pz = z - a[2]; const t = max(0, min(1, (px * bx + py * by + pz * bz) / bb));
    const qx = px - bx * t, qy = py - by * t, qz = pz - bz * t; return sqrt(qx * qx + qy * qy + qz * qz) - (ra + (rb - ra) * t); }; };
/** ellipsoid with its own axes */
export const egg = (c, r, ax = [1, 0, 0], ay = [0, 1, 0], az = [0, 0, 1]) => { const k0 = min(r[0], r[1], r[2]); return (x, y, z) => {
  const px = x - c[0], py = y - c[1], pz = z - c[2];
  const u = (px * ax[0] + py * ax[1] + pz * ax[2]) / r[0], v = (px * ay[0] + py * ay[1] + pz * ay[2]) / r[1], w = (px * az[0] + py * az[1] + pz * az[2]) / r[2];
  return (sqrt(u * u + v * v + w * w) - 1) * k0; }; };
export const rbox = (c, h, r, ax = [1, 0, 0], ay = [0, 1, 0], az = [0, 0, 1]) => (x, y, z) => {
  const px = x - c[0], py = y - c[1], pz = z - c[2];
  const u = abs(px * ax[0] + py * ax[1] + pz * ax[2]) - h[0] + r, v = abs(px * ay[0] + py * ay[1] + pz * ay[2]) - h[1] + r, w = abs(px * az[0] + py * az[1] + pz * az[2]) - h[2] + r;
  const a = max(u, 0), b = max(v, 0), d = max(w, 0); return sqrt(a * a + b * b + d * d) + min(max(u, v, w), 0) - r; };
export const blend = (k, ...f) => (x, y, z) => { let d = f[0](x, y, z); for (let i = 1; i < f.length; i++) d = smin(d, f[i](x, y, z), k); return d; };
export const fold = (c, dir, freq, amp, rad) => (x, y, z) => { const px = x - c[0], py = y - c[1], pz = z - c[2]; return amp * sin((px * dir[0] + py * dir[1] + pz * dir[2]) * freq) * exp(-(px * px + py * py + pz * pz) / (rad * rad)); };
export const plus = (f, ...g) => (x, y, z) => { let d = f(x, y, z); if (d < 0.06) for (const k of g) d += k(x, y, z); return d; };
export { sqrt };
export const smax = (a, b, k) => -smin(-a, -b, k);
/** a crease or ridge along a line a-b: amp > 0 raises the cloth, < 0 digs in */
export const ridge = (a, b, w, amp) => { const bx = b[0] - a[0], by = b[1] - a[1], bz = b[2] - a[2], bb = bx * bx + by * by + bz * bz || 1e-9, iw = 1 / (w * w);
  return (x, y, z) => { const px = x - a[0], py = y - a[1], pz = z - a[2]; const u = (px * bx + py * by + pz * bz) / bb, t = max(0, min(1, u));
    const qx = px - bx * t, qy = py - by * t, qz = pz - bz * t, r = (qx * qx + qy * qy + qz * qz) * iw; return r > 6 ? 0 : -amp * exp(-r) * (1 - 0.75 * (2 * t - 1) * (2 * t - 1)); }; };

/** `most`: thin the mesh to about that many triangles; the light still comes from the exact shape, or from a calmer one, `lit` */
export function skinRaw(f, lo, hi, s, most = 0, lit = f) {
  const n = [0, 1, 2].map((i) => Math.ceil((hi[i] - lo[i]) / s) + 1), [nx, ny, nz] = n;
  const g = new Float32Array(nx * ny * nz), B = 4, reach = B * s * 0.87 + 0.022;
  for (let bz = 0; bz < nz; bz += B) for (let by = 0; by < ny; by += B) for (let bx = 0; bx < nx; bx += B) { // only blocks near the surface are worth sampling finely
    const ez = min(bz + B, nz), ey = min(by + B, ny), ex = min(bx + B, nx), m = f(lo[0] + (bx + B / 2) * s, lo[1] + (by + B / 2) * s, lo[2] + (bz + B / 2) * s), far = abs(m) > reach;
    for (let z = bz; z < ez; z++) for (let y = by; y < ey; y++) for (let x = bx; x < ex; x++) g[x + nx * (y + ny * z)] = far ? m : f(lo[0] + x * s, lo[1] + y * s, lo[2] + z * s); }
  const id = new Int32Array(g.length).fill(-1), P = [], I = [], v = new Float64Array(8); const at = (x, y, z) => x + nx * (y + ny * z);
  for (let z = 0; z < nz - 1; z++) for (let y = 0; y < ny - 1; y++) for (let x = 0; x < nx - 1; x++) {
    const i0 = x + nx * (y + ny * z), j = nx * ny; // most cells have all eight corners on one side: find out before doing anything else
    const m = (g[i0] < 0 ? 1 : 0) | (g[i0 + 1] < 0 ? 2 : 0) | (g[i0 + nx] < 0 ? 4 : 0) | (g[i0 + nx + 1] < 0 ? 8 : 0) | (g[i0 + j] < 0 ? 16 : 0) | (g[i0 + j + 1] < 0 ? 32 : 0) | (g[i0 + j + nx] < 0 ? 64 : 0) | (g[i0 + j + nx + 1] < 0 ? 128 : 0);
    if (m === 0 || m === 255) continue;
    let c = 0, sx = 0, sy = 0, sz = 0; for (let k = 0; k < 8; k++) v[k] = g[at(x + (k & 1), y + ((k >> 1) & 1), z + (k >> 2))];
    for (let a = 0; a < 8; a++) for (let b = 1; b < 8; b <<= 1) { const e = a | b; if (e === a || (v[a] < 0) === (v[e] < 0)) continue; const t = v[a] / (v[a] - v[e]);
      sx += (a & 1) + (b === 1 ? t : 0); sy += ((a >> 1) & 1) + (b === 2 ? t : 0); sz += (a >> 2) + (b === 4 ? t : 0); c++; }
    id[at(x, y, z)] = P.length / 3; const X = lo[0] + (x + sx / c) * s, Y = lo[1] + (y + sy / c) * s, Z = lo[2] + (z + sz / c) * s;
    P.push(X, Y, Z);
  }
  const quad = (a, b, c, d, fl) => { if (a < 0 || b < 0 || c < 0 || d < 0) return; fl ? I.push(a, b, c, a, c, d) : I.push(a, c, b, a, d, c); };
  for (let z = 1; z < nz - 1; z++) for (let y = 1; y < ny - 1; y++) for (let x = 1; x < nx - 1; x++) { const o = g[at(x, y, z)] < 0;
    if (o !== g[at(x + 1, y, z)] < 0) quad(id[at(x, y - 1, z - 1)], id[at(x, y, z - 1)], id[at(x, y, z)], id[at(x, y - 1, z)], o);
    if (o !== g[at(x, y + 1, z)] < 0) quad(id[at(x - 1, y, z - 1)], id[at(x - 1, y, z)], id[at(x, y, z)], id[at(x, y, z - 1)], o);
    if (o !== g[at(x, y, z + 1)] < 0) quad(id[at(x - 1, y - 1, z)], id[at(x, y - 1, z)], id[at(x, y, z)], id[at(x - 1, y, z)], o); }
  if (most && I.length / 3 > most) return finish(...thin(P, I, most), f, s * 1.25, lit);
  return finish(new Float32Array(P), I, f, s * 1.25, lit);
}
/** put every corner back on the surface and take the light direction from the formula */
function finish(P, I, f0, h, lit) {
  const N = new Float32Array(P.length);
  for (let i = 0; i < P.length; i += 3) for (let k = 0; k < 2; k++) { const f = k ? lit : f0, x = P[i], y = P[i + 1], z = P[i + 2]; let a = f(x + h, y, z) - f(x - h, y, z), b = f(x, y + h, z) - f(x, y - h, z), c = f(x, y, z + h) - f(x, y, z - h); const l = hypot(a, b, c) || 1; a /= l; b /= l; c /= l;
    if (k) { N[i] = a; N[i + 1] = b; N[i + 2] = c; } else { const d = max(-.004, min(.004, f(x, y, z))) * .8; P[i] -= a * d; P[i + 1] -= b * d; P[i + 2] -= c * d; } }
  return { P, N, I: P.length / 3 < 65536 ? new Uint16Array(I) : new Uint32Array(I) };
}
/** Edge collapse by quadric error (Garland and Heckbert), in rising passes instead of a queue. */
function thin(P0, I0, most) {
  const nv = P0.length / 3, nt = I0.length / 3, P = Float64Array.from(P0), T = Int32Array.from(I0), Q = new Float64Array(nv * 10), E = new Float64Array(nt * 4), Nn = new Float64Array(nt * 3), gone = new Uint8Array(nt), dirty = new Uint8Array(nt);
  const own = Array.from({ length: nv }, () => []); for (let i = 0; i < nt * 3; i++) own[T[i]].push(i / 3 | 0);
  const nrm = (a, b, c, o, k) => { const ux = P[b * 3] - P[a * 3], uy = P[b * 3 + 1] - P[a * 3 + 1], uz = P[b * 3 + 2] - P[a * 3 + 2], vx = P[c * 3] - P[a * 3], vy = P[c * 3 + 1] - P[a * 3 + 1], vz = P[c * 3 + 2] - P[a * 3 + 2]; const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx, l = hypot(x, y, z) || 1; o[k] = x / l; o[k + 1] = y / l; o[k + 2] = z / l; };
  for (let t = 0; t < nt; t++) { nrm(T[t * 3], T[t * 3 + 1], T[t * 3 + 2], Nn, t * 3); const a = Nn[t * 3], b = Nn[t * 3 + 1], c = Nn[t * 3 + 2], p = T[t * 3] * 3, d = -(a * P[p] + b * P[p + 1] + c * P[p + 2]), q = [a * a, a * b, a * c, a * d, b * b, b * c, b * d, c * c, c * d, d * d]; for (let k = 0; k < 3; k++) { const o = T[t * 3 + k] * 10; for (let i = 0; i < 10; i++) Q[o + i] += q[i]; } }
  const at = [0, 0, 0], q = new Float64Array(10), cost = (x, y, z) => q[0] * x * x + 2 * q[1] * x * y + 2 * q[2] * x * z + 2 * q[3] * x + q[4] * y * y + 2 * q[5] * y * z + 2 * q[6] * y + q[7] * z * z + 2 * q[8] * z + q[9];
  const best = (u, v) => { const a = u * 3, b = v * 3; for (let i = 0; i < 10; i++) q[i] = Q[u * 10 + i] + Q[v * 10 + i]; const mx = (P[a] + P[b]) / 2, my = (P[a + 1] + P[b + 1]) / 2, mz = (P[a + 2] + P[b + 2]) / 2; const e0 = cost(P[a], P[a + 1], P[a + 2]), e1 = cost(P[b], P[b + 1], P[b + 2]), e2 = cost(mx, my, mz); const e = min(e0, e1, e2);
    if (e === e2) { at[0] = mx; at[1] = my; at[2] = mz; } else { const s = e === e0 ? a : b; at[0] = P[s]; at[1] = P[s + 1]; at[2] = P[s + 2]; } return abs(e) + 1e-7 * hypot(P[a] - P[b], P[a + 1] - P[b + 1], P[a + 2] - P[b + 2]); };
  const rate = (t) => { const o = t * 4, a = T[t * 3], b = T[t * 3 + 1], c = T[t * 3 + 2]; E[o] = best(a, b); E[o + 1] = best(b, c); E[o + 2] = best(c, a); E[o + 3] = min(E[o], E[o + 1], E[o + 2]); };
  for (let t = 0; t < nt; t++) rate(t);
  const flips = (u, v, x, y, z) => { for (const t of own[u]) { if (gone[t]) continue; const o = t * 3, k = T[o] === u ? 0 : T[o + 1] === u ? 1 : 2, a = T[o + (k + 1) % 3], b = T[o + (k + 2) % 3]; if (a === v || b === v) continue;
    let ax = P[a * 3] - x, ay = P[a * 3 + 1] - y, az = P[a * 3 + 2] - z, bx = P[b * 3] - x, by = P[b * 3 + 1] - y, bz = P[b * 3 + 2] - z; const la = hypot(ax, ay, az) || 1, lb = hypot(bx, by, bz) || 1; ax /= la; ay /= la; az /= la; bx /= lb; by /= lb; bz /= lb; if (abs(ax * bx + ay * by + az * bz) > .995) return true;
    const cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx, l = hypot(cx, cy, cz) || 1; if ((cx * Nn[o] + cy * Nn[o + 1] + cz * Nn[o + 2]) / l < .25) return true; } return false; };
  let left = nt;
  for (let pass = 0; pass < 90 && left > most; pass++) { dirty.fill(0); const lim = 2e-10 * (pass + 3) ** 4;
    for (let t = 0; t < nt && left > most; t++) { if (gone[t] || dirty[t] || E[t * 4 + 3] > lim) continue;
      for (let k = 0; k < 3; k++) { if (E[t * 4 + k] > lim) continue; const u = T[t * 3 + k], v = T[t * 3 + (k + 1) % 3]; best(u, v); const [x, y, z] = at; if (flips(u, v, x, y, z) || flips(v, u, x, y, z)) continue;
        P[u * 3] = x; P[u * 3 + 1] = y; P[u * 3 + 2] = z; for (let i = 0; i < 10; i++) Q[u * 10 + i] += Q[v * 10 + i];
        const keep = []; for (const w of own[u]) if (!gone[w]) { const o = w * 3; if (T[o] === v || T[o + 1] === v || T[o + 2] === v) { gone[w] = 1; left--; } else keep.push(w); }
        for (const w of own[v]) if (!gone[w]) { const o = w * 3; for (let i = 0; i < 3; i++) if (T[o + i] === v) T[o + i] = u; keep.push(w); } own[u] = keep; own[v] = [];
        for (const w of keep) { nrm(T[w * 3], T[w * 3 + 1], T[w * 3 + 2], Nn, w * 3); rate(w); dirty[w] = 1; } break; } } }
  const id = new Int32Array(nv).fill(-1), p = [], ix = []; for (let t = 0; t < nt; t++) if (!gone[t]) for (let k = 0; k < 3; k++) { const v = T[t * 3 + k]; if (id[v] < 0) { id[v] = p.length / 3; p.push(P[v * 3], P[v * 3 + 1], P[v * 3 + 2]); } ix.push(id[v]); }
  return [new Float32Array(p), ix];
}
