// /world in three.js: moves the robot. It is an old machine: every joint is a motor that
// starts slowly, runs at one speed, and stops with a small knock. Whoever plays with it says
// what it should do (`goTo`, `lookAt`, `hold`, `pointAt`, `mood`); this turns the joints
// (robot.js) towards that, a little every tick. When and why is live.js's affair.
import { THREE, camera, onBack } from "./kit.js";
import { clamp } from "./ease.js";
import { makeLife, tickLife } from "./life.js";
import { FACING, PLACES, SIGHTS, TIPS, TOWARDS } from "./places.js";
import { faceOf } from "./robot_faces.js";
import { arrived, makeWalk, setOut, tickWalk, wrap } from "./walk.js";

const HIP = .98, KNEE = .40, SHIN = .44, SOLE = .14, SIDE = .135;   // metres, of the unscaled robot
const DOWN = -1.1;                                                  // from here on an arm that sinks may come in
const REACH = .86;                                                   // shoulder to fingertip, straight
const { PI, abs, acos, asin, atan2, cos, hypot, max, min, sign, sin, sqrt } = Math;

// How an arm hangs: forward (negative is up in front), out to the side, the elbow, the hand shut.
const HANG = { R: [.06, .07, -.16, 0], L: [-.10, .07, -.42, 0] };
/** What it can do with its body: only what differs from standing there. Radians and metres. */
export const POSES = {
  stand: {},
  think: { R: [-.95, -.42, -1.95, .5], nod: .05, tilt: .10 },
  // The elbow well out, the forearm up in the light, an open hand between its head and the screens.
  raise: { L: [-.70, .60, -2.10, .1], nod: -.10, bow: -.05 },
  slump: { R: [-.30, .02, -.05, 0], L: [-.34, .02, -.08, 0], nod: .48, bow: .34, sink: .05 },
  low: { R: [-.08, .04, -.10, 0], L: [-.12, .04, -.16, 0], nod: .22, bow: .13, sink: .02 },
  start: { R: [-.35, .38, -.85, 0], L: [-.35, .38, -.85, 0], nod: -.14, bow: -.10 },
  shrug: { R: [-.25, .45, -1.25, 0], L: [-.25, .45, -1.25, 0], tilt: .12 },
  lean: { nod: -.04, bow: .16 },
  wave: { L: [-.70, .60, -2.10, 0], nod: -.04 },
  reach: { R: [-1.20, -.10, -.45, .2], bow: .10 },
  hand: { L: [-.75, -.12, -1.45, .1], nod: .30, look: .35 },
  nap: { nod: .34, bow: .10, sink: .02, R: [.02, .04, -.06, 0], L: [0, .04, -.10, 0] },
};
const OVER = {                         // laid over the rest while it lasts: seconds, swings
  nod: { lasts: 1.7, swings: 2, nod: .20 }, shake: { lasts: 2.0, swings: 2, look: .34 },
  wave: { lasts: 2.4, swings: 3, elbow: .34, arm: 1 }, tap: { lasts: 1.6, swings: 3, elbow: .16, arm: 0 },
};

// A motor: runs towards `to`, no faster than `most`, and brakes in time.
const motor = (at, most, pull) => ({ at, home: at, to: at, speed: 0, most, pull, knock: 0, since: 9 });
function run(m, dt) {
  const left = m.to - m.at, stop = sqrt(2 * m.pull * abs(left)), want = sign(left) * min(m.most, stop);
  m.speed += clamp(want - m.speed, -m.pull * dt, m.pull * dt);
  const by = m.speed * dt;
  m.since += dt;
  if (abs(by) >= abs(left) && by * left >= 0) {
    if (abs(m.speed) > m.most * .25) { m.knock = sign(m.speed) * m.most * .012; m.since = 0; }
    m.at = m.to; m.speed = 0;
  } else m.at += by;
}
const reading = (m) => m.at + (m.since < .5 ? m.knock * sin(m.since * 22) * (1 - m.since * 2) : 0);

/** `robot`: what buildRobot made, already welded. -> see the methods. */
export function makePuppet({ group, joints, faces }) {
  const size = group.scale.x, { chest, waist, head, hip, knee, ank, arm, elbow, wrist, fingers } = joints;
  const built = [...hip, ...knee, ...ank].map((o) => o.rotation.clone()), curl = fingers.map((hand) => hand.map((f) => f.map((o) => o.rotation.x)));
  const { home } = PLACES, walk = makeWalk(home.x, home.z, home.turn, SIDE * size), life = makeLife(11);
  const chestY = chest.position.y, waistY = waist.position.y;
  const m = {
    look: motor(head.rotation.y, 1.5, 5), nod: motor(head.rotation.x, 1.1, 5), tilt: motor(head.rotation.z, .8, 4),
    turn: motor(0, .7, 2.5), bow: motor(chest.rotation.x, .6, 2.2), sink: motor(0, .16, .7),
    R: HANG.R.map((v, i) => motor(v, i === 3 ? 4 : 1.7, i === 3 ? 20 : 5.5)), L: HANG.L.map((v, i) => motor(v, i === 3 ? 4 : 1.7, i === 3 ? 20 : 5.5)),
    lampR: 0, lampG: 0, lampB: 0,
  };
  const single = [m.look, m.nod, m.tilt, m.turn, m.bow, m.sink], arms = [m.R, m.L];
  let place = "home", sight = null, tip = null, pose = POSES.stand, base = POSES.stand, over = null, overAt = 0, idle = false, face = "calm", lamp = null;
  const v = new THREE.Vector3(), w = new THREE.Vector3(), ray = new THREE.Vector3(), eye = camera.position;

  // Head and chest towards a point; what they cannot do is left.
  function gaze() {
    const own = pose.look ?? base.look;
    m.nod.to = m.nod.home + (pose.nod ?? base.nod ?? 0);
    m.tilt.to = m.tilt.home + (pose.tilt ?? base.tilt ?? 0);
    m.look.to = own ?? m.look.home; m.turn.to = 0;
    if (sight) {
      const dx = sight.x - walk.x, dz = sight.z - walk.z, round = wrap(atan2(dx, dz));
      // Behind it: round the side its body is turned to.
      const away = clamp(abs(round) > 2 ? sign(walk.goal.yaw + .2) * 3 : round, ...FACING) - walk.yaw;
      const chestBy = clamp(away * .3, -.42, .42);
      m.turn.to = chestBy;
      m.look.to = clamp(away - chestBy, -1.25, 1.25);
      m.nod.to = clamp(atan2(1.75 - sight.y, hypot(dx, dz)), -.42, .30) + (pose.nod ?? 0) * .12;
    } else if (idle) {
      const g = life.habits[1], u = g.at / g.lasts;
      if (g.at >= 0 && u < .7) m.look.to += .34 * g.side * g.size;
    }
  }
  // The left arm so that the finger comes to lie on a pixel, on the far side of the robot.
  function aim() {
    onBack(tip[0], tip[1], 0).sub(eye).normalize().toArray(aim.ray);
    ray.fromArray(aim.ray);
    w.copy(arm[1].position); chest.localToWorld(w);
    v.copy(eye).sub(w);
    const b = v.dot(ray), c = v.lengthSq() - (REACH * size) ** 2, d = b * b - c;
    v.copy(eye).addScaledVector(ray, -b + sqrt(max(0, d)));
    chest.worldToLocal(v).sub(arm[1].position).normalize();
    const [forward, out, bend, shut] = m.L;
    forward.to = atan2(-v.z, -v.y); out.to = asin(clamp(v.x, -1, 1)); bend.to = -.02; shut.to = 1;
    if (forward.to > 1.2) forward.to -= 2 * PI;
  }
  aim.ray = [0, 0, 0];

  function legs() {
    const s = sin(walk.yaw), c = cos(walk.yaw), going = walk.going, sink = reading(m.sink) + .035 * going;
    const [a, b] = walk.feet, over_ = clamp((b.y - a.y) / .045, -1, 1);       // + when its right foot is up
    const sway = .022 * over_, bob = .012 * (abs(a.y) + abs(b.y)) / .045;
    group.position.set(walk.x, 0, walk.z);
    group.rotation.y = walk.yaw;
    waist.position.set(sway, waistY - sink + bob * going, 0);
    chest.position.set(sway, chestY - sink + bob * going, 0);
    waist.rotation.z = -.03 * over_ * going;
    for (let i = 0; i < 2; i++) {
      const f = walk.feet[1 - i], own = i ? SIDE : -SIDE, dx = (f.x - walk.x) / size, dz = (f.z - walk.z) / size;
      const x = dx * c - dz * s - own - sway, z = dx * s + dz * c, y = SOLE + f.y / size - (HIP - sink + bob * going);
      hip[i].position.set(own + sway, HIP - sink + bob * going, 0);
      const flat = hypot(y, x), d = clamp(hypot(flat, z), .3, KNEE + SHIN - 1e-4);
      const bend = PI - acos(clamp((KNEE * KNEE + SHIN * SHIN - d * d) / (2 * KNEE * SHIN), -1, 1));
      const lead = atan2(SHIN * sin(bend), KNEE + SHIN * cos(bend)), way = atan2(z, flat);
      const rest = 1 - clamp(max(going, sink * 40, hypot(x, z) * 30), 0, 1);
      // Standing it stands as it was built.
      const [bh, bk, ba] = [built[i], built[2 + i], built[4 + i]];
      hip[i].rotation.set((-way - lead) * (1 - rest) + bh.x * rest, bh.y * rest + wrap(f.yaw - walk.yaw) * (1 - rest), atan2(x, -y) * (1 - rest));
      knee[i].rotation.x = bend * (1 - rest) + bk.x * rest;
      ank[i].rotation.x = (way + lead - bend + f.pitch) * (1 - rest) + ba.x * rest;
    }
  }

  function lay() {
    const o = over && OVER[over], u = o ? overAt / o.lasts : 0, wave = o ? sin(2 * PI * o.swings * u) * min(1, 4 * u, 4 * (1 - u)) : 0;
    chest.rotation.set(reading(m.bow), reading(m.turn), 0);
    head.rotation.set(reading(m.nod) + (o?.nod ?? 0) * wave, reading(m.look) + (o?.look ?? 0) * wave, reading(m.tilt));
    for (let i = 0; i < 2; i++) {
      const [forward, out, bend, shut] = arms[i], side = i ? 1 : -1;
      arm[i].rotation.x = reading(forward); arm[i].rotation.z = side * reading(out);
      elbow[i].rotation.x = reading(bend) + (o?.elbow ?? 0) * wave * (o?.arm === i);
      for (let k = 0; k < 4; k++) {
        const straight = tip && i === 1 && k === 1, by = straight ? 0 : shut.at * (k === 3 ? 1.1 : -1.3);
        fingers[i][k][0].rotation.x = curl[i][k][0] + by; fingers[i][k][1].rotation.x = straight ? 0 : curl[i][k][1] + by;
      }
    }
    if (tip) wrist[1].rotation.x = 0;
    const blink = life.habits[0];
    faces.lids(blink.at >= 0 ? 1 - .88 * sin(PI * blink.at / blink.lasts) ** 2 : 1);
    faces.slide(clamp((m.look.to - m.look.at) * .05, -.02, .02));
  }

  const toLamp = (dt) => { const k = lamp ? min(1, dt * 3) : 1, want = faces.lamp; lamp ??= [0, 0, 0]; for (let i = 0; i < 3; i++) lamp[i] += (want[i] - lamp[i]) * k; };
  const near = () => m.L.every((one) => abs(one.to - one.at) < .06);
  function setMood(name) { face = name; faces.show(faceOf(name)); }
  setMood(face);

  return {
    walk, motors: m,
    /** One of PLACES; `turn`: which way to face there. */
    goTo(name, turn = PLACES[name].turn) { place = name; const { x, z } = PLACES[name]; setOut(walk, x, z, turn); },
    /** Turn the whole body to a sight, or (null) back to how one stands here. */
    turnTo(name) { const { x, z } = walk.goal; setOut(walk, x, z, name ? TOWARDS[name] : PLACES[place].turn); },
    /** Eyes, head and chest: one of SIGHTS, "us", or null for nowhere in particular. */
    lookAt(name) { sight = name === "us" ? null : SIGHTS[name] ?? null; },
    /** One of POSES, until told otherwise. */
    hold(name) { pose = POSES[name] ?? POSES.stand; tip = null; },
    /** How it holds itself when it holds nothing: `low` when it goes badly. */
    carry(name) { base = POSES[name] ?? POSES.stand; },
    pointAt(name) { tip = TIPS[name] ?? null; },
    /** `nod`, `shake`, `wave`, `tap`: once, over whatever it does. */
    once(name) { over = Object.hasOwn(OVER, name) ? name : null; overAt = 0; },
    mood: setMood,
    get face() { return face; }, get place() { return place; }, get pointing() { return Boolean(tip) && near(); },
    get there() { return arrived(walk) && walk.going === 0; }, 
    /** The middle of its head, in the room. */
    headAt: (out) => head.localToWorld(out.set(0, .19, .02)),
    /** The light of its face, [red, green, blue], as it is now. */
    get lamp() { return lamp ?? faces.lamp; },
    /** `free`: it has nothing to do, so it may glance about. */
    tick(dt, free = false) {
      idle = free;
      tickLife(life, dt);
      tickWalk(walk, dt);
      if (over && (overAt += dt) >= OVER[over].lasts) over = null;
      m.bow.to = m.bow.home + (pose.bow ?? base.bow ?? 0);
      m.sink.to = pose.sink ?? base.sink ?? 0;
      for (let i = 0; i < 2; i++) { const key = i ? "L" : "R", to = pose[key] ?? base[key] ?? HANG[key]; for (let k = 0; k < 4; k++) arms[i][k].to = to[k]; }
      // An arm that has pointed comes down at its side: folded in first it would pass before the chart.
      if (!tip && !pose.L && m.L[0].at < DOWN) m.L[1].to = max(m.L[1].at, HANG.L[1]);
      gaze();
      if (tip) aim();
      for (let i = 0; i < single.length; i++) run(single[i], dt);
      for (let k = 0; k < 4; k++) { run(m.R[k], dt); run(m.L[k], dt); }
      legs();
      lay();
      toLamp(dt);
      group.updateMatrixWorld(true);
    },
    /** As it was built, for the lab's still. */
    rest() {
      setMood("calm"); sight = tip = over = null; pose = base = POSES.stand;
      for (const one of [...single, ...m.R, ...m.L]) Object.assign(one, { at: one.home, to: one.home, speed: 0, since: 9 });
      Object.assign(walk, makeWalk(home.x, home.z, home.turn, SIDE * size)); place = "home";
      life.habits.forEach((h) => { h.at = -1; });
      legs(); lay(); lamp = [...faces.lamp]; group.updateMatrixWorld(true);
    },
  };
}
