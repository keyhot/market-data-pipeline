// /world in three.js: how light becomes colour. Every step reads the kept shapes (material.js)
// and writes one texture; none ever mixes two colours. The renderer runs them in this order:
//
//   COPY       the kept pixels back where something stood
//   BAKE       once: what the still lamps give each pixel, still shadows included
//   LIT        the light on each pixel now
//   LINES      outlines, creases and dark corners, from the shapes alone
//   CITY       the window's picture, from its own shapes
//   PICTURE    light level -> one of eight steps of the material's own ramp
// What moves outside is in city_kit.js, what falls there in fall.js.
import { COL, DOTS, PATTERN, ROW, STEPS, TURNED } from "./hours.js";
import { IDX, NAMES, ROOM_COLOURS, ROWS } from "./palette.js";
import { SHAPE_FRAG } from "./material.js";
import { REACH } from "./weather.js";

/** A step that covers the whole picture. */
export const FULL_VERT = 'void main(){ gl_Position=vec4(position.xy,0.,1.); }';
/** SHAPE_FRAG for a mover, whose parts bring their material along (mover.js). */
export const MOVER_FRAG = SHAPE_FRAG.replace('in vec3 vP; in vec3 vN; in vec3 vO; uniform float uId, uCode, uShift, uWear, uNo;',
  'in vec3 vP, vN, vO; flat in vec4 vA; flat in float vNo;\n#define uId vA.x\n#define uCode vA.y\n#define uShift vA.z\n#define uWear vA.w\n#define uNo vNo');
/**
 * Which colour of the palette something outside has now: its own number, looked up in the
 * table of the hour and the weather (hours.js), in the row for how deep in the mist it is. While one hour
 * goes over into the next, some dots of every 4 x 4 look it up in the next one's, sky and all.
 * Mist lies in whole steps: more of it the farther away and the lower a thing is, in banks
 * that drift; the towers never go under in it altogether. uAir: how thick (1 as built), the row where it begins, the row where it is thickest.
 */
export const TONE = `uniform sampler2D tPal,tHour; uniform vec3 uAir; uniform float uBusy,uDrift;
  float h2(vec2 p){ p=fract(p*vec2(.1031,.1030)); p+=dot(p,p.yx+33.33); return fract((p.x+p.y)*p.x*17.); }
  float noise(vec2 p){ vec2 i=floor(p),f=p-i; f=f*f*(3.-2.*f); return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y); }
  const int DOT[${DOTS}]=int[](${PATTERN});
  int entry(int row,int code){ return int(texelFetch(tHour,ivec2(code,row),0).r*255.+.5); }
  int hour(int row,int code){ ivec2 q=ivec2(gl_FragCoord.xy)&3; return entry(DOT[q.y*4+q.x]<entry(0,${TURNED})?row+${ROW.count}:row,code); }
  int mist(float d,vec2 p){ float low=clamp((p.y-uAir.y)/(uAir.z-uAir.y),0.,1.), bank=uAir.x>1.05?(noise(vec2((p.x+uDrift*(d<130.?2.:1.))/38.,p.y/11.+d*.1))-.5)*min(1.,uAir.x-1.)*.55:0.;
    float m=max(0.,uAir.x*low*smoothstep(40.,210.,d)*3.4*(1.+bank)+bank*low); int s=int(floor(m)); float part=fract(m);
    if(part>.8||(part>.7&&low<1.&&mod(floor(p.x)+floor(p.y),2.)<.5)) s++; return min(s,d<300.?3:${STEPS - 1}); }
  int tone(int code,float d,vec2 p){ return hour(d<75.?${ROW.near}:mist(d,p),code); }`;
/**
 * The window's picture. Everything out there shines in one colour of its own; behind it all is
 * the sky, made here: bands, clouds in four flat tones, stars, the moon or a low sun. What is
 * close has a dark outline. Rain leaves light on the flat roofs, snow lies on them and on every ledge.
 * The colour's number goes into alpha, for what falls in front of it (fall.js).
 * uSky: cloud, stars, how far the horizon's colour reaches up, 1 if the light comes from below.
 * uOrb: column, row, size, 1 the moon or 2 the sun. uWet: wet, snow. uBolt: lightning, see weather.js.
 */
const LAMPLIKE = "w5 w6 w7 b6 c1".split(" ");
export const CITY = `precision highp float; precision highp int; out vec4 o; uniform sampler2D tP,tN; uniform vec4 uSky,uOrb; uniform vec2 uWet; uniform vec3 uBolt;
  ${TONE}
  const bool LAMP[${NAMES.length}]=bool[](${NAMES.map((name) => LAMPLIKE.includes(name)).join()});
  const float EDGE[5]=float[](52.,80.,106.,128.,146.);
  int sky(int col){ return hour(${ROW.sky},col); }
  float lump(float x,float s){ return noise(vec2(x/21.,s))*.62+noise(vec2(x/7.,s+9.))*.38; }
  // A cloud's tone, 0 shaded to 3 its edge in the light, or -1. Loose ones have a flat foot and
  // a crown of lumps; a closed cover is a ceiling of folds, each hanging down over the next.
  int cloud(vec2 p){ bool below=uSky.w>0.;
    float ceiling=(uSky.x-.45)*330.;
    if(uSky.x>.5) for(int j=0;j<7;j++){ float k=1.-float(j)*.11, x=(p.x+uDrift*k*2.)/k, e=12.+float(j)*20.+(noise(vec2(x/64.,float(j)*3.7))-.5)*26.+(lump(x*.55,float(j)*2.9)-.5)*15.*k;
      if(p.y<e&&p.y<ceiling+(lump(x,90.)-.5)*60.){ float up=(e-p.y)/(13.*k)+(noise(vec2(x/15.,p.y/3.))-.5)*.8; return min(2,j/2+(up<.55||(up<.85&&mod(p.x+p.y,2.)<1.)?0:1)); } }
    for(int j=0;j<4;j++){ float k=float[](1.15,.85,.6,.42)[j], foot=float[](57.,78.,101.,121.)[j]+floor(sin(float(j)*4.+uSky.x)*2.), x=(p.x+uDrift*k)/k+float(j)*131.;
      float much=(noise(vec2(x/44.,float(j)*5.3+2.))-mix(.70,.28,min(1.,uSky.x*1.3)))*4.5; if(much<=0.) continue;
      float high=min(1.,much)*(4.+17.*lump(x,float(j)*2.1+1.))*k, h=foot-p.y; if(h<0.||h>=max(high,min(2.,much*5.))) continue;
      float t=h/max(high,1.); return below?(h<1.?3:t<.4?2:t<.75?1:0):(h>=high-1.&&high>3.?3:t>.62?2:h<1.5?0:1); }
    return -1; }
  int above(vec2 p){
    float y=p.y+uSky.z*70.-(p.x-660.)*.045; int band=0; bool odd=mod(p.x+p.y,2.)<1.;
    for(int i=0;i<5;i++) if(y>=EDGE[i]+(odd?1.:-1.)) band=i+1;
    int c=cloud(p); float to=length(p-uBolt.xy)/${REACH.toFixed(1)};
    if(c>=0){ int lit=uBolt.z>0.?int(floor(uBolt.z*3.99*(1.-to*to)+(odd?.18:-.18)+float(c-1)*.5)):0; return lit>0?sky(${COL.bolt}+min(lit,3)-1):sky(${COL.cloud}+c); }
    if(uOrb.z>0.){ vec2 q=p-uOrb.xy+.5; float r=length(q);
      if(r<uOrb.z){ if(uSky.z>.35) return sky(r<uOrb.z-2.?${COL.orb + 1}:${COL.orb + 2}); if(uOrb.w<1.5) return length(q-vec2(3.,-2.))<uOrb.z-1.?sky(${COL.orb + 2}):sky(length(q-vec2(-1.,1.))<uOrb.z-2.?${COL.orb}:${COL.orb + 1});
        return sky(r<uOrb.z-3.&&q.y<uOrb.z*.45?${COL.orb}:${COL.orb + 1}); }
      if(r<uOrb.z+2.5||(r<uOrb.z+7.&&odd)) return sky(${COL.orb + 2}); }
    if(y<${100}.&&h2(p)<.0075*uSky.y) return sky(h2(p+9.)<.3?${COL.star + 1}:${COL.star});
    int code=sky(band);
    // Light from below on the haze: two slanting beams, as the city has them at night.
    if(uSky.z<.2&&uSky.w<0.&&p.y<125.){ float a=860.-p.y*.864, b=905.-p.y*.84, e=700.-p.y*.64; if((p.x>=a&&p.x<b)||(p.y<70.&&p.x>=e&&p.x<e+42.-p.y*.1)) code=hour(${ROW.gleam},code); }
    return code; }
  vec4 near(ivec2 c){ return texelFetch(tP,c,0); }
  // Lies flat: the point one row up is as high as this one.
  bool level(vec4 P,ivec2 c){ vec4 u=near(c+ivec2(0,1)), l=near(c-ivec2(0,1)); float w=-P.z*.00035; return (abs(u.y-P.y)<w&&u.z<P.z)||(abs(l.y-P.y)<w&&l.z>P.z); }
  void main(){ ivec2 c=ivec2(gl_FragCoord.xy); vec2 p=vec2(float(c.x),479.-float(c.y)); vec4 P=near(c); int out_; bool done=false; float d=-P.z;
    if(P.w<.5) out_=above(p);
    else {
      int code=int(mod(texelFetch(tN,c,0).w,256.)+.5)-64; bool halo=code>=128; if(halo) code-=128;
      if(halo&&uBusy<.7){ int side=int(mod(texelFetch(tN,c+ivec2(1,0),0).w,256.)+.5)-64; if(side>=128) side=int(mod(texelFetch(tN,c+ivec2(0,1),0).w,256.)+.5)-64; if(side>=0&&side<128&&!LAMP[min(side,${NAMES.length - 1})]) code=side; }
      vec4 up=near(c+ivec2(0,1)), low=near(c-ivec2(0,1)); bool top=up.w<.5||-up.z>d*1.12, thick=low.w>.5&&abs(low.z-P.z)<d*.12, flat_=d<75.&&level(P,c);
      if(LAMP[code]&&h2(d<75.?floor((p-vec2(877.,204.))/vec2(17.,23.)):floor(p/vec2(5.,4.))+floor(d))>uBusy) code=d<75.?${IDX.k3}:${IDX.a2};
      if(uWet.y>.02&&thick){
        // Snow: first on the flat roofs, then a cap on every edge, deeper where the wind lets it lie.
        float deep=uWet.y*2.6*(.55+.9*noise(p/vec2(7.,3.))); vec4 up2=near(c+ivec2(0,2)), up3=near(c+ivec2(0,3));
        bool cap=top?deep>.35:d<75.&&((deep>1.2&&(up2.w<.5||-up2.z>d*1.12))||(deep>2.1&&(up3.w<.5||-up3.z>d*1.12)));
        if(flat_&&noise(p/vec2(9.,2.5)+4.)<uWet.y*1.5-.25){ out_=sky(noise(p/vec2(5.,2.)+11.)>.34?${COL.snow}:${COL.snow + 1}); done=true; }
        else if(cap&&d<235.){ out_=d<75.?sky(top?${COL.snow}:${COL.snow + 1}):hour(mist(d,p),${IDX.b5}); done=true; } }
      if(!done&&uWet.x>.05&&flat_){
        // Wet: what stands behind the roof is seen in it, upside down and broken.
        int from=0; for(int k=1;k<16;k++){ vec4 q=near(c+ivec2(0,k)); if(q.w<.5||abs(q.y-P.y)>-P.z*.0006){ from=k; break; } }
        if(from>0){ int seen=int(mod(texelFetch(tN,c+ivec2(int(noise(p*.7)*3.)-1,from*2+int(p.x)%2),0).w,256.)+.5)-64;
          if(seen>=0&&seen<${NAMES.length}&&(LAMP[seen]||seen==${IDX.t6}||seen==${IDX.t5}||seen==${IDX.r5})&&noise(p/vec2(3.,1.))<uWet.x*.8){ out_=hour(${ROW.near},seen==${IDX.w7}||seen==${IDX.w8}?${IDX.w6}:seen==${IDX.c2}?${IDX.b6}:seen); done=true; } }
        if(!done&&noise(p/vec2(11.,1.3)+2.)<uWet.x*.42){ out_=hour(${ROW.gleam},hour(${ROW.near},code)); done=true; } }
      if(!done&&d<75.&&code!=${IDX.k0}){ for(int k=0;k<4;k++){ vec4 q=near(c+(k==0?ivec2(1,0):k==1?ivec2(-1,0):k==2?ivec2(0,1):ivec2(0,-1))); if(-q.z>d*1.15||q.w<.5){
        if(k==2&&uWet.x>.05&&noise(vec2(p.x/6.,d))<uWet.x*.55) out_=hour(${ROW.bright},hour(${ROW.near},${IDX.k4})); else out_=hour(${ROW.near},${IDX.k0}); done=true; break; } } }
      if(!done) out_=tone(code,d,p);
      // Lightning finds the edges of the towers that look at it.
      if(uBolt.z>.3&&d>=100.&&length(p-uBolt.xy)<${REACH.toFixed(1)}*1.15){ vec4 q=near(c+ivec2(p.x<uBolt.x?1:-1,0)); if(q.w<.5||top) out_=hour(uBolt.z>.6?${ROW.bright}:${ROW.gleam},out_); }
    }
    o=vec4(texelFetch(tPal,ivec2(out_,0),0).rgb,float(out_)/255.); }`;
export const COPY = `precision highp float; layout(location=0) out vec4 a; layout(location=1) out vec4 b; uniform sampler2D tA,tB,tD;
void main(){ ivec2 c=ivec2(gl_FragCoord.xy); a=texelFetch(tA,c,0); b=texelFetch(tB,c,0); gl_FragDepth=texelFetch(tD,c,0).r; }`;

// Lamps: 0 sun-like, 1 spot, 2 BTC screen, 3 desk lamp throw shadows and stand
// still; 4..7 are small screens without shadows; 8 is the robot's face, which moves.
const LIGHT = `precision highp float; precision highp int; precision highp sampler2D; precision highp samplerCube;
uniform sampler2D tP,tN,sA0,sA1; uniform samplerCube sA2,sA3; uniform mat4 uToRoom,uM0,uM1; uniform vec3 uPos[9],uDir,uSpot; uniform vec2 uCone; uniform float uDec[9];
uniform vec4 uBias0,uBias1; uniform vec2 uNF; uniform float uFirst; uniform ivec2 uS;
float flat2(sampler2D m, mat4 M, float b, vec3 P){ vec4 q=M*vec4(P,1.); q.xyz/=q.w; q.z+=b; if(q.x>=0.&&q.x<=1.&&q.y>=0.&&q.y<=1.&&q.z<=1.) return step(q.z,textureLod(m,q.xy,0.).r); return 1.; }
float cube(samplerCube m, vec3 l, float b){ vec3 a=abs(l); float z=max(max(a.x,a.y),a.z); if(z>uNF.y||z<uNF.x) return 1.; return step(uNF.y*(z-uNF.x)/(z*(uNF.y-uNF.x))+b, textureLod(m,normalize(l),0.).r); }
float point(int i, vec3 P, vec3 N){ vec3 l=uPos[i]-P; float d=length(l); return max(0.,dot(N,l/d))/max(pow(d,uDec[i]),.01); }
float spot(vec3 P, vec3 N){ vec3 l=uPos[1]-P; float d=length(l); l/=d; return max(0.,dot(N,l))*smoothstep(uCone.x,uCone.y,dot(l,uSpot))/max(pow(d,uDec[1]),.01); }
/** false where there is nothing to light */
bool place(out vec3 P, out vec3 N, out float id){
  ivec2 c=ivec2(gl_FragCoord.xy); vec4 A=texelFetch(tP,c,0); id=A.w; if(A.w<.5) return false; vec4 B=texelFetch(tN,c,0); float w=mod(B.w,512.); if(mod(w,256.)>=63.5) return false;
  vec3 n=B.xyz; if(w>=256.) for(int k=0;k<8;k++){ // a drawn line has no side of its own: it is lit like the thing it is drawn on
    ivec2 q=c+(k==0?ivec2(1,0):k==1?ivec2(-1,0):k==2?ivec2(0,1):k==3?ivec2(0,-1):k==4?ivec2(1,1):k==5?ivec2(-1,1):k==6?ivec2(1,-1):ivec2(-1,-1)); if(q.x<0||q.y<0||q.x>=uS.x||q.y>=uS.y) continue;
    vec4 a=texelFetch(tP,q,0), b=texelFetch(tN,q,0); if(a.w>.5&&mod(b.w,512.)<256.&&abs(a.z-A.z)<.05){ n=b.xyz; break; } }
  P=(uToRoom*vec4(A.xyz,1.)).xyz; N=normalize(mat3(uToRoom)*n); return true; }
vec4 still4(vec3 P, vec3 N){ return vec4(max(0.,dot(N,uDir)), spot(P,N), point(2,P,N), point(3,P,N)); }
vec4 shade4(sampler2D a, sampler2D b, samplerCube c, samplerCube d, vec3 P, vec3 N){
  return vec4(flat2(a,uM0,uBias0.x,P+N*uBias1.x), flat2(b,uM1,uBias0.y,P+N*uBias1.y), cube(c,P+N*uBias1.z-uPos[2],uBias0.z), cube(d,P+N*uBias1.w-uPos[3],uBias0.w)); }
`;
export const BAKE = LIGHT + `layout(location=0) out vec4 e0; layout(location=1) out vec4 e1;
void main(){ vec3 P,N; float id; if(!place(P,N,id)){ e0=e1=vec4(0.); return; }
  e0=still4(P,N)*shade4(sA0,sA1,sA2,sA3,P,N); e1=vec4(point(4,P,N),point(5,P,N),point(6,P,N),point(7,P,N)); }`;
export const LIT = LIGHT + `uniform sampler2D tE0,tE1,sB0,sB1; uniform samplerCube sB2,sB3,sF; uniform vec3 uCol[9],uSky,uGround,uBeacon,uBeaconAt; uniform vec2 uBiasF; uniform float uPaint; out vec4 o;
void main(){ vec3 P,N; float id; if(!place(P,N,id)){ o=vec4(0.); return; }
  vec4 a,b; if(id>=uFirst){ a=still4(P,N)*shade4(sA0,sA1,sA2,sA3,P,N); b=vec4(point(4,P,N),point(5,P,N),point(6,P,N),point(7,P,N)); }
  else { ivec2 c=ivec2(gl_FragCoord.xy); a=texelFetch(tE0,c,0); b=texelFetch(tE1,c,0); }
  a*=shade4(sB0,sB1,sB2,sB3,P,N); float f=point(8,P,N); if(f>0.) f*=cube(sF,P+N*uBiasF.y-uPos[8],uBiasF.x);
  vec3 L=mix(uGround,uSky,.5*N.y+.5); L+=a.x*uCol[0]+a.y*uCol[1]+a.z*uCol[2]+a.w*uCol[3]+b.x*uCol[4]+b.y*uCol[5]+b.z*uCol[6]+b.w*uCol[7]+f*uCol[8]; if(id>=uFirst) L*=uPaint;
  // The beacon stands in no picture of its own and throws no shadow, so it only reaches what is high up: the wall, the tops of the screens. Alpha says how much of the light is its.
  float red=0.; if(uBeacon.r>0.){ vec3 l=uBeaconAt-P; float far=length(l); vec3 B=uBeacon*max(0.,dot(N,l/far)*.8+.2)/(1.+far*far*.4)*smoothstep(1.0,2.0,P.y); L+=B; red=uBeacon.g<.1?B.r/max(L.r+L.g+L.b,.0001):0.; }
  o=vec4(L,red); }`;

// Lines and corner darkness, from shapes alone. x: 4 = dark line, plus 0/1/2
// for a dark, no or light crease. y: corner darkness. z: material (-1 none). w: wear, +64 on the floor.
export const LINES = `precision highp float; precision highp int; uniform sampler2D tP,tN; uniform ivec2 uS; uniform int uMode; uniform float uFloor; out vec4 o;
void main(){
  ivec2 c=ivec2(gl_FragCoord.xy); vec4 A=texelFetch(tP,c,0),B=texelFetch(tN,c,0); if(A.w<.5){ o=vec4(1.,0.,-1.,0.); return; }
  float w=B.w, sh=floor(w/512.)/8.-8.; w=mod(w,512.); bool no=w>=256.; float code=floor(mod(w,256.)+.5); vec3 P=A.xyz,N=B.xyz; bool dark=false; int crease=0; float T=.028;
  if(!no) for(int k=0;k<4;k++){
    ivec2 d=k==0?ivec2(1,0):k==1?ivec2(0,-1):k==2?ivec2(-1,0):ivec2(0,1); ivec2 q=c+d; if(q.x<0||q.y<0||q.x>=uS.x||q.y>=uS.y) continue;
    vec4 a=texelFetch(tP,q,0),b=texelFetch(tN,q,0); if(a.w<.5) continue; if(mod(b.w,512.)>=256.) continue;
    float near=a.z-P.z, g1=dot(N,a.xyz-P), g2=dot(b.xyz,P-a.xyz);
    if(near>T*.6 && (abs(g1)>T || abs(g2)>T)) { if(-g2>T*.5||g1>T) dark=true; }
    else if(near<-T*.6 && (abs(g1)>T || abs(g2)>T)) {}
    else if(abs(a.w-A.w)>.5){ if(A.w<a.w) dark=true; }
    else if(k<2 && dot(N,b.xyz)<.8){ crease = dot(b.xyz-N,a.xyz-P)>0. ? 1 : -1; } }
  float ao=0.; if(uMode==0&&code<63.5&&!dark) for(int k=0;k<16;k++){ float an=float(k)*.7854+(k>7?.39:0.); float r=k>7?11.:4.; r*=float(uS.y)/480.;
    ivec2 q=c+ivec2(round(vec2(cos(an),sin(an))*r)); if(q.x<0||q.y<0||q.x>=uS.x||q.y>=uS.y) continue;
    vec4 a=texelFetch(tP,q,0); if(a.w<.5) continue; vec3 v=a.xyz-P; float l=length(v); ao+=max(0.,dot(N,v/l)-.12)*smoothstep(.55,.05,l); }
  o=vec4((dark?4.:0.)+float(crease+1),ao,code,sh+(abs(A.w-uFloor)<.5?64.:0.)); }`;
// A small light of the rack when it is out for a moment.
const DIM = { t6: "t4", t5: "t3", w7: "w4", r5: "r3", k5: "k4" };
export const PICTURE = `precision highp float; precision highp int; out vec4 o; uniform sampler2D tD,tL,tP,tO,tC,tR,tPal,tRamp; uniform mat4 uToRoom,uVP; uniform ivec2 uS; uniform int uMode; uniform float uK,uPulse,uSway,uWetFloor; uniform vec2 uCity;
const int DIM[${NAMES.length}]=int[](${NAMES.map((name) => IDX[DIM[name] ?? name]).join()});
const int NP=${ROOM_COLOURS};
vec3 pal(int i){ return texelFetch(tPal,ivec2(i,0),0).rgb; }
vec3 snap(vec3 c){ float b=1e9; vec3 r=c; for(int i=0;i<NP;i++){ vec3 p=pal(i),d=p-c; float e=dot(d*d,vec3(.35,.45,.3)); if(e<b){b=e;r=p;} } return r; }
void main(){
  ivec2 c=ivec2(gl_FragCoord.xy); vec4 D=texelFetch(tD,c,0);
  // A draught: the leaves of the plants by the window lean one pixel over and back, the higher the more.
  if(uSway>.01&&uMode==0&&c.x>800&&c.y>24&&c.y<216){ float up=float(c.y-24)/192.; int by=int(floor(sin(uPulse*1.1+float(c.y/9)*.5+float(c.x/31)*1.7)*sin(uPulse*.37+float(c.x/53))*(uSway*2.2)*(.35+up)+.5));
    if(by!=0){ ivec2 q=c-ivec2(by,0); vec4 E=texelFetch(tD,q,0); if(int(E.z+.5)==${ROWS.indexOf("leaf")}){ c=q; D=E; } } }
  if(D.z<-.5){ o=vec4(0.,0.,0.,1.); return; } int code=int(D.z+.5); bool dark=D.x>3.5; int crease=int(D.x+.5)-(dark?5:1);
  if(code==128){ if(dark){ o=vec4(pal(0),1.); return; }
    if(uMode==2){ vec4 cp=uVP*(uToRoom*vec4(texelFetch(tP,c,0).xyz,1.)); o=vec4(texture(tO,cp.xy/cp.w*.5+.5).rgb,1.); return; }
    o=vec4(texelFetch(tO,c,0).rgb,1.); return; }
  if(code==129){ o=dark?vec4(pal(0),1.):vec4(texelFetch(tC,c+ivec2(uCity),0).rgb,1.); return; }
  if(code>=192){ int k=code-192; float n=fract(sin(texelFetch(tP,c,0).w*12.9898)*43758.5453), at=fract(uPulse/(2.6+n*7.)+n*13.); o=vec4(dark?pal(0):pal(at<.1+.12*fract(n*31.)?DIM[k]:k),1.); return; }
  if(code>=64){ o=vec4(dark?pal(0):pal(code-64),1.); return; }
  bool wet=D.w>32.; float sh=D.w-(wet?64.:0.); vec4 Q=texelFetch(tL,c,0); vec3 L=Q.rgb;
  float lum=dot(L,vec3(.34,.42,.24))*texelFetch(tRamp,ivec2(8,code*4),0).r*uK*(1.-min(.8,D.y*.16)); int v=0; if(Q.a>.13) v=3; else if(L.r>L.b*1.12) v=2; else if(L.r<L.g*.62&&L.g>L.b*.93) v=1;
  float lev=sqrt(lum)*8.; int s=int(floor(lev+sh)); if(crease!=0){ if(crease>0) s=lev>2.2?s+1:s-1; else s-=2; } if(dark) s=0;
  vec3 col=pal(int(texelFetch(tRamp,ivec2(clamp(s,0,7),code*4+v),0).r+.5));
  if(uMode==0&&wet&&!dark&&uWetFloor>.5){ vec3 r=vec3(0.); for(int i=-2;i<=2;i++) r+=texelFetch(tR,clamp(c+ivec2(0,i*2),ivec2(0),uS-1),0).rgb; r/=5.; col=snap(col+max(vec3(0.),r-.09)*.42); }
  o=vec4(col,1.); }`;
// The window: kept city, then what moves in it (city_kit.js), then what falls (fall.js).
export const CITY_COPY = `precision highp float; out vec4 o; uniform sampler2D tA; void main(){ o=texelFetch(tA,ivec2(gl_FragCoord.xy),0); }`;
