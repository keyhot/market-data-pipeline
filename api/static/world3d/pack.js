// /world in three.js: a finished body of the trader as one ArrayBuffer, small enough to keep fifty of them and to hand over from a worker.
// No three.js. Vertices are welded into one list sorted by material, so a material number per vertex
// says which part of him it belongs to. Positions are 16-bit integers on one grid for the whole body
// (the body is about 1.6 m across: a step of 25 micrometres), normals are 16-bit and normalized, indices are 16-bit.
// Layout, widest type first so every view is aligned:
//   points f32 x3 | position i16 x3 | normal i16 x3 | index u16 | vertex material u8 | point material u8
const pad = (n) => (n + 3) & ~3;
/** The views onto a buffer, from the counts in its header. */
export function layout(h) {
  const o = {}; let at = 0; for (const [k, bytes] of [['pts', h.np * 12], ['P', h.nv * 6], ['N', h.nv * 6], ['I', h.nt * 6], ['vm', h.nv], ['pm', h.np]]) { o[k] = at; at += pad(bytes); } o.size = at; return o;
}
export const views = (h, buf) => { const o = layout(h); return { pts: new Float32Array(buf, o.pts, h.np * 3), P: new Int16Array(buf, o.P, h.nv * 3), N: new Int16Array(buf, o.N, h.nv * 3), I: new Uint16Array(buf, o.I, h.nt * 3), vm: new Uint8Array(buf, o.vm, h.nv), pm: new Uint8Array(buf, o.pm, h.np) }; };

/** `g` is what trader_core's makeBody returns. Gives `{ head, buf }`; the head is plain data. */
export function pack(g) {
  const parts = g.parts.map((p, i) => [p, i]).sort((a, b) => a[0].mat - b[0].mat || a[1] - b[1]).map((x) => x[0]), pts = g.pts.map((p, i) => [p, i]).sort((a, b) => a[0].mat - b[0].mat || a[1] - b[1]).map((x) => x[0]);
  const nv = parts.reduce((s, p) => s + p.raw.P.length / 3, 0), nt = parts.reduce((s, p) => s + p.raw.I.length / 3, 0), np = pts.length;
  if (nv > 65535) throw new Error('a body with ' + nv + ' vertices does not fit 16-bit indices');
  const P = new Float32Array(nv * 3), N = new Float32Array(nv * 3), lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9]; let v = 0;
  for (const { raw, matrix: e } of parts) for (let i = 0; i < raw.P.length; i += 3, v++) {
    const x = raw.P[i], y = raw.P[i + 1], z = raw.P[i + 2], a = raw.N[i], b = raw.N[i + 1], c = raw.N[i + 2];
    if (e) { P[v * 3] = e[0] * x + e[4] * y + e[8] * z + e[12]; P[v * 3 + 1] = e[1] * x + e[5] * y + e[9] * z + e[13]; P[v * 3 + 2] = e[2] * x + e[6] * y + e[10] * z + e[14];
      N[v * 3] = e[0] * a + e[4] * b + e[8] * c; N[v * 3 + 1] = e[1] * a + e[5] * b + e[9] * c; N[v * 3 + 2] = e[2] * a + e[6] * b + e[10] * c; } else { P.set(raw.P.subarray(i, i + 3), v * 3); N.set(raw.N.subarray(i, i + 3), v * 3); }
    for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], P[v * 3 + k]); hi[k] = Math.max(hi[k], P[v * 3 + k]); } }
  const c = lo.map((a, k) => (a + hi[k]) / 2), step = Math.max(...hi.map((a, k) => a - lo[k])) / 2 / 32767 * 1.0001; // one step for all three axes
  const head = { spec: g.spec, place: g.place, nv, nt, np, c, step, lo, hi, anchor: g.anchor, ms: g.ms, insts: g.insts.map((i) => [i.prim, i.mat, i.matrix]), inkOrder: [...new Set(g.pts.map((p) => p.mat))] };
  const buf = new ArrayBuffer(layout(head).size), V = views(head, buf);
  for (let i = 0; i < nv * 3; i++) { V.P[i] = Math.round((P[i] - c[i % 3]) / step); const l = Math.hypot(N[i - i % 3], N[i - i % 3 + 1], N[i - i % 3 + 2]) || 1; V.N[i] = Math.round(N[i] / l * 32767); }
  let base = 0, t = 0; for (const { raw } of parts) { for (let i = 0; i < raw.I.length; i++) V.I[t++] = raw.I[i] + base; base += raw.P.length / 3; }
  v = 0; for (const { raw, mat } of parts) { const n = raw.P.length / 3; V.vm.fill(mat, v, v + n); v += n; }
  pts.forEach((p, i) => { V.pts.set(p.q, i * 3); V.pm[i] = p.mat; });
  return { head, buf };
}
