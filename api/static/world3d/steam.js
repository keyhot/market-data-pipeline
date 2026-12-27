// /world in three.js: steam from the mug on the desk: a few pixels that rise, sway and thin out.
// It is drawn over the finished picture, behind whoever is nearer than the mug.
import { THREE, V, WIDE } from "./kit.js";
import { IDX } from "./palette.js";

const MOUTH = V(-.62, .875, 1.22), PUFFS = 9, HIGH = 19;
const VERT = `in vec4 aP; uniform float uT; uniform vec2 uAt,uS; flat out float vA;
  void main(){ float a=fract(uT/6.5+aP.x); vA=a; vec2 p=uAt+vec2(aP.y,aP.z); p.y-=floor(a*${HIGH}.); p.x+=floor(sin(a*7.+aP.x*3.+uT*.21)*(.6+a*2.2)+.5);
    gl_PointSize=1.; gl_Position=a>aP.w?vec4(2.,2.,2.,1.):vec4((p.x+.5)/uS.x*2.-1.,1.-(p.y+.5)/uS.y*2.,0.,1.); }`;
const FRAG = `precision highp float; out vec4 o; uniform sampler2D tP,tPal; uniform float uZ; flat in float vA;
  void main(){ if(texelFetch(tP,ivec2(gl_FragCoord.xy),0).z>uZ) discard; o=vec4(texelFetch(tPal,ivec2(vA<.4?${IDX.e6}:${IDX.e5},0),0).rgb,1.); }`;

/** `size` of the picture, its `palette`. -> a mesh; `seen(view)`; set uT, and tP to where each pixel's point is. */
export function buildSteam({ size, palette }) {
  const list = [];
  for (let i = 0; i < PUFFS; i++) for (const [dx, dy, until] of [[0, 0, .95], [1, 0, .6], [0, -1, .75], [i % 2 ? -1 : 1, -1, .5]]) list.push(i / PUFFS + (i % 3) * .03, dx, dy, until);
  const g = new THREE.BufferGeometry(), n = list.length / 4;
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
  g.setAttribute("aP", new THREE.BufferAttribute(new Float32Array(list), 4));
  const mesh = new THREE.Points(g, new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader: FRAG, depthTest: false, depthWrite: false,
    uniforms: { uT: { value: 0 }, uAt: { value: new THREE.Vector2() }, uS: { value: new THREE.Vector2(...size) },
      uZ: { value: 0 }, tP: { value: null }, tPal: { value: palette } } }));
  mesh.frustumCulled = false;
  /** Where the mug is in this view. */
  mesh.seen = (view) => {
    const { uAt, uZ } = mesh.material.uniforms;
    uAt.value.fromArray(view.project(MOUTH).map(Math.round));
    uZ.value = .06 - view.depth(MOUTH);
  };
  mesh.seen(WIDE);
  return mesh;
}
