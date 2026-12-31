// /world in three.js: draws the room as pixel art, 960x480, in the palette's colours only.
//
// Once (`bake`): everything that stands still is drawn into textures: where each pixel's
// point is, which way it faces, what it is made of, and what every still lamp gives it.
// Once for the room, once for its reflection in the wet floor. The city likewise.
// Even pictures: the movers are posed, throw their shadows and are drawn over the kept
// room; then the light. So characters move 15 times a second (D229).
// Odd pictures: the same for the reflection, and one screen if a screen has changed.
// Every picture: the window (cars, rain) and the final colours, 30 a second. The city itself
// is drawn again when the hour, the clouds or the lightning have moved on: one small box, no shapes.
//
// A shadow is hard: a point is lit if neither the still things nor the movers are in the
// way, which is why the two can have a shadow map each. The nine lamps are written into
// LIGHT (shaders.js).
//
// A close-up is a second set of kept textures, for a camera of its own (cameras.js); all the
// rest is shared. They are drawn after the first picture, a step at a time (`prepare`), their
// screens are written shortly before they are needed (`cue`), and then `cut` shows one.
//
// After a lost GPU context nothing kept is left: `bake` again, and all of it is made anew.
import { makeAir } from "./air.js";
import { buildFall } from "./fall.js";
import { SHOTS, panelsIn, viewOf } from "./cameras.js";
import { THREE, WIDE } from "./kit.js";
import { Mover, Posed, stillCasters } from "./mover.js";
import { paletteTexture, rampTexture } from "./palette.js";
import {
  BAKE, CITY, CITY_COPY, COPY, FULL_VERT, LINES, LIT, PICTURE,
} from "./shaders.js";
import { Surface } from "./sheet.js";
import { buildSteam } from "./steam.js";

export const SIZE = { width: 960, height: 480 };
const { width: W, height: H } = SIZE;
// In the order of the shader: four that throw shadows and stand still, four small screens
// that throw none, and the robot's face, which moves.
export const LAMPS = ["moon", "street", "chart1", "desk", "chart2", "record", "log", "trades", "robot"];
const FACE = 8;
const EXPOSURE = 2.2;
// The window's pixels: left, bottom, width, height, from the picture's bottom left. The whole
// view sees the glass from x 655 to 932; a close-up looks at it from another corner and sees
// more (cameras.js `window`), so the city is drawn from x 590 on (traffic.js starts its cars there).
export const WINDOW = [590, H - 262, 360, 254];
// Where the beacon hangs: over the wall of screens, above the picture's edge.
const BEACON = new THREE.Vector3(-3.1, 3.55, 1.0);
// Where he sits, about: what is drawn on his face was drawn from the whole view's distance to it.
const HIS_HEAD = new THREE.Vector3(-1.27, 1.25, 2.42);
// How far a changed pixel reaches: the corner darkness of the room, the lines of the mirror.
const REACH = { room: 12, mirror: 1 };

const near = { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, generateMipmaps: false };
const target = (type, more = {}) => new THREE.WebGLRenderTarget(W, H, { type, ...near, depthBuffer: false, ...more });
const shapes = () => target(THREE.FloatType, { count: 2, depthBuffer: true,
  depthTexture: new THREE.DepthTexture(W, H, THREE.FloatType) });
// A uniform that several steps share.
const shared = (value) => ({ shared: true, value });
// The six sides of a point lamp's shadow, as three.js lays them out.
const SIDES = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]],
  UPS = [[0, -1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1], [0, -1, 0], [0, -1, 0]];

function step(frag, uniforms, more = {}) {
  return new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: FULL_VERT, fragmentShader: frag,
    uniforms: Object.fromEntries(Object.entries(uniforms).map(([k, v]) => [k, v?.shared ? v : { value: v }])),
    depthTest: false, depthWrite: false, ...more });
}
// A scene whose places are worked out here and not once per picture.
function still(...things) {
  const scene = new THREE.Scene();
  if (things.length) scene.add(...things);
  scene.matrixWorldAutoUpdate = false;
  scene.updateMatrixWorld(true);
  return scene;
}

export class RoomRenderer {
  /**
   * `gl`: a three.js WebGLRenderer. `parts`: what `buildRoom` made. `paint(surface, name)`
   * draws one screen and returns the box it touched, [x, y, w, h] (screens.js); its third
   * argument is the sheet, {view, panels}: which view of the room it is for.
   */
  constructor(gl, { room, floor, lamps, city, robot, wardrobe, cast, first }, { panels, paint }) {
    Object.assign(this, { gl, room, floor, city, wardrobe, face: robot.face, paint, panels });
    gl.autoClear = false;
    room.updateMatrixWorld(true);
    this.scene = new THREE.Scene();
    this.scene.add(room);
    this.buildMovers(cast, first);
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2));
    this.quad.frustumCulled = false;
    this.full = still(this.quad);
    this.flat = new THREE.Camera();
    this.flat.matrixWorldAutoUpdate = false;
    // What is written on the screens: a sheet for the whole view, one for the close-ups.
    this.sheets = { wide: this.makeSheet(), near: this.makeSheet() };
    Object.assign(this.sheets.wide, { view: WIDE, panels });
    this.air = makeAir();
    this.buildLight(lamps);
    this.buildSteps();
    this.shared = [0, 1].map(() => ({ now: shapes(), lines: target(THREE.FloatType), light: target(THREE.HalfFloatType) }));
    this.shots = { wide: { view: WIDE, sheet: this.sheets.wide, ready: true, main: this.side(false), mirror: this.side(true) } };
    for (const [name, told] of Object.entries(SHOTS)) this.shots[name] = { view: viewOf(name, told), sheet: this.sheets.near, ready: false, main: null, mirror: null };
    this.shot = this.shots.wide;
    this.reflection = target(THREE.UnsignedByteType);
    this.cityShapes = target(THREE.FloatType, { count: 2, depthBuffer: true });
    this.cityKeep = target(THREE.UnsignedByteType);
    this.cityNow = target(THREE.UnsignedByteType);
    this.cityDepth = target(THREE.FloatType);
    this.buildWeather();
    this.steam = buildSteam({ size: [W, H], palette: this.palette });
    this.steamScene = still(this.steam);
    this.bakes = 0;
    this.count = 0;
  }

  // One view of the room or of its reflection: what is kept of it, and the textures of the
  // picture that is being drawn, which all cameras share.
  side(mirror, type = THREE.FloatType) {
    return { mirror, keep: shapes(), baked: target(type, { count: 2 }), toRoom: new THREE.Matrix4(), seen: new THREE.Matrix4(), was: [], ...this.shared[+mirror] };
  }
  makeSheet() {
    const surface = new Surface(W, H);
    surface.fill(0, 0, W, H, "k1");
    return { surface, view: null, panels: new Map(), changed: new Set(),
      texture: Object.assign(new THREE.DataTexture(surface.data, W, H), near, { flipY: true }),
      // The same pixels for a partial upload; this one never goes to the GPU itself.
      source: new THREE.DataTexture(surface.data, W, H) };
  }
  get main() { return this.shot.main; }
  get mirror() { return this.shot.mirror; }
  get changed() { return this.shot.sheet.changed; }

  // ---- who moves
  /** `cast`: {who: {name: Group or Posed}}; `first`: who starts as what (nothing: not there yet). */
  buildMovers(cast, first) {
    this.movers = {};
    this.shown = {};
    this.stage = [];
    this.flip = new THREE.Group();
    this.moving = still(this.flip);
    this.castMoving = still();
    this.firstMover = Infinity;
    for (const [who, shapesOf] of Object.entries(cast)) {
      this.movers[who] = {};
      for (const [name, one] of Object.entries(shapesOf)) {
        const mover = one instanceof Posed ? one : new Mover(one);
        this.add(who, name, mover);
        this.firstMover = Math.min(this.firstMover, mover.lowest);
        this.room.remove(mover.root);
      }
      this.show(who, first[who]);
    }
    this.room.traverse((o) => {
      if (o.material?.uniforms?.uId.value >= this.firstMover) throw new Error("what stands still must be made before what moves");
    });
    this.castStill = still(stillCasters(this.room));
  }
  onStage() { return this.stage; }
  /** One more ready shape of `who`: made after the still things, or it is lit like one. */
  add(who, name, mover) { this.movers[who][name] = mover; }
  /** Another ready shape of `who`, by name; null: nobody there. -> whether there is one. */
  show(who, name) {
    const to = Object.hasOwn(this.movers[who] ?? {}, name) ? this.movers[who][name] : null, from = this.shown[who];
    if (to === from || (!to && name !== null)) return Boolean(to);
    if (from) { this.flip.remove(from.shape); this.castMoving.remove(from.caster); }
    if (to) { to.caster.frustumCulled = true; this.flip.add(to.shape); this.castMoving.add(to.caster); }
    this.shown[who] = to;
    this.stage = Object.values(this.shown).filter(Boolean);
    return Boolean(to);
  }

  // ---- light
  buildLight(lamps) {
    const all = this.lamps = LAMPS.map((name) => lamps[name]);
    // How bright each lamp is, by name: 1 as built, 0 off. Read every picture.
    this.gain = Object.fromEntries(LAMPS.map((name) => [name, 1]));
    const colour = (c, power) => new THREE.Vector3(c.r, c.g, c.b).multiplyScalar(power / Math.PI);
    const place = (o) => o.getWorldPosition(new THREE.Vector3());
    const way = (l) => place(l).sub(place(l.target)).normalize();
    this.colours = all.map((l) => colour(l.color, l.intensity));
    for (const l of all) if (l.castShadow) {
      l.shadow.camera.updateProjectionMatrix();
      if (!l.isPointLight) l.shadow.updateMatrices(l);
    }
    const [moon, street] = all, face = all[FACE].shadow, { sky } = lamps;
    const four = (key) => shared(new THREE.Vector4(...all.slice(0, 4).map((l) => l.shadow[key])));
    this.light = {
      uPos: shared(all.map(place)), uCol: shared(this.colours.map((c) => c.clone())),
      uDec: shared(all.map((l) => l.decay ?? 2)), uDir: shared(way(moon)), uSpot: shared(way(street)),
      uCone: shared(new THREE.Vector2(Math.cos(street.angle), Math.cos(street.angle * (1 - street.penumbra)))),
      uM0: shared(moon.shadow.matrix), uM1: shared(street.shadow.matrix),
      uBias0: four("bias"), uBias1: four("normalBias"), uBiasF: shared(new THREE.Vector2(face.bias, face.normalBias)),
      uNF: shared(new THREE.Vector2(face.camera.near, face.camera.far)),
      uSky: shared(colour(sky.color, sky.intensity)), uGround: shared(colour(sky.groundColor, sky.intensity)),
      uBeacon: shared(new THREE.Vector3()), uBeaconAt: shared(BEACON),
      uFirst: shared(this.firstMover), uPaint: shared(1), uS: shared(new THREE.Vector2(W, H)),
    };
    this.skyLight = [this.light.uSky.value.clone(), this.light.uGround.value.clone()];
    this.beaconPower = .8;
    this.pulse = 0;
    const map = (l) => {
      const n = l.shadow.mapSize.x, cube = l.isPointLight;
      const to = cube ? new THREE.WebGLCubeRenderTarget(n, near) : new THREE.WebGLRenderTarget(n, n, near);
      to.depthTexture = cube ? new THREE.CubeDepthTexture(n, THREE.UnsignedIntType)
        : new THREE.DepthTexture(n, n, THREE.UnsignedIntType);
      return to;
    };
    this.stillMaps = all.slice(0, 4).map(map);
    this.moveMaps = all.slice(0, 4).map(map);
    this.faceMap = map(all[FACE]);
    this.used = new Map();             // map -> which of its sides have something in them
    this.stillMaps.forEach((m, i) => { this.light["sA" + i] = shared(m.depthTexture); });
    this.moveMaps.forEach((m, i) => { this.light["sB" + i] = shared(m.depthTexture); });
    this.light.sF = shared(this.faceMap.depthTexture);
    this.frustum = new THREE.Frustum();
    this.product = new THREE.Matrix4();
  }
  /** Fill one lamp's shadow map. With only the movers in it, empty sides are left alone. */
  castShadow(lamp, map, scenes, at) {
    const { gl } = this, eye = lamp.shadow.camera, moversOnly = scenes.length === 1 && scenes[0] === this.castMoving;
    gl.setClearColor(0, 1);
    for (let side = 0; side < (lamp.isPointLight ? 6 : 1); side++) {
      if (lamp.isPointLight) {
        eye.position.copy(at);
        eye.up.set(...UPS[side]);
        eye.lookAt(at.x + SIDES[side][0], at.y + SIDES[side][1], at.z + SIDES[side][2]);
        eye.updateMatrixWorld();
      }
      if (moversOnly) {
        const used = this.used.get(map) ?? this.used.set(map, new Array(6).fill(true)).get(map);
        this.frustum.setFromProjectionMatrix(this.product.multiplyMatrices(eye.projectionMatrix, eye.matrixWorldInverse));
        const any = this.onStage().some((mover) => this.frustum.intersectsSphere(mover.sphere));
        if (!any && !used[side]) continue;
        used[side] = any;
      }
      gl.setRenderTarget(map, lamp.isPointLight ? side : 0);
      gl.clear();
      for (const scene of scenes) gl.render(scene, eye);
    }
  }

  // ---- the full-screen steps
  buildSteps() {
    const outside = this.outside = { tPal: shared(null), tHour: shared(this.air.hour.texture), uAir: shared(new THREE.Vector3(1, 96, 214)), uBusy: shared(1), uDrift: shared(0) };
    const none = null, tPal = this.palette = paletteTexture(), { uS } = this.light;
    outside.tPal.value = tPal;
    const uMode = this.uMode = shared(0), uToRoom = this.uToRoom = shared(new THREE.Matrix4());
    this.steps = {
      copy: step(COPY, { tA: none, tB: none, tD: none }, { depthTest: true, depthWrite: true, depthFunc: THREE.AlwaysDepth }),
      bake: step(BAKE, { tP: none, tN: none, uToRoom, ...this.light }),
      light: step(LIT, { tP: none, tN: none, tE0: none, tE1: none, uToRoom, ...this.light }),
      lines: step(LINES, { tP: none, tN: none, uS, uMode, uFloor: this.floor.material.uniforms.uId.value }),
      picture: step(PICTURE, { tD: none, tL: none, tP: none, tO: this.sheets.wide.texture, uCity: new THREE.Vector2(), uWetFloor: 1, tC: none, tR: none, tPal,
        tRamp: rampTexture(), uToRoom, uVP: new THREE.Matrix4(), uS, uMode, uK: EXPOSURE, uPulse: 0, uSway: 0 }),
      city: step(CITY, { tP: none, tN: none, ...outside, uSky: new THREE.Vector4(), uOrb: new THREE.Vector4(), uWet: new THREE.Vector2(), uBolt: new THREE.Vector3() }),
      take: step(CITY_COPY, { tA: none }),
    };
  }
  /** One step over the whole of `to` (null: the canvas), or only inside `boxes`. */
  run(name, to, boxes = null) {
    const { gl } = this;
    this.quad.material = this.steps[name];
    if (!boxes) {
      if (to) to.scissorTest = false;
      gl.setRenderTarget(to);
      gl.render(this.full, this.flat);
      return;
    }
    for (const box of boxes) if (box) {
      to.scissorTest = true;
      to.scissor.set(...box);
      gl.setRenderTarget(to);
      gl.render(this.full, this.flat);
    }
    to.scissorTest = false;
  }
  take(from, to, boxes) { this.steps.take.uniforms.tA.value = from; this.run("take", to, boxes); }
  /** The next steps read these shapes, of this view. */
  read(view, from) {
    this.uMode.value = view.mirror ? 2 : 0;
    this.uToRoom.value.copy(view.toRoom);
    const { bake, light, lines, picture } = this.steps;
    for (const { uniforms } of [bake, light, lines, picture]) {
      uniforms.tP.value = from.textures[0];
      if (uniforms.tN) uniforms.tN.value = from.textures[1];
    }
  }

  // ---- the window
  buildWeather() {
    const { life } = this.city, { uniforms } = life.material;
    uniforms.tZ.value = this.cityDepth.texture;
    Object.assign(uniforms, this.outside);
    this.lifeScene = still(life);
    this.fall = buildFall({ window: WINDOW, size: [W, H], keep: this.cityKeep.texture, depth: this.cityDepth.texture,
      hour: this.air.hour.texture, palette: this.palette });
    this.fallScene = still(...this.fall.things);
  }
  /** The kept city in the colours of the hour and the weather, if either has moved on. */
  drawCity(all = false) {
    if (this.air.set(this.steps.city.uniforms) || all) this.run("city", this.cityKeep, all ? null : [WINDOW]);
  }
  drawWindow(t) {
    const { gl, cityNow } = this;
    this.drawCity();
    this.take(this.cityKeep.texture, cityNow, [WINDOW]);
    this.city.life.material.uniforms.uT.value = t;
    this.fall.set(t, this.air.weather.now);
    cityNow.scissorTest = true;
    cityNow.scissor.set(...WINDOW);
    gl.setRenderTarget(cityNow);
    gl.render(this.lifeScene, this.flat);
    gl.render(this.fallScene, this.flat);
    cityNow.scissorTest = false;
  }

  // ---- once
  /** Draw and keep everything that stands still, then the whole first picture. */
  bake(t = 0) {
    const { gl } = this;
    this.bakes++;
    // A close-up is gone with the context, if there was one: the whole view until it is made again.
    for (const shot of Object.values(this.shots)) { shot.ready = shot === this.shots.wide; shot.drawn = false; }
    this.sheets.near.view = null;
    this.look(this.shots.wide);
    this.city.scene.updateMatrixWorld();
    gl.setRenderTarget(this.cityShapes);
    gl.setClearColor(0, 0);
    gl.clear();
    gl.render(this.city.scene, this.city.cam);
    const { uniforms } = this.steps.city;
    [uniforms.tP.value, uniforms.tN.value] = this.cityShapes.textures;
    this.drawCity(true);
    this.take(this.cityShapes.textures[0], this.cityDepth);
    this.take(this.cityKeep.texture, this.cityNow);
    this.used.clear();
    for (let i = 0; i < 4; i++) this.castShadow(this.lamps[i], this.stillMaps[i], [this.castStill], this.light.uPos.value[i]);
    for (const view of [this.main, this.mirror]) { this.keep(view, WIDE.camera); this.bakeLight(view); }
    const { sheet } = this.shot;
    for (const name of sheet.panels.keys()) this.paint(sheet.surface, name, sheet);
    sheet.texture.needsUpdate = true;
    sheet.changed.clear();
    this.all(t);
  }
  /** Draw what stands still, as this camera sees it or its reflection. */
  keep(view, camera) {
    const { gl, room, floor } = this, upsideDown = new THREE.Matrix4().makeScale(1, -1, 1);
    view.toRoom.copy(camera.matrixWorld);
    view.seen.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    if (view.mirror) { view.toRoom.premultiply(upsideDown); view.seen.multiply(upsideDown); }
    room.scale.y = view.mirror ? -1 : 1;
    floor.visible = !view.mirror;
    view.keep.scissorTest = false;
    this.scene.updateMatrixWorld(true);
    gl.setRenderTarget(view.keep);
    gl.setClearColor(0, 0);
    gl.clear();
    gl.render(this.scene, camera);
    if (!view.mirror) return;
    room.scale.y = 1;
    floor.visible = true;
    room.updateMatrixWorld(true);
  }
  /** What the still lamps give each of its pixels. */
  bakeLight(view) { this.read(view, view.keep); this.run("bake", view.baked); }

  // ---- the close-ups
  /** The next step of making the close-ups, a few milliseconds of work. -> false: all are ready. */
  prepare() {
    const shot = Object.values(this.shots).find((one) => !one.ready);
    if (!shot) return false;
    // The light half as fine as the whole view's, which no step of a ramp can tell; half the memory.
    if (!shot.main) shot.main = this.side(false, THREE.HalfFloatType);
    if (!shot.drawn) { this.keep(shot.main, shot.view.camera); shot.drawn = true; }
    else { this.bakeLight(shot.main); shot.drawn = false; shot.ready = true; }
    return true;
  }
  /** Write the screens of this close-up, one every second picture; `also`: more names to paint. */
  cue(name, also = []) {
    const shot = this.shots[name], { near: sheet } = this.sheets;
    if (!shot?.ready || this.shot === shot || this.shot.sheet === sheet) return false;
    if (sheet.view === shot.view) return true;
    sheet.view = shot.view;
    sheet.surface.fill(0, 0, W, H, "k1");
    this.glass(shot.view);
    sheet.panels = shot.panels;
    sheet.texture.needsUpdate = true;
    sheet.changed = new Set([...sheet.panels.keys(), ...also]);
    return true;
  }
  /** Whether the next picture can be this view's. */
  canCut(name) {
    const shot = this.shots[name];
    return Boolean(shot?.ready) && shot.sheet.view === shot.view && shot.sheet.changed.size === 0;
  }
  /** The screens in this view, as `panels` has them. */
  glass(view) {
    const shot = Object.values(this.shots).find((one) => one.view === view);
    return [...(shot.panels ??= view === WIDE ? this.panels : panelsIn(view, this.panels)).values()];
  }
  /** From the next picture on this view is shown. -> whether it is */
  cut(name) {
    const { wide } = this.sheets;
    // The way back is always open: what its screens still lack is written there and then.
    if (name === "wide") for (const one of [...wide.changed]) this.upload(wide, one);
    if (!this.canCut(name)) return false;
    this.look(this.shots[name]);
    if (name === "wide") this.sheets.near.view = null;
    return true;
  }
  look(shot) {
    const { uVP, tO, uCity, uWetFloor } = this.steps.picture.uniforms, { camera } = shot.view;
    this.shot = shot;
    this.whole = true;
    uVP.value.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    tO.value = shot.sheet.texture;
    uCity.value.fromArray(shot.view.window ?? [0, 0]);
    uWetFloor.value = shot.mirror ? 1 : 0;
    this.steam.seen(shot.view);
    this.wardrobe.near(shot.view === WIDE ? 0 : shot.view.lens * WIDE.depth(HIS_HEAD) / WIDE.lens, shot === this.shots.trader);
  }
  // ---- a picture
  putBack(view, boxes) {
    const { uniforms } = this.steps.copy;
    [uniforms.tA.value, uniforms.tB.value] = view.keep.textures;
    uniforms.tD.value = view.keep.depthTexture;
    this.run("copy", view.now, boxes);
  }
  /** After the joints were turned: the shadows they throw, and the light of the robot's face. */
  castShadows() {
    for (const mover of this.onStage()) mover.pose();
    for (let i = 0; i < 4; i++) this.castShadow(this.lamps[i], this.moveMaps[i], [this.castMoving], this.light.uPos.value[i]);
    const at = this.light.uPos.value[FACE].copy(this.face());
    this.castShadow(this.lamps[FACE], this.faceMap, [this.castStill, this.castMoving], at);
  }
  /** Shapes, lines and light of one view. */
  draw(view) {
    const { gl } = this, now = this.onStage().map((mover) => (mover.shape.visible = !(view.mirror && mover.flat)) && mover.rect(view.seen, W, H, 2));
    this.putBack(view, view.was);
    const { camera } = this.shot.view;
    this.flip.scale.y = view.mirror ? -1 : 1;
    this.moving.updateMatrixWorld(true);
    gl.setRenderTarget(view.now);
    gl.render(this.moving, camera);
    const top = view.mirror ? this.floorBox()[3] : H, by = REACH[view.mirror ? "mirror" : "room"];
    this.read(view, view.now);
    this.run("lines", view.lines, [...view.was, ...now].filter((box) => box && box[1] - by < top).map(([x, y, w, h]) => {
      const left = Math.max(0, x - by), low = Math.max(0, y - by);
      return [left, low, Math.min(W, x + w + by) - left, Math.min(top, y + h + by) - low];
    }));
    view.was = now;
    this.setLamps();
    const { uniforms } = this.steps.light;
    [uniforms.tE0.value, uniforms.tE1.value] = view.baked.textures;
    this.run("light", view.light, view.mirror ? [this.floorBox()] : null);
  }
  /** How bright everything shines now: the screens that are on, the hour, an event. */
  setLamps() {
    const { uCol, uSky, uGround, uBeacon, uPaint } = this.light, by = this.air.lamps(), k = this.product3 ||= new THREE.Vector3();
    LAMPS.forEach((name, i) => {
      uCol.value[i].copy(this.colours[i]).multiplyScalar(this.gain[name]);
      if (by[name]) uCol.value[i].multiply(k.fromArray(by[name]));
    });
    uSky.value.copy(this.skyLight[0]).multiply(k.fromArray(by.sky));
    uGround.value.copy(this.skyLight[1]).multiply(k);
    uPaint.value = this.air.paint;
    uBeacon.value.fromArray(this.air.beacon()).multiplyScalar(this.beaconPower);
  }
  /** The rows of the reflection the wet floor can read: up to its far edge, plus the blur. */
  floorBox() {
    if (this.floorRows) return this.floorRows;
    const { camera } = WIDE, box = new THREE.Box3().setFromObject(this.floor), v = new THREE.Vector3();
    let y = -1;
    for (const x of [box.min.x, box.max.x]) for (const z of [box.min.z, box.max.z]) {
      if (v.set(x, box.max.y, z).applyMatrix4(camera.matrixWorldInverse).z > -camera.near) continue;
      y = Math.max(y, v.applyMatrix4(camera.projectionMatrix).y);
    }
    return this.floorRows = [0, 0, W, Math.max(1, Math.min(H, Math.ceil((y * .5 + .5) * H) + 6))];
  }
  /** Light to colours: the reflection for the floor, or the finished picture on the canvas. */
  colour(view) {
    const { uniforms } = this.steps.picture;
    this.read(view, view.now);
    uniforms.tD.value = view.lines.texture;
    uniforms.tL.value = view.light.texture;
    uniforms.tC.value = this.cityNow.texture;
    uniforms.tR.value = view.mirror ? null : this.reflection.texture;
    uniforms.uPulse.value = this.pulse;
    // The leaves it moves are found by where they are in the whole view.
    uniforms.uSway.value = this.shot === this.shots.wide ? this.air.draught : 0;
    this.run("picture", view.mirror ? this.reflection : null, view.mirror ? [this.floorBox()] : null);
    if (view.mirror) return;
    this.steam.material.uniforms.uT.value = this.pulse;
    this.steam.material.uniforms.tP.value = view.now.textures[0];
    this.gl.render(this.steamScene, this.flat);
  }
  /** Paint one screen of a sheet and send only its pixels to the GPU. */
  upload(sheet, name) {
    sheet.changed.delete(name);
    const [x, y, w, h] = this.paint(sheet.surface, name, sheet);
    const box = new THREE.Box2(new THREE.Vector2(x, y), new THREE.Vector2(x + w, y + h));
    this.gl.copyTextureToTexture(sheet.source, sheet.texture, box, new THREE.Vector2(x, H - y - h));
  }
  /** What this screen shows has changed, whichever camera looks at it. */
  repaint(name) {
    const { wide, near } = this.sheets;
    wide.changed.add(name);
    if (near.view && (near.panels.has(name) || !this.panels.has(name))) near.changed.add(name);
  }
  // The next screen to write: first for the view that is shown, or the one that is to come.
  next() {
    const { wide, near } = this.sheets;
    for (const sheet of near.view ? [near, wide] : [wide]) for (const name of sheet.changed) { this.upload(sheet, name); return; }
  }

  /** Everything at once: the first picture, and the lab's still. */
  all(t) {
    this.castShadows();
    this.drawWindow(t);
    for (const view of [this.mirror, this.main]) if (view) {
      view.now.scissorTest = false;
      this.putBack(view);
      this.read(view, view.now);
      this.run("lines", view.lines);
      view.was = [];
      this.draw(view);
      this.colour(view);
    }
    this.count = 0;
    this.whole = false;
  }
  /** The next picture, `t` seconds into the page's life. */
  frame(t) {
    // The rack's own clock: it runs faster while something is going on, and never jumps.
    this.pulse = (this.pulse + Math.max(0, t - (this.was ?? t)) * this.air.hurry) % 3600;
    this.was = t;
    // The first picture of another camera is drawn whole.
    if (this.whole) { this.all(t); this.count++; return; }
    if (this.count % 2 === 0) {
      this.castShadows();
      this.draw(this.main);
    } else {
      if (this.mirror) { this.draw(this.mirror); this.colour(this.mirror); }
      this.next();
    }
    this.drawWindow(t);
    this.colour(this.main);
    // Only now: a turn that fails is tried again, so a fault in one of the two kinds of
    // picture is three bad ones in a row for the stage, and not every second one for ever.
    this.count++;
  }
}
