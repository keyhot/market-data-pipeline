// /world in three.js: things that move. Many small objects are welded into one
// mesh, so a moving character costs one draw call.
// A merged object keeps, per vertex, everything the material said (number,
// ramp, shift, wear ...) and which joint it hangs on; the joints stay ordinary
// groups that the motion code turns.
import { THREE } from "./kit.js";
import { MOVER_FRAG } from "./shaders.js";

/** Every drawable below `root` as { o, joint, m } with m = object -> joint frame. */
function parts(root, joints) {
  const out = [];
  const walk = (o, j) => {
    if (o.isMesh || o.isLineSegments || o.isPoints) out.push({ o, joint: j });
    else { j = joints.length; joints.push(o); }
    o.children.forEach((c) => walk(c, j));
  };
  walk(root, 0); return out;
}

/** Position, normal and material facts of `list` in one geometry; `cast` keeps only what a shadow needs. */
function weld(list, joints, cast) {
  let n = 0, ni = 0;
  for (const { o } of list) {
    const g = o.geometry;
    n += g.attributes.position.count;
    ni += g.index ? g.index.count : g.attributes.position.count;
  }
  const P = new Float32Array(n * 3), N = new Float32Array(n * 3), O = new Float32Array(n * 3),
    A = new Float32Array(n * 4), B = new Float32Array(n * 4), X = new Uint32Array(ni);
  const v = new THREE.Vector3(), M = new THREE.Matrix4(), I = new THREE.Matrix4(),
    N3 = new THREE.Matrix3();
  let k = 0, x = 0;
  for (const { o, joint } of list) {
    I.copy(joints[joint].matrixWorld).invert();
    M.multiplyMatrices(I, o.matrixWorld);
    N3.getNormalMatrix(M);
    const g = o.geometry, p = g.attributes.position, q = g.attributes.normal, u = o.material.uniforms,
      base = k;
    for (let i = 0,
      c = g.index ? g.index.count : p.count; i < c; i++) X[x++] = base + (g.index ? g.index.getX(i) : i);
    for (let i = 0; i < p.count; i++, k++) {
      v.fromBufferAttribute(p, i);
      v.toArray(O, k * 3);
      v.applyMatrix4(M).toArray(P, k * 3);
      v.fromBufferAttribute(q, i).applyMatrix3(N3).toArray(N, k * 3);
      A.set([u.uId.value, u.uCode.value, u.uShift.value, u.uWear.value], k * 4);
      B.set([u.uNo.value, u.uBias.value, joint, u.uPt.value], k * 4);
    }
  }
  const G = new THREE.BufferGeometry(); G.setIndex(new THREE.BufferAttribute(X, 1));
  for (const [name, a, s] of cast ? [['position', P, 3], ['aB', B, 4]] : [['position', P, 3], ['normal', N, 3], ['aO', O, 3], ['aA', A, 4], ['aB', B, 4]]) G.setAttribute(name,
    new THREE.BufferAttribute(a, s));
  G.boundingSphere = new THREE.Sphere(); return G;
}

const MAXJ = 64;
const MOVER_VERT = `
  in vec3 aO; in vec4 aA; in vec4 aB; uniform mat4 uJ[${MAXJ}]; out vec3 vP, vN, vO; flat out vec4 vA; flat out float vNo;
  void main(){ mat4 j = uJ[int(aB.z + .5)]; vec4 mv = modelViewMatrix * (j * vec4(position, 1.)); vP = mv.xyz; vN = normalMatrix * (mat3(j) * normal);
    vO = aO; vA = aA; vNo = aB.x; mv.z += aB.y; gl_Position = projectionMatrix * mv; gl_PointSize = aB.w; }`;
const CAST_VERT = `in vec4 aB; uniform mat4 uJ[${MAXJ}]; void main(){ gl_Position = projectionMatrix * (modelViewMatrix * (uJ[int(aB.z + .5)] * vec4(position, 1.))); }`;
export const NONE = 'void main(){}';

const SCRATCH = new THREE.Vector3(), PART = new THREE.Box3();

/**
 * What the renderer asks of anything that moves: `shape` to draw, `caster` for shadows,
 * `pose()` once its joints were turned, `rect()` for the pixels it can touch, `lowest` the
 * lowest number of its materials. `flat`: a sign for the viewer, not a thing in the room, so
 * the wet floor does not show it.
 */
export class Posed {
  constructor(root, joints) {
    Object.assign(this, { root, joints, lowest: Infinity, flat: false });
    this.shape = new THREE.Group();
    this.casters = new THREE.Group();
    this.sphere = new THREE.Sphere();
    this.box = new THREE.Box3();
    this.boxes = joints.map(() => new THREE.Box3());
    this.pixels = [0, 0, 0, 0];
  }
  put(o, to = this.shape) {
    o.matrixAutoUpdate = false; o.frustumCulled = false; to.add(o); return o;
  }
  castBy(geometry, material) {
    this.caster = this.put(new THREE.Mesh(geometry, material), this.casters);
    geometry.boundingSphere = this.sphere;
  }
  /** Read the joints after the motion code has turned them. */
  pose() {
    this.root.updateMatrixWorld(true); this.box.makeEmpty();
    for (let i = 0; i < this.joints.length; i++) {
      this.placed(i, this.joints[i].matrixWorld);
      if (!this.boxes[i].isEmpty()) this.box.union(PART.copy(this.boxes[i]).applyMatrix4(this.joints[i].matrixWorld));
    }
    this.box.getBoundingSphere(this.sphere);
  }
  /** Pixels it can touch in a view, [x, y, w, h] from the bottom left, or null. */
  rect(viewProj, W, H, pad) {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; const v = SCRATCH;
    for (let i = 0; i < this.joints.length; i++) {
      const b = this.boxes[i];
      if (b.isEmpty()) continue;
      for (let k = 0; k < 8; k++) {
        v.set(k & 1 ? b.max.x : b.min.x, k & 2 ? b.max.y : b.min.y,
          k & 4 ? b.max.z : b.min.z).applyMatrix4(this.joints[i].matrixWorld).applyMatrix4(viewProj);
        const X = (v.x * .5 + .5) * W, Y = (v.y * .5 + .5) * H;
        if (X < x0) x0 = X;
        if (X > x1) x1 = X;
        if (Y < y0) y0 = Y;
        if (Y > y1) y1 = Y;
      }
    }
    x0 = Math.max(0, Math.floor(x0) - pad);
    y0 = Math.max(0, Math.floor(y0) - pad);
    x1 = Math.min(W, Math.ceil(x1) + pad);
    y1 = Math.min(H, Math.ceil(y1) + pad);
    return x1 > x0 && y1 > y0 ? [x0, y0, x1 - x0, y1 - y0] : null;
  }
}

/** A tree of joints with rigid parts on them, welded: one draw, whatever it is made of. */
export class Mover extends Posed {
  constructor(root, frag = MOVER_FRAG) {
    root.updateWorldMatrix(true, true);
    const joints = [], all = parts(root, joints);
    if (joints.length > MAXJ) throw new Error(`${joints.length} joints, room for ${MAXJ}`);
    super(root, joints);
    for (const { o } of all) this.lowest = Math.min(this.lowest, o.material.uniforms.uId.value);
    // three's own order, so touching faces tie the same way
    all.sort((a, b) => a.o.material.id - b.o.material.id || a.o.id - b.o.id);
    const J = { value: Array.from({ length: MAXJ }, () => new THREE.Matrix4()) }; this.J = J.value;
    const mk = (vs, fs,
      o) => new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, side: THREE.DoubleSide, vertexShader: vs, fragmentShader: fs, uniforms: { uJ: J }, ...o });
    const mesh = all.filter((p) => p.o.isMesh), line = all.filter((p) => p.o.isLineSegments),
      dots = all.filter((p) => p.o.isPoints), cast = mesh.filter((p) => p.o.castShadow),
      m = mk(MOVER_VERT, frag);
    if (mesh.length) this.put(new THREE.Mesh(weld(mesh, joints), m));
    if (line.length) this.put(new THREE.LineSegments(weld(line, joints), m));
    if (dots.length) this.put(new THREE.Points(weld(dots, joints), m));
    this.castBy(weld(cast, joints, true), mk(CAST_VERT, NONE, { colorWrite: false }));
    for (const o of this.shape.children) {
      const p = o.geometry.attributes.position, b = o.geometry.attributes.aB;
      for (let i = 0; i < p.count; i++) this.boxes[Math.round(b.getZ(i))].expandByPoint(SCRATCH.fromBufferAttribute(p, i));
    }
    this.triangles = this.shape.children[0]?.geometry.index.count / 3;
    this.pose();
  }
  placed(i, matrix) { this.J[i].copy(matrix); }
}

/** Everything still that throws a shadow, positions only, in blocks of `cell` metres so a light can skip those behind it. */
export function stillCasters(room, cell = 1.6) {
  const by = new Map(), c = new THREE.Vector3(), g = new THREE.Group(), v = new THREE.Vector3();
  const m = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, side: THREE.DoubleSide,
    vertexShader: 'void main(){ gl_Position = projectionMatrix * (modelViewMatrix * vec4(position, 1.)); }',
    fragmentShader: NONE, colorWrite: false });
  room.traverseVisible((o) => {
    if (!o.isMesh || !o.castShadow || o.isInstancedMesh) return;
    o.geometry.computeBoundingBox();
    o.geometry.boundingBox.getCenter(c).applyMatrix4(o.matrixWorld);
    const k = c.divideScalar(cell).floor().toArray().join();
    if (!by.has(k)) by.set(k, []);
    by.get(k).push(o);
  });
  for (const list of by.values()) {
    const P = [], I = [];
    for (const o of list) {
      const p = o.geometry.attributes.position, base = P.length / 3, ix = o.geometry.index;
      for (let i = 0; i < p.count; i++) {
        v.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld); P.push(v.x, v.y, v.z);
      } for (let i = 0, n = ix ? ix.count : p.count; i < n; i++) I.push(base + (ix ? ix.getX(i) : i));
    }
    const G = new THREE.BufferGeometry();
    G.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
    G.setIndex(I);
    G.computeBoundingSphere();
    const e = new THREE.Mesh(G, m);
    e.matrixAutoUpdate = false;
    g.add(e);
  }
  return g;
}
