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

/** The hero: loose sheets, spread evenly by a jittered lattice beside or below the copy. */
export function loose(count: number, tile: Stage["tile"], view: Viewport): Placement[] {
  const { wide, column, left } = frame(view);
  const { width, height, heroBottom } = view;
  const area = wide
    ? { x: left + column * 0.53, y: 84, width: width - (left + column * 0.53) + 24, height: height - 100 }
    : { x: -12, y: heroBottom + 20, width: width + 24, height: Math.max(120, height - heroBottom - 8) };
  const across = Math.max(4, Math.round(Math.sqrt(count * (area.width / tile.width) / (area.height / tile.height))));
  const cell = { width: area.width / across, height: area.height / Math.ceil(count / across) };
  const placed: Placement[] = new Array<Placement>(count);
  shuffled(count).forEach((i, slot) => {
    placed[i] = {
      x: area.x + (slot % across) * cell.width + (noise(i, 1) - 0.3) * cell.width * 0.7,
      y: Math.max(wide ? 0 : heroBottom + 4, area.y + Math.floor(slot / across) * cell.height + (noise(i, 2) - 0.5) * cell.height * 0.9),
      turn: (noise(i, 3) - 0.5) * 48, scale: 0.8 + noise(i, 4) * 0.55, opacity: 1,
    };
  });
  return placed;
}

/** The same sheets, fallen and piled up along the bottom edge. */
export function pile(count: number, tile: Stage["tile"], view: Viewport): Placement[] {
  const heavy = frame(view).wide ? 1.4 : 1.15;
  const step = tile.width * heavy * 0.9;
  const perRow = Math.ceil(view.width / step) + 1;
  const placed: Placement[] = new Array<Placement>(count);
  shuffled(count).forEach((i, slot) => {
    placed[i] = {
      x: (slot % perRow) * step + (noise(i, 6) - 0.75) * tile.width * 0.6,
      y: view.height - tile.height * heavy * (0.95 + Math.floor(slot / perRow) * 0.74) + noise(i, 7) * tile.height * 0.3,
      turn: (noise(i, 8) - 0.5) * 26, scale: heavy, opacity: 1,
    };
  });
  return placed;
}

/** Eased progress of one tile inside a scene change: the first in reading order leaves first. */
export function staggered(progress: number, index: number, count: number, spread = 0.45): number {
  const t = Math.min(1, Math.max(0, progress * (1 + spread) - (index / Math.max(1, count - 1)) * spread));
  return t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
}

const clamp = (v: number) => Math.min(1, Math.max(0, v));
/** 0 to 1 as `p` goes from `a` to `b`. */
export const ramp = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
export const between = (p: number, a: number, b: number, c: number, d: number) => Math.min(ramp(p, a, b), 1 - ramp(p, c, d));
