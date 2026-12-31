// /world in three.js: light that is painted on the trader instead of cast: two to four flat
// planes per material (`planes`, light to dark: a colour and how squarely it must face `sun`),
// an amber edge towards the desk lamp and a teal edge towards the big screens. The kind
// travels in `wear` as a negative number (his things have no wear).
//
// Painted light does not follow the room's, so there is one control for it, `uHis`:
//   x  level, -1 night to 1 day, 0 as painted: each plane reaches a little farther or less far,
//      and below 0 a `deep` colour begins at the side away from the light. Above 0 only a
//      little: by day he would be one flat plane, and the room's own steps are small too
//   y  tint, -1 the city's cold light to 1 the lamp's: that edge grows, the other goes
//   z  glow, 0 to 1: the big screens flare up, their edge on him grows
//   w  beacon, 0 to 1 amber, 0 to -1 red: from where it hangs over the wall, on what is turned
//      to it, strong on his head and shoulders and gone at his knees
// and `uLow`, 0 to 1: the violet of a low sun, an edge on the side of the window.
import { IDX } from './palette.js';
import { HAND } from './trader_core.js';
const KINDS = { // sun: where the painted light comes from, as seen by the camera
  cloth: { deep: 'b2', cool: 't5', sun: [-.42, .48, .77], planes: [['b6', .84], ['b5', .54], ['b4', .14], ['b3']] },
  jeans: { deep: 'k3', sun: [-.50, .62, .60], planes: [['b4', .74], ['b3', .30], ['b2']] },
  skin: { deep: 's2', sun: [-.34, .55, .76], planes: [['s5', .80], ['s4', .50], ['s3']] },
  hair: { deep: 'k1', warm: 'w6', sun: [-.36, .74, .56], planes: [['w5', .93], ['h3', .40], ['h2']] },
  shoe: { deep: 'k2', sun: [-.30, .70, .65], planes: [['k5', .62], ['k4', .10], ['k3']] },
  hand: { deep: 's2', ...HAND },
  neck: { deep: 'h2', sun: [-.50, .20, .84], planes: [['s3', .25], ['s2']] },
  // His faded sides: near the hair, between, near the skin. Two colours in one plane take turns, pixel by pixel.
  fadeA: { deep: 'h2', sun: [-.36, .55, .75], planes: [['w5', .30], ['h3', -.25], ['h2']] },
  fadeM: { deep: 'h2', sun: [-.34, .50, .78], planes: [['w5 s3', .22], ['h3 s2', -.40], ['h2']] },
  fadeB: { deep: 's2', sun: [-.34, .55, .76], planes: [['s3 s4', .52], ['s2 s3', -.60], ['s2']] },
};
const tone = (c) => { const [a, b] = c.split(' ').map((n) => `${64 + IDX[n]}.`); return b ? `(mod(floor(gl_FragCoord.x)+floor(gl_FragCoord.y),2.)<1.?${a}:${b})` : a; };
const f = (v) => v.toFixed(3), vec = (a) => `vec3(${a.map(f)})`;
export const kind = (name) => -1 - Object.keys(KINDS).indexOf(name);
const GLSL = `float code=uCode; if(uWear<0.){ int k=int(.5-uWear); float up=uHis.x*(uHis.x>0.?.2:.45), wm=max(-1.,uHis.y), cd=max(-1.,-uHis.y); float ed=dot(n,normalize(-vP));
  vec2 wl=(viewMatrix*vec4(-.36,1.13,.82,1.)).xy-vP.xy, cl=(viewMatrix*vec4(-2.9,1.9,0.,1.)).xy-vP.xy; bool wa=ed<.20+.25*wm&&length(wl)<.30+.4*max(0.,wm)&&dot(n.xy,normalize(wl))>.72, co=ed<.22+.06*cd+.40*uHis.z&&dot(n.xy,normalize(cl))>.80-.35*uHis.z; float bk=abs(uHis.w);
  vec3 up_=(viewMatrix*vec4(0.,1.,0.,0.)).xyz, bl=(viewMatrix*vec4(-3.1,3.55,1.,1.)).xyz-vP; float tall=dot(vP-(viewMatrix*vec4(0.,0.,0.,1.)).xyz,up_), bq=dot(n,normalize(bl))*smoothstep(.45,1.1,tall)+(mod(gl_FragCoord.x+gl_FragCoord.y,2.)<1.?.03:-.03);
  vec2 sl=(viewMatrix*vec4(0.,1.3,2.6,1.)).xy-vP.xy; bool sa=uLow>.05&&ed<.20+.32*uLow&&dot(n.xy,normalize(sl))>.72;
  ${Object.values(KINDS).map((o, i) => `if(k==${i + 1}){ ${o.planes ? `{ float q=dot(n,normalize(${vec(o.sun)}))+up; code=uHis.x<0.&&q<-.35-.9*(1.+uHis.x)?${64 + IDX[o.deep]}.:${o.planes.map(([c, t]) => (t === undefined ? `${tone(c)}` : `q>${f(t)}?${tone(c)}:`)).join('')}; }` : ''} ${o.cool ? `if(co) code=${64 + IDX[o.cool]}.;` : ''} ${o.warm ? `if(wa) code=${64 + IDX[o.warm]}.;` : ''} }`).join('\n  ')}
  if(sa) code=k==3||k==6?${64 + IDX.s3}.:k==2||k==5?${64 + IDX.s2}.:k==4?${64 + IDX.s2}.:${64 + IDX.s3}.;
  if(bk>.05&&bq>1.-.52*bk){ bool more=bq>1.12-.36*bk; if(uHis.w>0.) code=more?${64 + IDX.w6}.:${64 + IDX.w5}.; else code=k==3||k==6?${64 + IDX.s3}.:more?${64 + IDX.s3}.:${64 + IDX.r3}.; } }
  oP=vec4(vP,uId);`;
export function paint(frag) {
  const out = frag.replace('void main(){', 'uniform vec4 uHis; uniform float uLow; void main(){').replace('oP=vec4(vP,uId);', GLSL).replace('uCode+256.', 'code+256.'); if (out.length < frag.length + 200 || !out.includes('code+256.*uNo') || out.includes('NaN')) throw new Error('the shape shader changed, paint.js no longer fits'); return out;
}
