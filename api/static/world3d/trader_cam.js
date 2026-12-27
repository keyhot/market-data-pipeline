// /world in three.js: the camera of the still, for the one thing the trader needs it for: gluing his
// face pixels to the head. A copy of kit.js's numbers with no three.js in it, so a
// worker can use it; a test checks that the two agree.
export const F = 3.5, HY = -0.25, D = 16, HC = 4.25;
const norm = (v) => { const k = 1 / (Math.hypot(...v) || 1); return v.map((a) => a * k); }; // three's normalize()
export const fwd = norm([0.488, 0, -0.873]), right = [-fwd[2], 0, fwd[0]];
export const camPos = [0, HC, 0].map((v, i) => v + fwd[i] * -D + right[i] * (-0.265 * D / F));
/** Pixel of the 960x480 frame -> ray direction. */
export const ray = (x, y) => { const a = (x / 480 - 1) / F, b = -(y / 480 - HY) / F; return [fwd[0] + right[0] * a, fwd[1] + right[1] * a + b, fwd[2] + right[2] * a]; };
export const camAt = (d, z) => [camPos[0] + d[0] * z, camPos[1] + d[1] * z, camPos[2] + d[2] * z];
export const depthOf = (v) => (v[0] - camPos[0]) * fwd[0] + (v[1] - camPos[1]) * fwd[1] + (v[2] - camPos[2]) * fwd[2];
export const project = (v) => { const p = [v[0] - camPos[0], v[1] - camPos[1], v[2] - camPos[2]], z = p[0] * fwd[0] + p[1] * fwd[1] + p[2] * fwd[2]; return [480 * (1 + F * (p[0] * right[0] + p[1] * right[1] + p[2] * right[2]) / z), 480 * (HY - F * p[1] / z)]; };
/** Where a body stands: its group sits at (x, 0, z) and is turned by `yaw` about the vertical, like three's rotation.y. */
export const placement = ([x, z, yaw]) => { const c = Math.cos(yaw), s = Math.sin(yaw);
  return { toWorld: (q) => [c * q[0] + s * q[2] + x, q[1], -s * q[0] + c * q[2] + z], toLocal: (w) => { const a = w[0] - x, b = w[2] - z; return [c * a - s * b, w[1], s * a + c * b]; } }; };
