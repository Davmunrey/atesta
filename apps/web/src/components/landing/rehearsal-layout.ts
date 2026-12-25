/** Where each sheet sits in every scene of the home's audit rehearsal (landing-legal amendment A8). */
import { blocks, type Box, frame, loose, noise, pile, pileTop, type Placement, type Stage, type Viewport } from "./stage-layout";

export const REHEARSAL_SCENES = ["hero", "sample", "question", "answer", "repeat", "frameworks"] as const;
export type RehearsalScene = (typeof REHEARSAL_SCENES)[number];
export type SheetTile = { group: string; sampled: boolean };

/** The sample stays in view as one or two rows, over the card that talks about it. */
const STRIP = { wide: { across: 5, gap: 6, drop: 0.07 }, narrow: { across: 10, gap: 4, drop: 0 } };
const strip = (wide: boolean) => STRIP[wide ? "wide" : "narrow"];
/** Beside the copy the five columns are as wide as the card under them. */
const stripScale = (wide: boolean, region: Box, tile: { width: number }) =>
  wide ? Math.min(1.5, ((region.width + STRIP.wide.gap) / STRIP.wide.across - STRIP.wide.gap) / tile.width) : 1;


/** The room under the sample's rows. */
export function cardBox({ wide, region, tile }: Stage<RehearsalScene>): Box {
  const { gap, drop } = strip(wide);
  const rows = wide ? 2 : 1;
  const top = region.y + region.height * drop + rows * (tile.height * stripScale(wide, region, tile) + gap) + (wide ? 18 : 6);
  return { x: region.x, y: top, width: region.width, height: region.y + region.height - top };
}

export function layoutRehearsal(tiles: readonly SheetTile[], groups: readonly string[], view: Viewport): Stage<RehearsalScene> {
  const { wide, region } = frame(view);
  const columns = wide ? 7 : view.width >= 640 ? 15 : 10;
  const { tile, labels, grid } = blocks(tiles, groups, region, wide, columns);
  const { across, gap, drop } = strip(wide);
  const up = stripScale(wide, region, tile);
  const step = { x: tile.width * up + gap, y: tile.height * up + gap };
  const order = tiles.flatMap((t, i) => t.sampled ? [i] : []);
  const at = (i: number): Placement => {
    const slot = order.indexOf(i);
    // A tile grows from its centre.
    return { x: region.x + (slot % across) * step.x + tile.width * (up - 1) / 2, y: region.y + region.height * drop + Math.floor(slot / across) * step.y + tile.height * (up - 1) / 2, turn: 0, scale: up, opacity: 1 };
  };
  // Drawn from the pile: the ten stand up, straight and evenly spaced, between the copy and the
  // pile. A desktop screen has room for two rows of large ones.
  const lifted = wide ? 1.9 : 1.1;
  const spread = Math.min(view.width - 40, wide ? 1176 : 1000) / across;
  // On a phone the row of ten is between the copy and the pile, which leaves it room.
  const drawnOver = wide ? view : { ...view, inkBottom: view.inkBottom + tile.height * lifted + 10 };
  const first = wide
    ? Math.max(view.height * 0.53, view.inkBottom + 32 + tile.height * (lifted - 1) / 2)
    : pileTop(tiles.length, tile, drawnOver) - tile.height * lifted - 10;
  const drawn = (i: number): Placement => {
    const slot = order.indexOf(i);
    const row = Math.floor(slot / across);
    return {
      x: (view.width - spread * across) / 2 + (slot % across + 0.5) * spread - tile.width / 2,
      y: first + view.height * row * 0.13 + (noise(i, 11) - 0.5) * (wide ? 6 : 3), turn: (noise(i, 12) - 0.5) * 5, scale: lifted, opacity: 1,
    };
  };
  const heap = pile(tiles.length, tile, drawnOver);
  const sample = heap.map((p, i) => tiles[i]!.sampled ? drawn(i) : p);
  const kept = grid.map((p, i) => tiles[i]!.sampled ? at(i) : { ...p, y: p.y + 24, scale: 0.94, opacity: 0 });
  return { wide, tile, region, labels, scenes: { hero: loose(tiles.length, tile, view), sample, question: kept, answer: kept, repeat: kept, frameworks: grid } };
}
