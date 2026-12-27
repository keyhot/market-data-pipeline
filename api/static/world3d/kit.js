// /world in three.js: the camera, "put it where this pixel is" and small builders.
//
// Metres. The room's far corner is the origin, the back wall is z = 0 (x < 0), the window
// wall x = 0 (z > 0), the floor y = 0. The camera never moves (D226), so a thing can be
// placed by the pixel of the 960x480 picture it should appear at. The cameras of the close-ups
// are others (cameras.js); nothing is placed by them.
import * as THREE from "three";
export { THREE };
export const V = (x, y, z) => new THREE.Vector3(x, y, z);

// The camera: a long lens high above, its picture shifted instead of tilted, so upright
// lines stay upright. `F` focal length, `HY` how high the horizon is, `D` how far back.
const F = 3.5, HY = -0.25, D = 16, EYE = 4.25;
const fwd = V(0.488, 0, -0.873).normalize(), right = V(-fwd.z, 0, fwd.x);
const camPos = V(0, EYE, 0).addScaledVector(fwd, -D).addScaledVector(right, -0.265 * D / F);
export const camera = new THREE.PerspectiveCamera();
{
  const n = 4, far = 60, k = n / F;
  camera.position.copy(camPos);
  camera.lookAt(camPos.clone().add(fwd));
  camera.updateMatrixWorld();
  camera.near = n;
  camera.far = far;
  camera.projectionMatrix.makePerspective(-k, k, HY * k, (HY - 1) * k, n, far);
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
}
/** Pixel of the 960x480 frame -> ray direction. */
const ray = (px, py) => fwd.clone().addScaledVector(right,
  (px / 480 - 1) / F).add(V(0, -(py / 480 - HY) / F, 0));
const hit = (px, py, axis, val) => {
  const d = ray(px, py);
  const t = (val - camPos[axis]) / d[axis];
  return camPos.clone().addScaledVector(d, t);
};
/** The point of the back wall (or `z` in front of it), of the window wall, of the floor (or a
 *  table `y` high) that this pixel shows. */
export const onBack = (px, py, z = 0) => hit(px, py, 'z', z);
export const onWin = (px, py, x = 0) => hit(px, py, 'x', x);
export const onY = (px, py, y = 0) => hit(px, py, 'y', y);
/** Where a point is in the picture, in pixels. */
export const project = (v) => {
  const p = v.clone().sub(camPos), z = p.dot(fwd);
  return [480 * (1 + F * p.dot(right) / z), 480 * (HY - F * p.y / z)];
};

/**
 * A camera of this kind: at `eye`, looking along the level direction `fwd`, `lens` its focal
 * length in half pictures, `centre` the pixel straight ahead of it. Upright lines stay upright.
 * -> {name, camera, eye, lens, centre, project(point) -> pixel, depth(point) -> metres before it}
 */
export function makeView(name, eye, ahead, lens, centre, near, far) {
  const side = V(-ahead.z, 0, ahead.x), c = new THREE.PerspectiveCamera(), k = near / lens, [cx, cy] = centre;
  c.position.copy(eye);
  c.lookAt(eye.clone().add(ahead));
  c.updateMatrixWorld();
  c.near = near;
  c.far = far;
  c.projectionMatrix.makePerspective(-cx / 480 * k, (960 - cx) / 480 * k, cy / 480 * k, (cy / 480 - 1) * k, near, far);
  c.projectionMatrixInverse.copy(c.projectionMatrix).invert();
  const depth = (v) => (v.x - eye.x) * ahead.x + (v.y - eye.y) * ahead.y + (v.z - eye.z) * ahead.z;
  return { name, camera: c, eye, lens, centre, depth,
    // How much larger a thing there looks than in the view of the whole room.
    closer: (v) => lens / depth(v) * WIDE.depth(v) / WIDE.lens,
    project(v) {
      const z = depth(v), x = (v.x - eye.x) * side.x + (v.z - eye.z) * side.z;
    return [cx + 480 * lens * x / z, cy - 480 * lens * (v.y - eye.y) / z];
    } };
}
/** The view of the whole room, the one everything is placed by. */
export const WIDE = { ...makeView("wide", camPos, fwd, F, [480, HY * 480], 4, 60), camera };

export const room = new THREE.Group();
export function add(geo, m, pos, parent = room, o = {}) {
  const e = new THREE.Mesh(geo, m); if (pos) e.position.copy(pos);
  e.castShadow = o.cast !== false; e.receiveShadow = true; parent.add(e); return e;
}
export const box = (w, h, d, m, pos, parent, o) => add(new THREE.BoxGeometry(w, h, d), m, pos, parent,
  o);
/** A box from its min corner to its max corner. */
export const span = (a, b, m, parent, o) => box(Math.abs(b.x - a.x), Math.abs(b.y - a.y),
  Math.abs(b.z - a.z), m, a.clone().add(b).multiplyScalar(0.5), parent, o);
export const cyl = (r0, r1, h, m, pos, parent,
  o = {}) => add(new THREE.CylinderGeometry(r0, r1, h, o.seg || 16), m, pos, parent, o);
export function tube(pts, r, m, parent, o = {}) {
  const c = new THREE.CatmullRomCurve3(pts, false, 'centripetal');
  return add(new THREE.TubeGeometry(c, o.seg || pts.length * 12, r, o.sides || 6), m, null, parent, o);
}
export function lines(pts, m, parent = room) { // pairs of points, always one pixel wide
  const l = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), m);
  l.geometry.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(pts.length * 3), 3));
  parent.add(l);
  return l;
}
export function poly(pts, m, parent) {
  const s = [];
  for (let i = 1; i < pts.length; i++) s.push(pts[i - 1], pts[i]);
  return lines(s, m, parent);
}
/** Extrude a closed 2D outline [x,y] along z by d. */
export function prism(outline, d, m, pos, parent, o = {}) {
  const s = new THREE.Shape(outline.map(([x, y]) => new THREE.Vector2(x, y)));
  const g = new THREE.ExtrudeGeometry(s,
    { depth: d, bevelEnabled: !!o.bevel, bevelSize: o.bevel || 0, bevelThickness: o.bevel || 0, bevelSegments: 2, curveSegments: 6 });
  return add(g, m, pos, parent, o);
}
export function rng(seed) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
