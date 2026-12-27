// /world in three.js: the page. It builds the room, asks for the state, listens to the one
// live stream, reports its heartbeat and starts the loop. The same contracts as
// ../world/main.js and ../world/boot.js, without PIXI. Failures go to
// `window.__roomFail`, which the page's inline script defines (api/renderer_choice.py).
//
//   what is true      Python's facts -> fresh.js (how long they may be believed) ->
//                     guesses.js (what the page has seen of a guess) -> feed.js -> screens.js;
//                     news.js has the words of a top alert, and asks for the facts after an event
//   what is drawn     room.js builds it, renderer.js draws it, stage.js runs the loop
//   who does what     live.js decides for the robot and puppet.js moves it; trader.js picks one
//                     of the bodies a worker made (bodies.js); speech.js says Python's lines
//   what is seen from where   cuts.js decides, cameras.js has the views, renderer.js cuts
//   what else moves   traffic.js, air.js (hour, weather, the light of an event)

import { ask, askData } from "./ask.js";
import { WORLD_CONFIG, fallback } from "../world/config.js";
import { SWELL_TIER } from "../world/rules.js";
import { tierOf } from "../world/tiers.js";
import { fetchBodies } from "./bodies.js";
import { BARS_POLL_MS, CHARTS, makeFeed } from "./feed.js";
import { makeTrust } from "./fresh.js";
import { makeGuesses } from "./guesses.js";
import { makeCuts } from "./cuts.js";
import { THREE, WIDE } from "./kit.js";
import { STAGE, ageOf, makeLive } from "./live.js";
import { makeNews } from "./news.js";
import { pack } from "./pack.js";
import { panels } from "./panels.js";
import { makePuppet } from "./puppet.js";
import { LAMPS, RoomRenderer, SIZE } from "./renderer.js";
import { buildRoom } from "./room.js";
import { paintScreen } from "./screens.js";
import { boxOf, makeSpeech } from "./speech.js";
import { createStage } from "./stage.js";
import { makeTrader } from "./trader.js";
import { makeBody } from "./trader_core.js";
import { drive } from "./traffic.js";

const REFRESH_MS = 60000;
const BEAT_MS = 15000;
const FACTS_WAIT_MS = 3000;        // a verdict's stamp waits for the facts no longer
const RECENT_MS = 30000;           // what came so long before the room is drawn again is still news
const TRADER_WAIT_MS = 5000;       // the first picture waits for the trader no longer
const PREPARE_AT = 4, PREPARE_EVERY = .7;   // s: the close-ups are made after the first pictures, a step at a time
const FACE = LAMPS.indexOf("robot"), FACE_POWER = .85 / Math.PI;

let stage = null;
let beatTimer = null;
let picture = null;                // the renderer (renderer.js)
let feed = null;                   // what the screens say (feed.js)
let guesses = null;                // the robot's guesses, as the glass tells them (guesses.js)
let news = null;                   // the words of a top alert (news.js)
let robot = null;                  // its joints (puppet.js)
let live = null;                   // what it does (live.js)
let trader = null;                 // what he does (trader.js)
let speech = null;                 // what they say (speech.js)
let cuts = null;                   // which camera (cuts.js)
let bodies = null, wardrobe = null, heldLight = null;
let alarm = null;                  // the event that has lit the beacon, till it is told
const hooks = new WeakMap();       // verdict -> what guesses.js does when it is told
let litAt = 0;                     // when an event last lit something, by the wall clock
let missed = [];                   // what came while nothing was drawn: {came, act, drop}
let facts = null;                  // the last `data.room.facts`
const trust = makeTrust();         // how long they may be believed (fresh.js)
let known = false;                 // a state with facts has been shown
let bakeMs = 0, firstFrameMs = null;
let held = false;                  // the lab holds everything still

// A screen has something else to say. The light it throws into the room goes with it.
function changed(name) {
  if (!picture) return;
  picture.repaint(name);
  if (LAMPS.includes(name)) picture.gain[name] = feed.data[name] && !feed.data[name].quiet ? 1 : 0;
}

const chartOf = (symbol) => CHARTS[WORLD_CONFIG.symbols.indexOf(symbol)] ?? null;

function buildPicture({ renderer }) {
  const built = buildRoom();
  picture = new RoomRenderer(renderer, built, {
    panels, paint: (surface, name, { view, panels: at }) => (name === "speech" ? speech.paint(surface, view) : paintScreen(surface, name, feed.data[name], at.get(name))),
  });
  for (const name of panels.keys()) changed(name);
  robot = makePuppet(built.robot);
  wardrobe = built.wardrobe;
  trader = makeTrader({ has: (name) => name in picture.movers.trader, show: (name) => picture.show("trader", name) });
  bodies = fetchBodies({
    keep: (name, head, buf) => { picture.add("trader", name, wardrobe.body(head, buf)); },
    build: (name) => pack(makeBody(name)),
  });
  live = makeLive({ robot, trader, chartOf, judged: (symbol, told) => hooks.get(told) ?? guesses.verdict(symbol, told), soon: () => guesses.soon(), open: () => guesses.open(),
    notify: staged, watched: () => cuts.view !== "wide" });
  cuts = makeCuts({ on: WORLD_CONFIG.renderer.closeups !== false });
  speech = makeSpeech({ headOf, blocked: (view) => picture.glass(view).map(boxOf), write: () => picture.repaint("speech"), ready: () => !picture.changed.has("speech"),
    show: (on) => picture.show("bubble", on ? "sign" : null) });
  picture.add("bubble", "sign", speech.mover);
}

// Where a head is in the picture, [x, y, w, h], for the bubble beside it.
const spot = new THREE.Vector3();
function headOf(who, view) {
  const at = who === "robot" ? robot.headAt(spot) : trader.shown && picture.shown.trader ? spot.fromArray(picture.shown.trader.headAt) : null;
  if (!at) return null;
  // As large as it looks from there.
  const [x, y] = view.project(at), k = view.closer(at), [w, h, up] = who === "robot" ? [68, 62, 28] : [40, 48, 24];
  return [x - w * k / 2, y - up * k, w * k, h * k];
}

// A scene of the robot's, as the camera sees it.
function staged(how, job) {
  if (job.event && job.event === alarm && how !== "start" && how !== "moment") calmed();
  if (job.idle || how === "stale") return;      // stale: it was only waiting
  const chart = job.symbol ? chartOf(job.symbol) : null, what = { kind: job.story ?? "event", tier: job.tier, chart, place: live?.stand(job) };
  if (how === "start") cuts.coming(what);
  else if (how === "moment") cuts.moment({ ...what, place: robot.place });
  else cuts.over();
}
// What lit the beacon has been told, or will not be.
function calmed() {
  alarm = null;
  picture.air.told();
}
const canSee = (who) => {
  if (picture.shot.view === WIDE) return true;
  const head = headOf(who, picture.shot.view);
  return Boolean(head) && head[0] > 0 && head[1] > 0 && head[0] + head[2] < SIZE.width && head[1] + head[3] < SIZE.height;
};
function look(dt) {
  const was = cuts.view, view = cuts.tick(dt, {
    ready: (name) => picture.canCut(name), clear: (name) => speech.fits(picture.shots[name].view), still: live.still,
    // Nobody has anything to do, and he is not on his way from one pose to the next.
    quiet: live.free && !live.waiting && !speech.now && trader.settled && trader.pose === "watching" });   // his best side
  if (view !== was) {
    picture.cut(view);
    speech.seen(picture.shot.view);
  } else if (view === "wide" && cuts.next) picture.cue(cuts.next, speech.now ? ["speech"] : []);
}
let made = 0;
function prepare(seconds) {
  if (WORLD_CONFIG.renderer.closeups === false || seconds < PREPARE_AT || seconds - made < PREPARE_EVERY) return;
  made = seconds;
  picture.prepare();
}

function bake(seconds) {
  const from = performance.now();
  picture.bake(seconds);
  bakeMs = Math.round(performance.now() - from);
}

// What Python said last, with every guess as far as it has been told.
function tell() {
  feed.tell(guesses.faced(trust.faced(facts)), guesses.marks(), news.now);
}

// The screens before the room knows anything: the coins' names and that it is starting up
// (written by Python, in the page's config). The others are still off.
function waiting() {
  if (!known) feed.tell(WORLD_CONFIG.waiting);
}

async function refresh() {
  news.asked();
  try {
    const world = await askData("/world/state?room=1");
    if (!world) { waiting(); return; }
    facts = world.room?.facts ?? null;
    if (facts) known = true;
    trust.heard(facts);
    if (known) { guesses.update(facts); tell(); } else waiting();
    if (world.room) picture.air.tell(world.room);      // without one the window stays as it is
    live.feel(world.room?.cast?.robot);
    trader.market(world.room?.cast?.market);
  } catch (e) {
    // A transient API blip must never blank the stream: keep the last frame. Said once a
    // minute at most, so a bug in drawing a state is not a silent one.
    console.warn("room: refresh failed", e);
    waiting();
  }
}

// An event arrives. With a verdict the room asks for the facts at once, which are up to a
// minute behind it, and the stamp waits for them a little: so the robot's record and the log
// change with the stamp. An answer that does not come is not waited for long. Any other
// event that the log will have makes the room ask too, but never often (news.js).
// An event is dated by its bar. One that comes very late is history: nobody acts it, but a
// verdict is still true, so its chart says it and lets the next guess in.
function react(event) {
  if (!event) return;
  if (event.event_type === "commentary_spoken") { say(event); return; }
  const verdict = event.room?.verdict, came = Date.now();
  let gone = false, lit = false;
  // The light an event throws into the room. A verdict's comes with its stamp: before that
  // it would give the end away.
  const light = () => { if (!lit) { lit = true; litAt = Date.now(); if (picture.air.happens(event) >= SWELL_TIER) alarm = event; } };
  const drop = () => hooks.get(verdict)?.late(true);
  const act = () => {
    if (ageOf(event, Date.now()) > STAGE.stale) { drop(); return; }
    if (!hooks.has(verdict)) light();
    if (live.react(event) === "drop" && event === alarm) calmed();
    news.tell(event);
    if (event.room?.trader) trader.react(event.room.trader);
  };
  const go = () => {
    if (gone) return;
    gone = true;
    if (stage.away()) miss({ came, act, drop }); else act();
  };
  if (!verdict) {
    go();
    if (tierOf(event.event_type, event.severity) >= 1) news.want();
    return;
  }
  // From here on the chart, the record and the log keep the end to themselves.
  if (event.symbol) {
    const { reveal, stamp } = guesses.verdict(event.symbol, verdict), end = (old = false) => { stamp(); if (!old) light(); };
    hooks.set(verdict, { reveal, stamp: end, late: end });
  }
  const late = setTimeout(go, FACTS_WAIT_MS);
  refresh().then(() => { clearTimeout(late); go(); });
}

// Nothing is being drawn, so nobody could see it: it is kept till somebody can, or till it is
// no news any more.
function miss(one) {
  const since = Date.now() - RECENT_MS;
  missed = [...missed, one].filter((it) => it.came >= since || it.drop());
}

// The next picture is the first for a while. OBS stops drawing the page while another scene
// is on program (KI-082), and a laptop sleeps; the room's clock stood still meanwhile, the
// world's did not. What is old by now is not played as if it were new. What came in the
// last seconds is: the director may have switched to the room because of it.
function back(gap) {
  if (held) return;
  const since = Date.now() - RECENT_MS, late = missed;
  missed = [];
  guesses.back(since);
  news.back(since);
  speech.back(since);
  const cut = live.back(since);
  if (gap > RECENT_MS) trader.over();
  if (litAt < since) { alarm = null; picture.air.over(); }
  if ((cut || gap > RECENT_MS) && cuts.view !== "wide") {
    cuts.lost();
    picture.cut("wide");
    speech.seen(WIDE);
  }
  for (const one of late) if (one.came >= since) one.act(); else one.drop();
  if (known) tell();
  refresh();                       // its own timer may have slept too
}

// Python's words for it, with the coins' names, or the director's own line. The trader does
// not talk in his sleep: the robot says it then.
function say(event) {
  const { room, payload } = event;
  if (ageOf(event, Date.now()) * 1000 > RECENT_MS) return;       // it was said long ago
  const who = room?.by === "trader" && trader.awake ? "trader" : "robot";
  speech.say(who, [room?.said, room?.brief, room?.said ? null : payload?.text]);
}

function subscribe() {
  const source = new EventSource("/stream/world/events?room=1");
  source.onmessage = (message) => react(JSON.parse(message.data));
}

function beat() {
  ask("/world/heartbeat", (r) => r.text(), {   // KI-118: an unread reply leaks in OBS's CEF
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page: "world", frames: stage.stats().frames, renderer: "three",
    }),
  }).catch(() => {});   // a failed beat is the watchdog's problem
}

// A room that has given up stops drawing AND stops reporting.
function fail(reason) {
  stage?.stop();
  clearInterval(beatTimer);
  window.__roomFail(reason);
}

function tick(dt) {
  const older = trust.tick();
  const told = guesses.tick(dt), said = news.tick(dt);
  if ((told || said || older) && known && !held) tell();
  if (held) return;
  live.tick(dt);
  robot.tick(dt, live.free);
  trader.tick(dt);
  speech.tick(dt, (who) => (who === "robot" ? live.still : trader.awake) && canSee(who));
  look(dt);
  picture.air.tick(dt);
  wardrobe.lit(heldLight ?? picture.air.light);
  picture.colours[FACE].fromArray(robot.lamp).multiplyScalar(FACE_POWER);
}

async function boot() {
  stage = createStage({ mount: document.getElementById("room"), size: SIZE, onFail: fail });
  feed = makeFeed({ symbols: WORLD_CONFIG.symbols, sign: WORLD_CONFIG.renderer.sign, changed });
  guesses = makeGuesses({ symbols: WORLD_CONFIG.symbols, stage: (job) => live.story(job) });
  news = makeNews({ ask: refresh, taken: guesses.telling });
  buildPicture(stage);
  waiting();
  // The trader's first body is made meanwhile. He may be late; the room is not.
  await Promise.race([bodies.first, new Promise((go) => { setTimeout(go, TRADER_WAIT_MS); })]);
  trader.begin();
  // Everything still is drawn once, before the loop and its checks start.
  bake(0);
  stage.onTick(tick);
  stage.onPicture((seconds) => {
    if (!held) drive(picture.city.cars, seconds);
    picture.frame(held ? 0 : seconds);
    if (!held) prepare(seconds);
  });
  stage.onReturn(back);
  stage.onRestore((seconds) => { cuts.lost(); bake(seconds); speech.seen(WIDE); made = seconds + PREPARE_AT; });
  stage.afterFrame(() => {
    fallback.textContent = "";
    firstFrameMs = Math.round(performance.now());
  });
  stage.start();
  beatTimer = setInterval(beat, BEAT_MS);
  setInterval(refresh, REFRESH_MS);
  subscribe();
  // Bars by polling, one short fetch per chart (KI-013, L4).
  feed.poll();
  setInterval(feed.poll, BARS_POLL_MS);
  await refresh();
  // Read by tools/shoot.py: true once frames showing the first answer (or
  // the lack of one) have been drawn. One screen is sent every second frame.
  const drawn = () => {
    if (picture.changed.size) stage.afterFrame(drawn); else window.__worldDrawn = true;
  };
  stage.afterFrame(drawn);
}

// The lab's approved picture: these words on the screens, every lamp on, nothing moving.
// No button, link or fact leads here; tools/room_lab.py calls it.
function still(data) {
  held = true;
  robot.rest();
  trader.begin();
  feed.all(data);
  for (const lamp of LAMPS) picture.gain[lamp] = 1;
  picture.air.rest();
  wardrobe.lit(picture.air.light);
  drive(picture.city.cars, 0);
  bake(0);
}

window.__world3d = {
  refresh, react, still, stage: () => stage, picture: () => picture, feed: () => feed,
  guesses: () => guesses, air: () => picture.air, robot: () => robot, live: () => live, trader: () => trader, speech: () => speech, cuts: () => cuts, bodies: () => bodies,
  /** Holds the light painted on the trader at {level, tint, glow, beacon, window}; null lets go. */
  traderLight: (light = null) => { heldLight = light; },
  stats: () => stage && { ...stage.stats(), bakes: picture?.bakes ?? 0, bakeMs, firstFrameMs },
};
// Stands the inline "modules never ran" timer down. If that timer already
// fired, the page is on its way out and must not start a second room.
window.__world3dModules = true;
if (!window.__roomFailed) {
  boot().catch((error) => {
    console.error("room boot failed", error);
    fail(error?.roomReason ?? "boot");
  });
}

export { react, refresh, subscribe, boot };
