// /world in three.js: the trader's finished bodies as things the renderer can show. A body
// comes packed from the worker (pack.js): whole numbers on one grid, and the number of a
// material at every corner. It goes to the GPU as it is, when it is shown for the first
// time. What the materials are stands in one table that all bodies share.
import { THREE, camera, onY } from "./kit.js";
import { mat, newId } from "./material.js";
import { NONE, Posed } from "./mover.js";
import { views } from "./pack.js";
import { kind, paint } from "./paint.js";
import { MOVER_FRAG } from "./shaders.js";
import { MATERIALS, ONLY, PRIMS } from "./trader_core.js";

const N = MATERIALS.length, GRID = 32767;
const PLACE = `in float aM; uniform mat4 uAt;`;
const VERT = `${PLACE} uniform vec4 uMA[${N}], uMB[${N}]; uniform vec2 uDot; out vec3 vP, vN, vO; flat out vec4 vA; flat out float vNo;
  void main(){ int k = int(aM + .5), m = k % ${ONLY.far}; bool only = k != m; vec4 mv = modelViewMatrix * (uAt * vec4(position, 1.)); vP = mv.xyz; vN = normalMatrix * (mat3(uAt) * normal);
    vO = position; vA = uMA[m]; vNo = uMB[m].x; mv.z += uMB[m].y; gl_Position = projectionMatrix * mv; gl_PointSize = uMB[m].z * (uDot.x > 0. && !(only && uDot.y > 0.) ? ceil(uDot.x / gl_Position.w - .08) : 1.);
    if (only && (k >= ${ONLY.near}) != (uDot.y > 0.)) gl_Position = vec4(2., 2., 2., 1.); }`;
const CAST = `${PLACE} void main(){ gl_Position = projectionMatrix * (modelViewMatrix * (uAt * vec4(position, 1.))); }`;

const make = { torus: (d) => new THREE.TorusGeometry(...d.args).rotateX(d.rotateX), cylinder: (d) => new THREE.CylinderGeometry(...d.args),
  lathe: (d) => new THREE.LatheGeometry(d.pts.map((q) => new THREE.Vector2(...q)), d.seg) };

// The point of the room this pixel shows, as far away as `like` is.
function pointAt(px, py, like) {
  const on = onY(px, py), eye = camera.position, forward = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion);
  on.sub(eye);
  return on.multiplyScalar(like.clone().sub(eye).dot(forward) / on.dot(forward)).add(eye);
}

const within = (v, lo, hi) => (Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : 0);
/** -> {lit(light), near(by), light, body(head, buf), lowest}. `lit({level, tint, glow, beacon, window})` is the one
 *  control of the light painted on him (paint.js); what is missing is 0, as he was drawn. */
export function makeWardrobe() {
  // His materials get their numbers here, so make this after everything that stands still.
  const ids = MATERIALS.map(() => newId()), lowest = ids[0], A = [], B = [];
  const byName = new Map(MATERIALS.map(([name], i) => [name, ids[i]]));
  MATERIALS.forEach(([, ramp, { look, joins, ...o }], i) => {
    const m = mat(ramp, { id: joins ? byName.get(joins) : ids[i], ...(look && { wear: kind(look) }), ...o }), u = m.uniforms;
    A.push(new THREE.Vector4(u.uId.value, u.uCode.value, u.uShift.value, u.uWear.value));
    B.push(new THREE.Vector4(u.uNo.value, u.uBias.value, u.uPt.value, 0));
    m.dispose();
  });
  const light = new THREE.Vector4(0, 0, 0, 0), low = { value: 0 }, dot = { value: new THREE.Vector2() }, prims = Object.fromEntries(Object.entries(PRIMS).map(([name, d]) => [name, make[d.type](d)]));
  const material = (vertexShader, fragmentShader, at, more = {}) => new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, side: THREE.DoubleSide,
    vertexShader, fragmentShader, uniforms: { uAt: { value: at }, uMA: { value: A }, uMB: { value: B }, uHis: { value: light }, uLow: low, uDot: dot }, ...more });
  // One of his bodies is shown at a time, so all share these; `placed` says where it is.
  const grid = new THREE.Matrix4(), place = new THREE.Matrix4(), frag = paint(MOVER_FRAG);
  const skin = material(VERT, frag, grid), dots = material(VERT, frag, place), shade = material(CAST, NONE, grid, { colorWrite: false });

  class Body extends Posed {
    constructor(head, buf) {
      const root = new THREE.Group(), v = views(head, buf), [x, z, turn] = head.place;
      super(root, [root]);
      this.lowest = lowest;
      root.position.set(x, 0, z);
      root.rotation.y = turn;
      // The few shapes that did not travel, on the same grid.
      const more = head.insts.map(([name, m, matrix]) => ({ g: prims[name], m, matrix: new THREE.Matrix4().fromArray(matrix) }));
      const extra = more.reduce((n, { g }) => n + g.attributes.position.count, 0), last = more.reduce((n, { g }) => n + g.index.count, 0);
      const P = new Int16Array((head.nv + extra) * 3), Q = new Int16Array(P.length), M = new Uint8Array(head.nv + extra), I = new Uint16Array(head.nt * 3 + last);
      P.set(v.P); Q.set(v.N); M.set(v.vm); I.set(v.I);
      const p = new THREE.Vector3(), turned = new THREE.Matrix3();
      let k = head.nv, t = head.nt * 3;
      for (const { g, m, matrix } of more) {
        const { position, normal } = g.attributes, base = k;
        turned.getNormalMatrix(matrix);
        for (let i = 0; i < position.count; i++, k++) {
          p.fromBufferAttribute(position, i).applyMatrix4(matrix).toArray().forEach((q, a) => { P[k * 3 + a] = Math.max(-GRID, Math.min(GRID, Math.round((q - head.c[a]) / head.step))); });
          p.fromBufferAttribute(normal, i).applyMatrix3(turned).normalize().toArray().forEach((q, a) => { Q[k * 3 + a] = Math.round(q * GRID); });
          M[k] = m;
        }
        for (let i = 0; i < g.index.count; i++) I[t++] = base + g.index.getX(i);
      }
      const shape = new THREE.BufferGeometry(), only = new THREE.BufferGeometry(), ink = new THREE.BufferGeometry();
      const position = new THREE.BufferAttribute(P, 3, true), aM = new THREE.BufferAttribute(M, 1), index = new THREE.BufferAttribute(I, 1);
      shape.setAttribute("position", position).setAttribute("normal", new THREE.BufferAttribute(Q, 3, true)).setAttribute("aM", aM).setIndex(index);
      only.setAttribute("position", position).setIndex(index);
      ink.setAttribute("position", new THREE.BufferAttribute(v.pts.slice(), 3)).setAttribute("aM", new THREE.BufferAttribute(v.pm.slice(), 1));
      this.put(new THREE.Mesh(shape, skin));
      this.put(new THREE.Points(ink, dots));
      this.castBy(only, shade);
      this.triangles = I.length / 3;
      const size = head.step * GRID;
      this.grid = new THREE.Matrix4().makeScale(size, size, size).setPosition(...head.c);
      this.boxes[0].set(p.fromArray(head.lo).clone(), new THREE.Vector3(...head.hi)).expandByScalar(.04);
      this.pose();
      this.headAt = pointAt(...head.anchor, p.set(x, 1, z)).toArray();
    }
    placed(i, matrix) { place.copy(matrix); grid.multiplyMatrices(matrix, this.grid); }
  }
  const lit = (now) => { light.set(within(now?.level, -1, 1), within(now?.tint, -1, 1), within(now?.glow, 0, 1), within(now?.beacon, -1, 1)); low.value = within(now?.window, 0, 1); };
  // The pixels drawn on his face lie side by side only in the whole view: from nearer, `by`
  // times a metre's distance, each is a square of them. In his own close-up (`his`) his face has a finer picture.
  const near = (by, his = false) => { dot.value.set(by, his ? 1 : 0); };
  return { lit, near, light, lowest, body: (head, buf) => new Body(head, buf) };
}
