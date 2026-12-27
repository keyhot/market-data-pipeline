// /world in three.js: how the city outside is built. It has a camera of its own that looks
// straight ahead, so upright lines stay upright and a thing can be placed by the pixel of the
// 960x480 picture it should appear at, and by how far away it is.
//
//   solids     flat-coloured faces, one mesh for each colour
//   dots       single pixels with a depth (windows, edges, cables, signs), one a pixel
//   live       dots that change or move; the shader below works out where they are
//
// Distances: near roofs 45-62, middle row 85-120, main towers 130-260, far ones 420-660, sky
// 900. The mist and the outlines (CITY in shaders.js) go by the same numbers.
import { THREE, V, rng } from "./kit.js";
import { mat } from "./material.js";
import { IDX } from "./palette.js";
import { TONE } from "./shaders.js";

// The horizon's row, the column straight ahead, the focal length in pixels, the eye's height.
export const HORIZON = 172;
const AHEAD = 785, FOCAL = 816, EYE = 16;
// The window's columns and rows with a little to spare: nothing is drawn outside of it.
export const VIEW = { left: 655, right: 930, top: 20, bottom: 290 };
export const at = (x, y, d) => V((x - AHEAD) / FOCAL * d, EYE + (HORIZON - y) / FOCAL * d, -d);
const column = (p) => AHEAD + FOCAL * p.x / -p.z, row = (p) => HORIZON - FOCAL * (p.y - EYE) / -p.z;
/** How far away the ground is in this row, `up` units above the street. */
export const ground = (y, up = 0) => (EYE - up) * FOCAL / (y - HORIZON);

export function cityCamera() {
  const c = new THREE.PerspectiveCamera(), n = 2, k = n / FOCAL;
  c.near = n; c.far = 1000;
  c.position.set(0, EYE, 0);
  c.updateMatrixWorld();
  c.projectionMatrix.makePerspective(-AHEAD * k, (960 - AHEAD) * k, HORIZON * k, (HORIZON - 480) * k, n, 1000);
  c.projectionMatrixInverse.copy(c.projectionMatrix).invert();
  return c;
}

// What a live dot does (`how`), and what p, q and r mean for it.
export const BLINK = 0,    // on for the share r of every p seconds, q shifts it; else the second colour
  FLICKER = 1,             // one of its two colours, a new one p times a second
  STEAM = 2,               // rises r pixels in p seconds, leaning to the right
  FRAME = 3,               // seen while picture q of r is on, p seconds each
  RIDE = 4,                // goes with vehicle p (traffic.js)
  STREAM = 5,              // runs from its place to `to` in p seconds
  PACE = 6,                // walks r pixels and back in p seconds, seen between columns to[0], to[1]
  DUSK = 7;                // a window that is only lit when more than the share q of all are (hours.js, `busy`)

export class City {
  constructor(seed) {
    this.random = rng(seed);
    this.faces = new Map();
    this.dots = new Map();
    this.live = [];
  }
  chance(p) { return this.random() < p; }
  pick(list) { return list[Math.floor(this.random() * list.length)]; }

  // ---- solids
  face(points, colour) {
    if (!(colour in IDX)) throw new Error(`no colour ${colour}`);
    if (!this.faces.has(colour)) this.faces.set(colour, []);
    const to = this.faces.get(colour);
    for (let i = 2; i < points.length; i++) for (const p of [points[0], points[i - 1], points[i]]) to.push(p.x, p.y, p.z);
  }
  /** A flat shape facing us, by its corner pixels [x, y, x, y, ...]. */
  flat(d, colour, ...xy) {
    const points = [];
    for (let i = 0; i < xy.length; i += 2) points.push(at(xy[i], xy[i + 1], d));
    this.face(points, colour);
  }

  // ---- dots
  /** One pixel. Of two in one place the nearer stays, of two as near the later. */
  dot(x, y, d, colour, halo = false) {
    x = Math.floor(x); y = Math.floor(y);
    if (!colour || x < VIEW.left || x > VIEW.right || y < VIEW.top || y > VIEW.bottom) return;
    if (!(colour in IDX)) throw new Error(`no colour ${colour}`);
    const key = y * 960 + x, was = this.dots.get(key);
    if (!was || d <= was.d) this.dots.set(key, { x, y, d, colour, halo });
  }
  bar(x, y, w, h, d, colour) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) this.dot(x + i, y + j, d, colour); }
  /** A line one pixel wide between two points of the world. */
  line(a, b, colour, near = .995) {
    const x0 = column(a), y0 = row(a), x1 = column(b), y1 = row(b);
    const n = Math.max(1, Math.ceil(Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0))));
    for (let i = 0; i <= n; i++) {
      const s = i / n, d = 1 / ((1 - s) / -a.z + s / -b.z);
      this.dot(x0 + (x1 - x0) * s, y0 + (y1 - y0) * s, d * near, colour);
    }
  }
  /** A hanging cable from pixel to pixel, `sag` pixels deep in the middle. */
  cable(x0, y0, d0, x1, y1, d1, sag, colour) {
    let last = null;
    for (let x = x0; x <= x1; x++) {
      const s = (x - x0) / (x1 - x0), y = Math.floor(y0 + (y1 - y0) * s + sag * 4 * s * (1 - s)), d = d0 + (d1 - d0) * s;
      for (let k = Math.min(y, last ?? y); k <= Math.max(y, last ?? y); k++) if (k !== last || k === y) this.dot(x, k, d, colour);
      last = y;
    }
  }
  /** A picture made of letters, each a colour of `key`; a space is nothing. */
  art(x, y, d, rows, key) {
    rows.forEach((line, j) => [...line].forEach((c, i) => { if (key[c]) this.dot(x + i, y + j, d, key[c]); }));
  }
  /** Light in the mist round a strong sign: every second pixel, then every fourth. By day it is not seen. */
  halo(x, y, w, h, d, colour, by = 4) {
    for (let j = -by; j < h + by; j++) for (let i = -by; i < w + by; i++) {
      const out = Math.hypot(Math.max(0, -i, i - w + 1), Math.max(0, -j, j - h + 1)), X = x + i, Y = y + j;
      if (out === 0 || out > by) continue;
      if (out <= by * .5 ? (X + Y) % 2 === 0 : X % 2 === 0 && Y % 2 === 0) this.dot(X, Y, d, colour, true);
    }
  }

  // ---- what moves
  alive(x, y, d, how, p, q, r, colour, other = null, to = [0, 0, 0]) {
    if (!(colour in IDX) || (other && !(other in IDX))) throw new Error(`no colour ${colour} ${other}`);
    this.live.push({ x: Math.floor(x), y: Math.floor(y), d, how, p, q, r, colour, other, to });
  }
  blink(x, y, d, period = 4, colour = "r5", other = "r3") { this.alive(x, y, d, BLINK, period, this.random(), .4, colour, other); }

  // ---- for the renderer
  scene() {
    const scene = new THREE.Scene(), by = new Map();
    const add = (Kind, list, colour, halo = false) => {
      const g = new THREE.BufferGeometry(), p = new Float32Array(list);
      g.setAttribute("position", new THREE.BufferAttribute(p, 3));
      g.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(p.length), 3));
      const o = new Kind(g, mat("navy", { glow: colour, noedge: 1 }));
      if (halo) o.material.uniforms.uCode.value += 128;
      o.frustumCulled = false;
      scene.add(o);
    };
    for (const [colour, list] of this.faces) add(THREE.Mesh, list, colour);
    for (const { x, y, d, colour, halo } of this.dots.values()) {
      const key = colour + (halo ? "~" : "");
      if (!by.has(key)) by.set(key, []);
      by.get(key).push(...at(x + .5, y + .5, d).toArray());
    }
    for (const [key, list] of by) add(THREE.Points, list, key.slice(0, 2), key.length > 2);
    return scene;
  }
  /** All live dots in one draw. `vehicles`: how many RIDE numbers there are. */
  life(vehicles) {
    const list = [...this.live].sort((a, b) => b.d - a.d), n = list.length, g = new THREE.BufferGeometry();
    const put = (name, size, of) => {
      const data = new Float32Array(n * size);
      list.forEach((o, i) => data.set(of(o), i * size));
      g.setAttribute(name, new THREE.BufferAttribute(data, size));
    };
    put("position", 3, (o) => [o.x, o.y, o.d]);
    put("aHow", 4, (o) => [o.how, o.p, o.q, o.r]);
    put("aTo", 3, (o) => o.to);
    put("aCol", 2, (o) => [IDX[o.colour], o.other ? IDX[o.other] : -1]);
    const points = new THREE.Points(g, new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: LIFE_VERT(vehicles),
      fragmentShader: LIFE, depthTest: false, depthWrite: false,
      uniforms: { uT: { value: 0 }, uRide: { value: new Float32Array(vehicles) }, tZ: { value: null }, ...TONE_UNIFORMS } }));
    points.frustumCulled = false;
    return points;
  }
}

// What the shaders of the city and of what lives in it share; the renderer gives them their values.
const TONE_UNIFORMS = { tPal: null, tHour: null, uAir: null, uBusy: null, uDrift: null };
// Whole pixels only, and the palette only. What is behind a building is left out by comparing
// with the kept depths of the city.
const LIFE_VERT = (vehicles) => `
  in vec4 aHow; in vec3 aTo; in vec2 aCol; uniform float uT, uBusy, uRide[${vehicles}]; flat out float vD, vC;
  float hash(float n){ return fract(sin(n*12.9898)*43758.5453); }
  void main(){
    vec3 at=position; float p=aHow.y, q=aHow.z, r=aHow.w, c=aCol.x; int how=int(aHow.x+.5);
    if(how==${BLINK}){ if(fract(uT/p+q)>=r||(p>60.&&fract(q*7.3)>uBusy)) c=aCol.y; }
    else if(how==${FLICKER}){ if(hash(floor(uT*p)+q*97.)>.55) c=aCol.y; }
    else if(how==${STEAM}){ float a=fract(uT/p+q); at.y-=floor(a*r); at.x+=floor(a*a*r*.45+sin(a*5.+q*6.)*1.2); if(a>.55) c=aCol.y; if(a>.8&&hash(floor(a*12.)+q*50.)>.5) c=-1.; }
    else if(how==${FRAME}){ if(abs(mod(floor(uT/p),r)-q)>.5) c=-1.; }
    else if(how==${RIDE}){ at.x+=uRide[int(p+.5)]; }
    else if(how==${STREAM}){ float d=mix(at.z,aTo.z,fract(uT/p+q)); at=vec3(floor(mix(at.xy,aTo.xy,(1./d-1./at.z)/(1./aTo.z-1./at.z))),d); if(fract(q*37.)>uBusy+.3) c=-1.; }
    else if(how==${PACE}){ at.x+=floor(abs(fract(uT/p+q)*2.-1.)*r); if(at.x<aTo.x||at.x>aTo.y) c=-1.; }
    else if(how==${DUSK}){ if(uBusy<=q) c=-1.; }
    vC=c; vD=at.z; gl_PointSize=1.; gl_Position=c<-.5?vec4(2.,2.,2.,1.):vec4((at.x+.5)/480.-1.,1.-(at.y+.5)/240.,0.,1.); }`;
const LIFE = `precision highp float; precision highp int; out vec4 o; uniform sampler2D tZ; flat in float vD, vC;
  ${TONE}
  void main(){ ivec2 c=ivec2(gl_FragCoord.xy); float z=texelFetch(tZ,c,0).z; if(z<0.&&z>-vD) discard;
    o=vec4(texelFetch(tPal,ivec2(tone(int(vC+.5),vD,vec2(float(c.x),479.-float(c.y))),0),0).rgb,1.); }`;

/**
 * A building's own measure: its front edge stands at column `x`, `d` away. `a` runs along the
 * left face and `b` along the right one, both in pixels as seen; heights are the rows they
 * have at the front edge. `turn` above 1 turns the left face away from us and the right one
 * towards us; `deep` makes both run away faster.
 */
export class Block {
  constructor(city, { x, d, turn = 1, deep = 1.7 }) {
    Object.assign(this, { city, x, d, u: d / FOCAL, l: deep * turn, r: deep / turn });
    // Its own chance, from where it stands: one more building changes no window of another.
    city.random = rng(Math.round(x * 31 + d * 7));
  }
  p(a, b, y) {
    const { u } = this;
    return V((this.x - AHEAD) * u + (b - a) * u, EYE + (HORIZON - y) * u, -(this.d + (a * this.l + b * this.r) * u));
  }
  /** From a0 to a1 and b0 to b1; `top` is one row or four, [a0 b0, a1 b0, a0 b1, a1 b1]. */
  box(a0, a1, b0, b1, top, bottom, [l, r, t]) {
    const [f, le, ri, ba] = Array.isArray(top) ? top : [top, top, top, top], p = (a, b, y) => this.p(a, b, y), { city } = this;
    city.face([p(a0, b1, bottom), p(a1, b1, bottom), p(a1, b1, ba), p(a0, b1, ri)], l);
    city.face([p(a1, b0, bottom), p(a1, b1, bottom), p(a1, b1, ba), p(a1, b0, le)], r);
    city.face([p(a0, b0, bottom), p(a1, b0, bottom), p(a1, b0, le), p(a0, b0, f)], l);
    city.face([p(a0, b0, bottom), p(a0, b1, bottom), p(a0, b1, ri), p(a0, b0, f)], r);
    city.face([p(a0, b0, f), p(a1, b0, le), p(a1, b1, ba), p(a0, b1, ri)], t);
  }
  /** Four sides up to a point. */
  spire(a0, a1, b0, b1, top, bottom, [l, r]) {
    const tip = this.p((a0 + a1) / 2, (b0 + b1) / 2, top), c = [[a0, b0], [a1, b0], [a1, b1], [a0, b1]].map(([a, b]) => this.p(a, b, bottom));
    [r, l, r, l].forEach((colour, i) => { const k = (i + 3) % 4; this.city.face([c[k], c[i], tip], colour); });
  }
  /** Round, by its middle and half width; `tones` from the left side to the right one. */
  drum(a, b, r0, r1, top, bottom, tones, roof = null, n = 18) {
    const o = this.p(a, b, top), k = this.u, h = (y) => EYE + (HORIZON - y) * k;
    const ring = (r, y) => Array.from({ length: n + 1 }, (_, i) => V(o.x + Math.cos(i / n * Math.PI * 2) * r * k, h(y), o.z + Math.sin(i / n * Math.PI * 2) * r * k));
    const lo = ring(r1, bottom), hi = ring(r0, top);
    for (let i = 0; i < n; i++) {
      const side = Math.cos((i + .5) / n * Math.PI * 2);
      this.city.face([lo[i], lo[i + 1], hi[i + 1], hi[i]], tones[Math.min(tones.length - 1, Math.floor((side + 1) / 2 * tones.length))]);
    }
    if (roof) this.city.face(hi.slice(0, n), roof);
  }
  line(from, to, colour, near) { this.city.line(this.p(...from), this.p(...to), colour, near); }
  /** Something thin on a roof: a mast, a post. -> its tip [column, row, distance]. */
  mast(a, b, y, h, colour) {
    this.line([a, b, y], [a, b, y - h], colour);
    const tip = this.p(a, b, y - h);
    return [column(tip), row(tip), -tip.z * .99];
  }
  seen(a, b, y) { const p = this.p(a, b, y); return [Math.floor(column(p)), Math.floor(row(p)), -p.z * .994]; }
  left(a0 = 0, a1 = 20, b = 0) { return new Wall(this, a0, a1, b, true); }
  right(b0 = 0, b1 = 20, a = 0) { return new Wall(this, b0, b1, a, false); }
}

// What an unlit window looks like as built.
const EVENING = new Set(["k3", "k4", "a2", "a3", "b2"]);
/** One face of a building, to be drawn on by pixels that follow its slant. */
export class Wall {
  constructor(block, from, to, off, left) {
    this.city = block.city;
    this.block = block;
    this.p = left ? (s, y) => block.p(s, off, y) : (s, y) => block.p(off, s, y);
    const a = this.p(from, 0), b = this.p(to, 0);
    [this.x0, this.x1] = [column(a), column(b)].sort((m, n) => m - n).map(Math.round);
    Object.assign(this, { a, dx: b.x - a.x, dz: b.z - a.z });
  }
  /** Distance of the face in this column. */
  far(x) {
    const k = (x + .5 - AHEAD) / FOCAL, { a, dx, dz } = this, s = (-k * a.z - a.x) / (dx + k * dz);
    return -(a.z + s * dz);
  }
  /** The row in column x of what is in row `y` at the front edge. */
  row(x, y) { return Math.floor(HORIZON - (HORIZON - y) * this.block.d / this.far(x) + .001); }
  dot(x, y, colour, lift = .997) { if (x >= this.x0 && x < this.x1) this.city.dot(x, this.row(x, y), this.far(x) * lift, colour); }
  /** w x h pixels, each column in its own row of the slant. */
  bar(x, y, w, h, colour, lift) { for (let i = 0; i < w; i++) for (let j = 0; j < h; j++) this.dot(x + i, y + j, colour, lift); }
  /** A line along the whole face. */
  rule(y, colour, lift) { this.bar(this.x0, y, this.x1 - this.x0, 1, colour, lift); }
  art(x, y, rows, key, lift) { rows.forEach((line, j) => [...line].forEach((c, i) => { if (key[c]) this.dot(x + i, y + j, key[c], lift); })); }
  /** A dark window that somebody lights at dusk: seen only while the hour is busy (hours.js). */
  later(x, y, w, h, i, c) {
    const chance = Math.abs(Math.sin(i * 12.9 + c * 78.2 + this.x0) * 43758.5) % 1;
    if (chance > .2) return;
    for (let k = 0; k < w; k++) for (let j = 0; j < h; j++) {
      const X = x + k, Y = this.row(X, y + j);
      if (X >= this.x0 && X < this.x1) this.city.alive(X, Y, this.far(X) * .996, DUSK, 0, 1 + chance * 3, 0, chance < .06 ? "b6" : chance < .12 ? "w7" : "w6");
    }
  }
  /**
   * Windows: every `gx` columns and `gy` rows one of w x h pixels, from row `top` to `bottom`.
   * `lit(row, column, rows)` says the colour; null leaves the wall.
   */
  windows({ top, bottom, gx = 3, gy = 4, w = 1, h = 1, margin = 1, evening = true }, lit) {
    const n = Math.floor((this.x1 - this.x0 - margin * 2 + gx - w) / gx);
    if (n < 1) return;
    const x = this.x0 + Math.floor((this.x1 - this.x0 - (n - 1) * gx - w + 1) / 2);
    for (let i = 0, y = top; y < bottom; i++, y += gy) {
      const line = lit(i, n);
      for (let c = 0; c < n; c++) {
        this.bar(x + c * gx, y, w, h, line[c]);
        if (evening && EVENING.has(line[c])) this.later(x + c * gx, y, w, h, i, c);
      }
    }
  }
}

/**
 * Who is still up: a function for `windows`. A floor is dark, all lit (`full`), or lit in
 * runs of neighbours that share one tone; `on` is the share of runs that are lit.
 */
export function people(city, { on = .3, run = 3, full = .05, dark = .3, tones = ["b6"], off = null }) {
  let busy = city.random();
  return (i, n) => {
    // Lit floors come in bunches: how busy it is wanders from floor to floor.
    busy = Math.max(0, Math.min(1, busy + (city.random() - .5) * .7));
    const kind = city.random(), share = on * (.35 + busy * 1.5);
    if (kind < full) return new Array(n).fill(city.pick(tones));
    const line = new Array(n).fill(off);
    if (kind < full + dark) return line;
    for (let c = 0; c < n;) {
      const long = 1 + Math.floor(city.random() * run), tone = city.chance(share) ? city.pick(tones) : off;
      for (let k = 0; k < long && c < n; k++, c++) line[c] = tone;
    }
    return line;
  };
}
