// /world in three.js: the camera of the still, for the one thing the trader needs it for: gluing his
// face pixels to the head. A copy of kit.js's numbers with no three.js in it, so a
// worker can use it; a test checks that the two agree.
export const F = 3.5, HY = -0.25, D = 16, HC = 4.25;
const norm = (v) => { const k = 1 / (Math.hypot(...v) || 1); return v.map((a) => a * k); }; // three's normalize()
export const fwd = norm([0.488, 0, -0.873]), right = [-fwd[2], 0, fwd[0]];
export const camPos = [0, HC, 0].map((v, i) => v + fwd[i] * -D + right[i] * (-0.265 * D / F));
/** A camera that looks level: `eye`, the way `ahead`, its `lens`, and the pixel `centre` it looks at. */
function makeCam(eye, ahead, lens, [cx, cy]) {
  const side = [-ahead[2], 0, ahead[0]], k = 480 * lens;
  const depth = (v) => (v[0] - eye[0]) * ahead[0] + (v[1] - eye[1]) * ahead[1] + (v[2] - eye[2]) * ahead[2];
  return { depth,
    /** Pixel of the 960x480 frame -> ray direction, and the point on it `z` metres ahead. */
    ray: (x, y) => { const a = (x - cx) / k, b = (cy - y) / k; return [ahead[0] + side[0] * a, ahead[1] + side[1] * a + b, ahead[2] + side[2] * a]; },
    at: (d, z) => [eye[0] + d[0] * z, eye[1] + d[1] * z, eye[2] + d[2] * z],
    project: (v) => { const z = depth(v); return [cx + k * ((v[0] - eye[0]) * side[0] + (v[2] - eye[2]) * side[2]) / z, cy - k * (v[1] - eye[1]) / z]; } };
}
export const WHOLE = makeCam(camPos, fwd, F, [480, HY * 480]), { project } = WHOLE;
/** The close-up of him, told as in cameras.js, which takes it from here. */
export const HIS_SHOT = { of: [-1.27, 1.25, 2.42], at: [605, 215], far: 5.6, turn: .6, high: 2.2, lens: 3, window: [-10, -55] };
export const CLOSE = (({ of, at, far, turn, high, lens }) => {
  const s = Math.sin(turn), c = Math.cos(turn), off = (at[0] - 480) * far / (480 * lens);
  return makeCam([of[0] - s * far - c * off, high, of[2] + c * far - s * off], [s, 0, -c], lens, [480, at[1] + 480 * lens * (of[1] - high) / far]);
})(HIS_SHOT);
/** Where a body stands: its group sits at (x, 0, z) and is turned by `yaw` about the vertical, like three's rotation.y. */
export const placement = ([x, z, yaw]) => { const c = Math.cos(yaw), s = Math.sin(yaw);
  return { toWorld: (q) => [c * q[0] + s * q[2] + x, q[1], -s * q[0] + c * q[2] + z], toLocal: (w) => { const a = w[0] - x, b = w[2] - z; return [c * a - s * b, w[1], s * a + c * b]; } }; };
