// /world in three.js: every pose, as numbers for skeleton.js. Written in the chair's own axes
// (he faces -x, +z is our side); `place` puts chair and man in the room:
// x, z, and how the chair is swivelled. `on` takes a point in room coordinates.
const on = (place, x, y, z) => { const c = Math.cos(place[2]), s = Math.sin(place[2]), dx = x - place[0], dz = z - place[1]; return [dx * c - dz * s, y, dx * s + dz * c]; };
const lying = {
  place: [-1.27, 2.42, .16], rec: .80, headrest: -.05,
  pelvis: [-.09, .600, 0], pelvisR: [0, 1.0, 0], chestR: [.05, .90, .04], neckR: [0, .65, .10], headR: [.80, .55, .30],
  shoulderN: [.0, -.012], shoulderF: [.0, -.006],
  handN: { at: [-.08, .700, .272], pole: [.6, -.14, .6], dir: [-.85, -.42, -.12], back: [-.35, .86, .36], curl: .55, thumb: 1.3 },
  handF: { at: [-.20, .725, -.12], pole: [.4, -.4, -1], dir: [-.80, -.45, .30], back: [-.36, .9, .2], curl: .5, thumb: .8 },
  footN: { at: [-.55, .085, .22], pole: [-.6, 1, .25], turn: .35, pitch: 0, tip: .05 },
  footF: { at: [-.76, .092, -.10], pole: [-.3, 1, -.1], turn: -.12, pitch: .12, tip: .05 },
  face: 'asleep',
};
const W = [-1.10, 1.95, -.45], K = [-1.17, 1.70, -.85];
export const POSES = {
  asleep: lying,
  resting: { ...lying, headR: [.40, .60, .22], face: 'resting' },
  watching: {
    ...lying, place: W, rec: .46, headrest: 0,
    pelvis: [.0, .595, 0], pelvisR: [0, .55, 0], chestR: [-.10, .42, 0], neckR: [0, .16, 0], headR: [.58, .10, 0],
    handN: { at: [-.08, .690, .270], pole: [.6, -.6, .6], dir: [-.9, -.42, -.12], back: [-.2, .95, .2], curl: .5, thumb: .5 },
    handF: { at: on(W, -.86, .812, 1.41), pole: [.5, -.6, -.6], dir: [-.98, -.10, .10], back: [0, 1, .1], curl: .35, thumb: .5 },
    footN: { at: [-.44, .085, .21], pole: [-1, 1, .1], turn: .25, pitch: 0, tip: 0 }, footF: { at: [-.64, .085, -.10], pole: [-1, 1, 0], turn: -.1, pitch: 0, tip: 0 }, face: 'watching',
  },
  working: {
    ...lying, place: K, rec: .26, headrest: .02,
    // He leans in, so that his head is left of the lamp: right before it, the shade was a band in his hair.
    pelvis: [.0, .595, 0], pelvisR: [0, .24, 0], chestR: [0, -.10, 0], neckR: [0, -.25, 0], headR: [.22, -.06, 0],
    handN: { at: on(K, -1.42, .872, 1.41), pole: [.5, -1, .5], dir: [-.93, -.20, -.35], back: [-.2, 1, 0], curl: .55, thumb: .5 },
    handF: { at: on(K, -1.20, .872, 1.36), pole: [.3, -1, -.6], dir: [-.93, -.20, -.2], back: [-.2, 1, 0], curl: .55, thumb: .4 },
    footN: { at: [-.30, .085, .17], pole: [-1, 1, 0], turn: .2, pitch: 0, tip: 0 }, footF: { at: [-.46, .085, -.13], pole: [-1, 1, 0], turn: -.1, pitch: 0, tip: 0 }, face: 'working',
  },
  tense: {
    ...lying, place: [-1.27, 2.42, .22], rec: .36, headrest: 0,
    pelvis: [-.08, .595, 0], pelvisR: [0, -.35, 0], chestR: [.05, -.85, 0], neckR: [0, -.80, 0], headR: [.38, -.30, .0],
    handN: { at: [-.60, .655, .08], pole: [.6, -.7, .5], dir: [-.55, -.75, -.25], back: [-.7, .5, .2], curl: .5, thumb: 1.2 },
    handF: { at: [-.632, .890, -.040], pole: [.25, -1, -.5], dir: [.22, 1, .16], back: [-1, .2, .1], curl: .7, thumb: .6 },
    footN: { at: [-.42, .085, .20], pole: [-1, 1, .1], turn: .3, pitch: 0, tip: 0 }, footF: { at: [-.34, .142, -.15], pole: [-1, 1, -.1], turn: -.1, pitch: -.3, tip: 0 }, face: 'tense',
  },
  pleased: {
    ...lying, place: [-1.27, 2.42, .05], rec: .55, headrest: 0,
    pelvis: [-.02, .595, 0], pelvisR: [0, .60, 0], chestR: [0, .46, .03], neckR: [0, .25, 0], headR: [.45, .16, .06],
    handN: { at: [-.06, .690, .270], pole: [.5, -.6, .7], dir: [-.9, -.42, -.12], back: [-.3, .9, .3], curl: .55, thumb: 1.2 },
    handF: { at: [-.19, .96, -.25], pole: [.2, -1, -.5], dir: [-.12, 1, .10], back: [-.55, .1, -.8], curl: 1.75, thumb: -.2 },
    footN: { at: [-.50, .085, .22], pole: [-1, 1, .2], turn: .35, pitch: 0, tip: 0 }, footF: { at: [-.72, .085, -.10], pole: [-1, 1, 0], turn: -.1, pitch: 0, tip: 0 }, face: 'pleased',
  },
  // Both arms over his head, eyes shut, legs long.
  stretching: {
    ...lying, place: W, rec: .60, headrest: 0,
    pelvis: [.0, .595, 0], pelvisR: [0, .62, 0], chestR: [0, .62, 0], neckR: [0, .45, 0], headR: [.50, .42, .08],
    handN: { at: [.58, 1.33, .15], pole: [-.2, .4, 1], dir: [.62, .72, -.30], back: [.8, -.3, .3], curl: .7, thumb: .4 },
    handF: { at: [.57, 1.35, -.10], pole: [-.4, .5, -1], dir: [.62, .72, .30], back: [.8, -.3, -.3], curl: .7, thumb: .4 },
    footN: { at: [-.60, .085, .20], pole: [-1, 1, .1], turn: .25, pitch: .15, tip: 0 }, footF: { at: [-.74, .085, -.10], pole: [-1, 1, 0], turn: -.1, pitch: .15, tip: 0 }, face: 'stretching',
  },
};
