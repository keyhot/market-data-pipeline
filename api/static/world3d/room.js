// /world in three.js: puts the room together. The order is part of the picture: of two
// things that meet, the one made first gets the dark outline (material.js), and whatever
// moves has to come after everything that stands still.
import { V, room } from "./kit.js";
import { PLACES } from "./places.js";
import { buildCity } from "./city.js";
import { buildFurniture } from "./furniture.js";
import { buildLamps } from "./lamps.js";
import { hangPanels } from "./panels.js";
import { buildRobot } from "./robot.js";
import { buildCables, buildShell } from "./shell.js";
import { makeWardrobe } from "./wardrobe.js";

/**
 * -> {room, floor, lamps, city, robot, wardrobe, cast, first}. `cast`: who moves, with every
 * shape each of them has, `{robot: {standing: Group}}`; `first` the ones shown. The trader's
 * bodies come later from a worker (bodies.js); `wardrobe` makes something to show of each.
 */
export function buildRoom() {
  const shell = buildShell();
  hangPanels();
  buildFurniture(shell);
  buildCables();
  const { x, z, turn } = PLACES.home, robot = buildRobot(V(x, 0, z), turn);
  robot.group.scale.setScalar(.895);
  const wardrobe = makeWardrobe();
  room.updateMatrixWorld(true);
  const lamps = buildLamps(robot.face);
  return { room, floor: shell.floor, lamps, city: buildCity(), robot, wardrobe,
    cast: { robot: { standing: robot.group }, trader: {}, bubble: {} }, first: { robot: "standing", trader: null, bubble: null } };
}
