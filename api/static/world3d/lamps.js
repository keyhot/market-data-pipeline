// /world in three.js: the nine lamps and the light of the night sky. The renderer reads them
// once (renderer.js knows these nine and no other: a tenth means a change of its shader);
// how bright each one is may change every frame, by name, with `renderer.gain`.
import { THREE, V, onBack, room } from "./kit.js";
import { LAMP_FOOT } from "./furniture.js";
import { panels } from "./panels.js";

/** `face`: () => where the light of the robot's face comes from. -> the lamps by name. */
export function buildLamps(face) {
  const pt = (c, i, p, sh, decay = 2, size = 512) => {
    const l = new THREE.PointLight(c, i, 0, decay);
    l.position.copy(p);
    if (sh) {
      l.castShadow = true;
      l.shadow.mapSize.set(size, size);
      l.shadow.bias = -.004;
      l.shadow.normalBias = .02;
      l.shadow.camera.near = .05;
    }
    room.add(l);
    return l;
  };
  const sky = new THREE.HemisphereLight(0x7f94c8, 0x3c4660, .42);
  let moon, street;
  room.add(sky);
  {
    const l = new THREE.DirectionalLight(0x93a6d6, .42);
    l.position.set(-6, 9, 8);
    l.target.position.set(-2.5, .5, 1.5);
    l.castShadow = true;
    l.shadow.mapSize.set(1024, 1024);
    Object.assign(l.shadow.camera, { left: -5, right: 5, top: 4, bottom: -4, near: 1, far: 25 });
    l.shadow.bias = -.002;
    l.shadow.normalBias = .02;
    room.add(moon = l, l.target);
  }
  const mid = (name) => {
    const s = panels.get(name);
    return onBack((s.tl[0] + s.br[0]) / 2, (s.tl[1] + s.br[1]) / 2, .7);
  };
  // The light a screen gives off, in front of it.
  const chart1 = pt(0x35d6c8, 1.9, mid('chart1'), 1);
  const chart2 = pt(0x35d6c8, .95, mid('chart2'), 0);
  const record = pt(0x35d6c8, .35, mid('record'), 0);
  const log = pt(0x35d6c8, .3, mid('log'), 0);
  const trades = pt(0x35d6c8, .28, V(-1.4, 1.1, .95), 0);
  const robot = pt(0x40f0dc, .85, face(), 1);
  const desk = pt(0xffa03c, .5, LAMP_FOOT.clone().add(V(0, .34, .02)), 1, 1.7);
  {
    const l = new THREE.SpotLight(0x7fb0ea, 120, 0, .5, .4, 2);
    l.position.set(4.6, 3.9, 3.4);
    l.target.position.set(-1.4, .4, 2.5);
    l.castShadow = true;
    l.shadow.mapSize.set(1024, 1024);
    l.shadow.bias = -.002;
    l.shadow.normalBias = .02;
    l.shadow.camera.near = 1;
    room.add(street = l, l.target);
  }
  return { sky, moon, street, chart1, desk, chart2, record, log, trades, robot };
}
