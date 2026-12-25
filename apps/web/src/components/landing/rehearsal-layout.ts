/** Where each sheet sits in every scene of the home's audit rehearsal (landing-legal amendment A8). */
import { blocks, type Box, frame, loose, noise, pile, type Placement, type Stage, type Viewport } from "./stage-layout";

export const REHEARSAL_SCENES = ["hero", "sample", "question", "answer", "repeat", "frameworks"] as const;
export type RehearsalScene = (typeof REHEARSAL_SCENES)[number];
export type SheetTile = { group: string; sampled: boolean };

/** The sample stays in view as one or two rows, over the card that talks about it. */
const STRIP = { wide: { across: 5, gap: 6, drop: 0.07 }, narrow: { across: 10, gap: 4, drop: 0 } };
const strip = (wide: boolean) => STRIP[wide ? "wide" : "narrow"];

/** The room under the sample's rows. */
export function cardBox({ wide, region, tile }: Stage<RehearsalScene>): Box {
  const { gap, drop } = strip(wide);
  const rows = wide ? 2 : 1;
  const top = region.y + region.height * drop + rows * (tile.height + gap) + (wide ? 18 : 6);
  return { x: region.x, y: top, width: region.width, height: region.y + region.height - top };
}

export function layoutRehearsal(tiles: readonly SheetTile[], groups: readonly string[], view: Viewport): Stage<RehearsalScene> {
  const { wide, region } = frame(view);
  const columns = wide ? 7 : view.width >= 640 ? 15 : 10;
  const { tile, labels, grid } = blocks(tiles, groups, region, wide, columns);
  const { across, gap, drop } = strip(wide);
  const order = tiles.flatMap((t, i) => t.sampled ? [i] : []);
  const at = (i: number): Placement => {
    const slot = order.indexOf(i);
    return { x: region.x + (slot % across) * (tile.width + gap), y: region.y + region.height * drop + Math.floor(slot / across) * (tile.height + gap), turn: 0, scale: 1, opacity: 1 };
  };
  // Drawn from the pile: the ten stand up, straight and evenly spaced, over what stays down.
  const lifted = wide ? 1.35 : 1.1;
  const spread = Math.min(view.width - 40, 1000) / across;
  const drawn = (i: number): Placement => {
    const slot = order.indexOf(i);
    const row = Math.floor(slot / across);
    return {
      x: (view.width - spread * across) / 2 + (slot % across + 0.5) * spread - tile.width / 2,
      y: view.height - tile.height * lifted * ((wide ? 3.1 : 2.6) - row * 1.5) + (noise(i, 11) - 0.5) * 6, turn: (noise(i, 12) - 0.5) * 5, scale: lifted, opacity: 1,
    };
  };
  const heap = pile(tiles.length, tile, view);
  const sample = heap.map((p, i) => tiles[i]!.sampled ? drawn(i) : p);
  const kept = grid.map((p, i) => tiles[i]!.sampled ? at(i) : { ...p, y: p.y + 24, scale: 0.94, opacity: 0 });
  return { wide, tile, region, labels, scenes: { hero: loose(tiles.length, tile, view), sample, question: kept, answer: kept, repeat: kept, frameworks: grid } };
}
