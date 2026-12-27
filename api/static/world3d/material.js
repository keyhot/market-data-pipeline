// /world in three.js: what a thing is made of. A material carries no colour: it writes down,
// for every pixel it covers, where that point is, which way it faces, which thing it
// belongs to and which row of the palette it uses. The colour is worked out afterwards
// from the light (shaders.js), which is why every pixel is one of the palette's.
import * as THREE from "three";
import { IDX, ROWS } from "./palette.js";

const SHAPE_VERT = `
  out vec3 vP; out vec3 vN; out vec3 vO; uniform float uBias, uPt;
  void main(){ mat4 m = modelViewMatrix; vec4 p = vec4(position,1.); vec3 n = normal;
  #ifdef USE_INSTANCING
    p = instanceMatrix * p; n = mat3(instanceMatrix) * n;
  #endif
    vO = position; vec4 mv = m * p; vP = mv.xyz; vN = normalMatrix * n;
    mv.z += uBias; gl_Position = projectionMatrix * mv; gl_PointSize = uPt; }`;
export const SHAPE_FRAG = `
  precision highp float; layout(location=0) out vec4 oP; layout(location=1) out vec4 oN;
  in vec3 vP; in vec3 vN; in vec3 vO; uniform float uId, uCode, uShift, uWear, uNo;
  float h(vec3 p){ return fract(sin(dot(p, vec3(127.1,311.7,74.7)))*43758.5453); }
  float vn(vec3 p){ vec3 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
    return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),
      mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z); }
  void main(){ vec3 n = normalize(vN); if(!gl_FrontFacing) n=-n; if(uNo>.5) n=vec3(0,0,1);
    float s=uShift;
    if(uWear>0.){ float a=vn(vO*9.+uId), b=vn(vO*34.+uId*3.); float c=a*.6+b*.5;
      if(c<uWear*.42) s-=1.; if(c<uWear*.30) s-=1.; if(c>1.02-uWear*.16) s+=1.; }
    oP=vec4(vP,uId); oN=vec4(n, uCode+256.*uNo+512.*floor((clamp(s,-6.,6.)+8.)*8.+.5)); }`;


// Things are numbered in the order they are made. Where two meet, the lower number gets
// the dark outline, so what stands still is made before what moves.
let nextId = 1;
export const newId = () => nextId++;

/**
 * `ramp`: a row of the palette, for a thing the lamps light. Or, instead of one:
 * `glow` a palette colour that shines by itself, `over` the glass of a screen, `city` the
 * window. `shift` lightens or darkens by steps, `wear` gives it stains, `noedge` leaves
 * it without outlines, `bias` lifts it off what it is drawn on, `pt` is a dot's size.
 */
export function mat(ramp, o = {}) {
  const code = o.over ? 128 : o.city ? 129 : o.glow ? 64 + IDX[o.glow] : ROWS.indexOf(ramp);
  if (code < 0 || Number.isNaN(code)) throw new Error(`no ramp/colour ${ramp} ${o.glow}`);
  return new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, side: THREE.DoubleSide, vertexShader: SHAPE_VERT, fragmentShader: SHAPE_FRAG,
    uniforms: { uId: { value: o.id || newId() }, uCode: { value: code }, uShift: { value: o.shift || 0 },
      uWear: { value: o.wear || 0 }, uNo: { value: o.noedge ? 1 : 0 }, uBias: { value: o.bias || 0 }, uPt: { value: o.pt || 1 } },
  });
}


// The three the room is mostly made of.
export const navy = (shift = 0, wear = 0) => mat("navy", { shift, wear });
export const dark = (shift = 0) => mat("dark", { shift });
export const glow = (name, o = {}) => mat("navy", { glow: name, ...o });
