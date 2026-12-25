/** Where each of the 73 measures sits in every scene of the ENS story (landing-legal amendment A6). */
import { blocks, frame, loose, noise, pile, type Stage, type Viewport } from "./stage-layout";

export type Tile = { group: "org" | "op" | "mp"; focus: boolean };
export const SCENES = ["hero", "tender", "order", "category", "measure", "progress", "dossier"] as const;
export type Scene = (typeof SCENES)[number];

const GROUPS = ["org", "op", "mp"] as const;

export function layoutStage(tiles: Tile[], view: Viewport): Stage<Scene> {
  const { wide, region } = frame(view);
  const columns = wide ? Math.max(5, Math.floor((region.width + 6) / 90)) : view.width >= 640 ? 12 : 10;
  const { tile, labels, grid } = blocks(tiles, GROUPS, region, wide, columns);
  const middle = { x: region.x + (region.width - tile.width) / 2, y: region.y + (region.height - tile.height) / 2 };
  return {
    wide, tile, region, labels,
    scenes: {
      hero: loose(tiles.length, tile, view), tender: pile(tiles.length, tile, view), order: grid, category: grid, progress: grid,
      // One measure comes forward; the others step back towards it and make room.
      measure: grid.map((p, i) => tiles[i]!.focus
        ? { ...middle, turn: 0, scale: 2.4, opacity: 0 }
        : { ...p, x: p.x + (middle.x - p.x) * 0.06, y: p.y + (middle.y - p.y) * 0.06, scale: 0.94, opacity: 0 }),
      // Every measure lands on the same document.
      dossier: grid.map((_, i) => ({ ...middle, y: middle.y + (noise(i, 9) - 0.5) * region.height * 0.5, turn: (noise(i, 10) - 0.5) * 6, scale: 1.1, opacity: 0 })),
    },
  };
}
