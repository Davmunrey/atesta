/**
 * The geometry the two scroll stories share (landing-legal amendments A6 and A8): the ENS story's 73
 * measures and the home's audit rehearsal. Pure: no DOM and no randomness between two runs, so the
 * server, the tests and every visitor agree. `use-stage.ts` interpolates between two scenes.
 */
export type Placement = { x: number; y: number; turn: number; scale: number; opacity: number };
export type Box = { x: number; y: number; width: number; height: number };
export type Viewport = {
  width: number;
  /** The visible height when the browser's bars are shown. */
  height: number;
  /** The bottom of the hero's copy, so that on a narrow screen no tile starts over the text. */
  heroBottom: number;
  /** The bottom of the first scene's copy at rest: the sheets it talks about lie under it. */
  inkBottom: number;
};
export type Stage<Scene extends string = string> = {
  wide: boolean;
  tile: { width: number; height: number };
  /** The box the tiles and the cards share, beside (or above) the copy. */
  region: Box;
  labels: { x: number; y: number }[];
  scenes: Record<Scene, Placement[]>;
};

/** The content column of the public pages: 73.5rem, with 1.25rem gutters. */
const COLUMN = 1176;
const GUTTER = 20;
export const WIDE = 1024;

/** A repeatable value in [0, 1) for a tile and a purpose. */
export function noise(index: number, salt: number): number {
  const v = Math.sin((index + 1) * 127.1 + salt * 311.7) * 43758.5453;
  return v - Math.floor(v);
}

export function frame({ width, height }: Viewport) {
  const wide = width >= WIDE;
  const column = Math.min(width - GUTTER * 2, COLUMN);
  const left = (width - column) / 2;
  const region: Box = wide
    ? { x: left + column * 0.46, y: 88, width: column * 0.54, height: height - 88 - 48 }
    : { x: GUTTER, y: 12, width: width - GUTTER * 2, height: height * 0.5 - 20 };
  return { wide, column, left, region };
}

/** One block per group, each with its label above. */
export function blocks<G>(tiles: readonly { group: G }[], groups: readonly G[], region: Box, wide: boolean, columns: number) {
  const gap = wide ? 6 : 4;
  const label = wide ? 30 : 22;
  const between = wide ? 14 : 4;
  const rows = groups.reduce((n, g) => n + Math.ceil(tiles.filter((t) => t.group === g).length / columns), 0);
  const free = region.height - groups.length * label - (groups.length - 1) * between;
  const tile = { width: (region.width - (columns - 1) * gap) / columns, height: Math.min(wide ? 40 : 34, Math.max(12, free / rows - gap)) };
  const used = rows * (tile.height + gap) + groups.length * label + (groups.length - 1) * between;
  const labels: Stage["labels"] = [];
  const grid: Placement[] = new Array<Placement>(tiles.length);
  let y = region.y + Math.max(0, (region.height - used) / 2);
  groups.forEach((group) => {
    labels.push({ x: region.x, y });
    y += label;
    let n = 0;
    tiles.forEach((t, i) => {
      if (t.group !== group) return;
      grid[i] = { x: region.x + (n % columns) * (tile.width + gap), y: y + Math.floor(n / columns) * (tile.height + gap), turn: 0, scale: 1, opacity: 1 };
      n += 1;
    });
    y += Math.ceil(n / columns) * (tile.height + gap) + between;
  });
  return { tile, labels, grid };
}

const shuffled = (count: number) => Array.from({ length: count }, (_, i) => i).sort((a, b) => noise(a, 5) - noise(b, 5));

/** The room a tile takes once turned. */
const turned = (tile: Stage["tile"], degrees: number) => {
  const a = Math.abs(degrees) * Math.PI / 180;
  return { width: tile.width * Math.cos(a) + tile.height * Math.sin(a), height: tile.width * Math.sin(a) + tile.height * Math.cos(a) };
};

/** The hero: loose sheets beside or below the copy. Each keeps to its own cell of a lattice, so none covers another. */
export function loose(count: number, tile: Stage["tile"], view: Viewport): Placement[] {
  const { wide, column, left } = frame(view);
  const { width, height, heroBottom } = view;
  const area = wide
    ? { x: left + column * 0.53, y: 92, width: width - (left + column * 0.53) + 24, height: height - 100 }
    : { x: 8, y: heroBottom + 14, width: width - 16, height: Math.max(96, height - heroBottom - 22) };
  const widest = turned(tile, LOOSE_TURN);
  const across = Math.max(4, Math.round(Math.sqrt(count * (area.width / widest.width) / (area.height / widest.height))));
  const cell = { width: area.width / across, height: area.height / Math.ceil(count / across) };
  const placed: Placement[] = new Array<Placement>(count);
  shuffled(count).forEach((i, slot) => {
    const turn = (noise(i, 3) - 0.5) * 2 * LOOSE_TURN;
    const room = turned(tile, turn);
    const scale = Math.min(0.85 + noise(i, 4) * 0.4, cell.width * 0.96 / room.width, cell.height * 0.94 / room.height);
    // Its centre moves only as far as the cell has room to spare. A tile turns and grows from its centre.
    const drift = (size: number, taken: number, salt: number) => size / 2 + (noise(i, salt) - 0.5) * (size - taken * scale);
    placed[i] = {
      x: area.x + (slot % across) * cell.width + drift(cell.width, room.width, 1) - tile.width / 2,
      y: area.y + Math.floor(slot / across) * cell.height + drift(cell.height, room.height, 2) - tile.height / 2,
      turn, scale, opacity: 1,
    };
  });
  return placed;
}
const LOOSE_TURN = 8;

const PILE = { gap: 6, turn: 1.2 };
const pileRows = (count: number, tile: Stage["tile"], view: Viewport) => {
  const across = Math.floor((view.width + tile.width) / (tile.width + PILE.gap));
  return { across, step: tile.height + PILE.gap, rows: Math.ceil(count / across) };
};
/** Where the pile begins. */
export const pileTop = (count: number, tile: Stage["tile"], view: Viewport) => {
  const { rows, step } = pileRows(count, tile, view);
  // A long copy on a small phone pushes it down: the lowest courses go under the edge.
  return Math.max(view.height - rows * step, view.inkBottom + 28);
};

/** The same sheets, fallen and stacked along the bottom edge, in courses like a wall. */
export function pile(count: number, tile: Stage["tile"], view: Viewport): Placement[] {
  const { across, step, rows } = pileRows(count, tile, view);
  const top = pileTop(count, tile, view);
  const placed: Placement[] = new Array<Placement>(count);
  shuffled(count).forEach((i, slot) => {
    const row = Math.floor(slot / across);
    placed[i] = {
      x: (slot % across) * (tile.width + PILE.gap) - tile.width * (0.15 + 0.7 * noise(row, 6)),
      y: top + step * (rows - 1 - row),
      turn: (noise(i, 8) - 0.5) * 2 * PILE.turn, scale: 1, opacity: 1,
    };
  });
  return placed;
}

/** How far outside its place a sheet starts its flight in: away from the copy, which is on the left on a desktop and above on a phone. */
export function entrance(index: number, view: Pick<Viewport, "width" | "height">): { x: number; y: number } {
  const wide = view.width >= WIDE;
  const angle = (noise(index, 21) - 0.5) * Math.PI * (wide ? 1.1 : 0.9) + (wide ? 0 : Math.PI / 2);
  const reach = 0.45 + noise(index, 22) * 0.4;
  return { x: Math.cos(angle) * view.width * reach, y: Math.sin(angle) * view.height * reach };
}

/** A sheet in the air turns about its own two axes and comes nearer. At both ends of the flight it lies flat. */
export function tumble(index: number, t: number): { x: number; y: number; near: number } {
  const lift = Math.sin(Math.PI * t);
  return { x: lift * (noise(index, 23) - 0.5) * 150, y: lift * (noise(index, 24) - 0.5) * 110, near: 1 + lift * noise(index, 25) * 0.3 };
}

/** A sheet turned over, `t` from 0 to 1: edge on at the half, when it changes its face, so its code never reads backwards. */
export const flipped = (t: number) => (t < 0.5 ? t : t - 1) * 180;

/** A sheet that turns over in the air. The more it turns, the less it tumbles, so together they never show its back. */
export const tipped = (tumbling: number, over: number) => over + tumbling * (1 - Math.abs(over) / 90);

const eased = (t: number) => t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
/** Where a scene stands on the film that runs sideways: 0 in view, 1 a whole screen to the right, -1 to the left. */
export function filmOffset(scene: number, p: number): number {
  const at = Math.floor(p);
  return Math.min(1, Math.max(-1, scene - at - eased(p - at)));
}

/** Eased progress of one tile inside a scene change: the first in reading order leaves first. */
export function staggered(progress: number, index: number, count: number, spread = 0.45): number {
  const t = Math.min(1, Math.max(0, progress * (1 + spread) - (index / Math.max(1, count - 1)) * spread));
  return eased(t);
}

const clamp = (v: number) => Math.min(1, Math.max(0, v));
/** 0 to 1 as `p` goes from `a` to `b`. */
export const ramp = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
export const between = (p: number, a: number, b: number, c: number, d: number) => Math.min(ramp(p, a, b), 1 - ramp(p, c, d));
