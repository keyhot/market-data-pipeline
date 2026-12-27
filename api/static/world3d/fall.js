// /world in three.js: what falls outside the window, and the drops on its glass. Nothing here
// has a colour of its own: a drop shows what is behind it one or two steps brighter (the
// `gleam` rows of hours.js), so rain is right at every hour and in front of everything.
import { THREE, rng } from "./kit.js";
import { COL, ROW } from "./hours.js";

// How far away it falls: the near roofs hide the farthest, the towers the middle one.
// `long` pixels of a streak, `fast` pixels a second, `gleam`: how much brighter than what is behind, 0 to 3, or 4 for a flake's own colour.
const RAIN = [
  { n: 330, d: 150, long: 4, fast: 150, gleam: 0 },
  { n: 170, d: 66, long: 8, fast: 250, gleam: 1 },
  { n: 40, d: 8, long: 14, fast: 390, gleam: 2 },
];
const SNOW = [
  { n: 420, d: 150, size: 1, fast: 7, gleam: 1 },
  { n: 270, d: 66, size: 1, fast: 12, gleam: 4 },
  { n: 84, d: 8, size: 2, fast: 19, gleam: 4 },
];
const PANE = { beads: 60, runners: 7, tail: 15 };

const HEAD = `uniform vec4 uW; uniform vec2 uS; uniform float uT, uMuch, uWind; flat out float vD, vG;
  float hash(float n){ return fract(sin(n*12.9898)*43758.5453); }
  void put(vec2 p){ gl_Position=vec4((vec2(uW.x,uW.y+uW.w)+vec2(p.x,-p.y))/uS*2.-1.,0.,1.); }
  void none(){ gl_Position=vec4(2.,2.,2.,1.); }`;
// aR: three random numbers and its place in the order they start to fall; aK: distance,
// length or size, speed, steps.
const RAIN_VERT = `in vec4 aR, aK; ${HEAD}
  void main(){ vD=aK.x; vG=aK.w; if(aR.w>uMuch){ none(); return; }
    float lean=uWind*(.75+.12*aR.z), high=uW.w+30.; vec2 p; p.y=floor(mod(aR.y*high+uT*aK.z*(.9+.2*aR.z),high)-15.);
    float s=position.x*aK.y; p.x=floor(mod(aR.x*uW.z-p.y*lean,uW.z)); put(vec2(p.x+.5-s*lean,p.y+.5+s)); }`;
const SNOW_VERT = `in vec4 aR, aK; ${HEAD}
  void main(){ vD=aK.x; vG=aK.w; if(aR.w>uMuch){ none(); return; }
    float high=uW.w+8., fall=uT*aK.z*(.75+.5*aR.z), y=mod(aR.y*high+fall,high)-4.;
    float x=mod(aR.x*uW.z-fall*uWind*2.6+sin(fall*.11+aR.z*40.)*(2.+3.*aR.y),uW.z);
    gl_PointSize=aK.y; put(floor(vec2(x,y))+.5*aK.y); }`;
// On the glass: beads that sit, grow and go, and a few drops that run down by fits and
// starts and leave a broken line. aR as above; aK: across, down, steps, 1 for a bead.
const PANE_VERT = `in vec4 aR, aK; ${HEAD}
  void main(){ vD=0.; vG=aK.z; gl_PointSize=1.; if(aR.w>uMuch){ none(); return; }
    float life=uT/(aK.w>.5?21.+20.*aR.z:11.+9.*aR.z)+aR.y, lap=floor(life), t=fract(life); vec2 p;
    if(aK.w>.5){ p=vec2(hash(lap+aR.x*91.),hash(lap+aR.x*57.+3.))*uW.zw; if(t>.93||(t<.3&&aK.y>.5)){ none(); return; } }
    else { float s=t+.045*sin(t*31.+aR.x*9.); p=vec2(hash(lap+aR.x*91.)*uW.z,s*(uW.w+40.)-20.); p.x+=floor(sin(p.y*.05+aR.x*20.)*1.5); if(aK.y<-3.&&hash(floor(p.y+aK.y)+aR.x*71.)>.62){ none(); return; } }
    put(floor(p)+aK.xy+.5); }`;
const FRAG = `precision highp float; out vec4 o; uniform sampler2D tKeep,tZ,tHour,tPal; flat in float vD, vG;
  void main(){ ivec2 c=ivec2(gl_FragCoord.xy); float z=texelFetch(tZ,c,0).z; if(z<0.&&-z<vD) discard;
    int code=int(texelFetch(tKeep,c,0).a*255.+.5), g=int(vG+.5); code=int(texelFetch(tHour,ivec2(code,g==0?${ROW.gleam}:${ROW.bright}),0).r*255.+.5);
    if(g>1) code=int(texelFetch(tHour,ivec2(code,g==2?${ROW.gleam}:${ROW.bright}),0).r*255.+.5);
    if(g>3) code=int(texelFetch(tHour,ivec2(${COL.flake},${ROW.sky}),0).r*255.+.5);
    o=vec4(texelFetch(tPal,ivec2(code,0),0).rgb,1.); }`;

function build(Kind, vertexShader, list, ends, shared) {
  const g = new THREE.BufferGeometry(), n = list.length;
  const put = (name, size, of) => g.setAttribute(name, new THREE.BufferAttribute(new Float32Array(list.flatMap(of)), size));
  put("position", 3, (o, i) => [i % ends, 0, 0]);
  put("aR", 4, (o) => o.r);
  put("aK", 4, (o) => o.k);
  const uniforms = { ...shared, uMuch: { value: 0 }, uWind: { value: 0 } };
  const mesh = new Kind(g, new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader, fragmentShader: FRAG, uniforms, depthTest: false, depthWrite: false }));
  mesh.frustumCulled = false;
  return Object.assign(mesh, { uniforms, n });
}

/**
 * -> {things, set(t, look)}. `window`: its box in pixels; `keep` the kept city with its colours'
 * numbers in alpha, `depth` its distances, `hour` and `palette` the tables.
 */
export function buildFall({ window: box, size, keep, depth, hour, palette }) {
  const random = rng(7), shared = { uT: { value: 0 }, uW: { value: new THREE.Vector4(...box) }, uS: { value: new THREE.Vector2(...size) },
    tKeep: { value: keep }, tZ: { value: depth }, tHour: { value: hour }, tPal: { value: palette } };
  const some = (zones, k, ends) => zones.flatMap((zone) => Array.from({ length: zone.n }, (_, i) => {
    const r = [random(), random(), random(), (i + .5) / zone.n], one = { r, k: k(zone) };
    return new Array(ends).fill(one);
  }).flat());
  const rain = build(THREE.LineSegments, RAIN_VERT, some(RAIN, (z) => [z.d, z.long, z.fast, z.gleam], 2), 2, shared);
  const snow = build(THREE.Points, SNOW_VERT, some(SNOW, (z) => [z.d, z.size, z.fast, z.gleam], 1), 1, shared);
  const drops = [];
  for (let i = 0; i < PANE.beads; i++) {
    const r = [random(), random(), random(), (i + .5) / PANE.beads];
    for (const k of [[0, 0, 0, 1], [0, 1, 2, 1], ...(i % 3 ? [] : [[1, 1, 1, 1], [1, 0, 0, 1]])]) drops.push({ r, k });
  }
  for (let i = 0; i < PANE.runners; i++) {
    const r = [random(), random(), random(), .2 + .8 * i / PANE.runners];
    for (const k of [[0, 0, 2, 0], [1, 0, 1, 0], [0, -1, 1, 0], [1, -1, 0, 0], [0, -2, 0, 0]]) drops.push({ r, k });
    for (let j = 3; j < PANE.tail; j++) drops.push({ r, k: [0, -j, 0, 0] });
  }
  const pane = build(THREE.Points, PANE_VERT, drops, 1, shared);
  return {
    things: [rain, snow, pane],
    set(t, { rain: wet, snow: white, wet: damp, wind }) {
      // It begins again now and then: after days the numbers would be too large for whole pixels.
      shared.uT.value = t % 1200;
      const lean = .06 + 1.05 * wind;
      for (const [thing, much, blow] of [[rain, wet, lean], [snow, white, wind], [pane, wet > .02 ? Math.max(wet, damp * .6) : damp * .4, 0]]) {
        thing.uniforms.uMuch.value = much;
        thing.uniforms.uWind.value = blow;
      }
    },
  };
}
