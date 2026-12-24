/**
 * Where each of the 73 measures sits in every scene of the landing's story (landing-legal
 * amendment A6). Pure geometry: no DOM, no randomness between two runs, so the server, the tests
 * and every visitor agree. The engine in `story.tsx` interpolates between two of these scenes.
 */
export type Placement = { x: number; y: number; turn: number; scale: number; opacity: number };
export type Tile = { group: "org" | "op" | "mp"; focus: boolean };
export type Viewport = {
  width: number;
  /** The visible height when the browser's bars are shown. */
  height: number;
  /** The bottom of the hero's copy, so that on a narrow screen no tile starts over the text. */
  heroBottom: number;
};
export const SCENES = ["hero", "tender", "order", "category", "measure", "progress", "dossier"] as const;
export type Scene = (typeof SCENES)[number];
export type Stage = {
  wide: boolean;
  tile: { width: number; height: number };
  /** The box the tiles, the measure and the dossier share, beside (or above) the copy. */
  region: { x: number; y: number; width: number; height: number };
  labels: { x: number; y: number }[];
  scenes: Record<Scene, Placement[]>;
};

const GROUPS = ["org", "op", "mp"] as const;
/** The content column of the public pages: 73.5rem, with 1.25rem gutters. */
const COLUMN = 1176;
const GUTTER = 20;
export const WIDE = 1024;

/** A repeatable value in [0, 1) for a tile and a purpose. */
function noise(index: number, salt: number): number {
  const v = Math.sin((index + 1) * 127.1 + salt * 311.7) * 43758.5453;
  return v - Math.floor(v);
}

export function layoutStage(tiles: Tile[], { width, height, heroBottom }: Viewport): Stage {
  const wide = width >= WIDE;
  const column = Math.min(width - GUTTER * 2, COLUMN);
  const left = (width - column) / 2;
  const region = wide
    ? { x: left + column * 0.46, y: 88, width: column * 0.54, height: height - 88 - 48 }
    : { x: GUTTER, y: 12, width: width - GUTTER * 2, height: height * 0.5 - 20 };

  // The official groups, one block per group, each with its label above.
  const gap = wide ? 6 : 4;
  const label = wide ? 30 : 22;
  const columns = wide ? Math.max(5, Math.floor((region.width + gap) / (84 + gap))) : width >= 640 ? 12 : 10;
  const counts = GROUPS.map((g) => tiles.filter((t) => t.group === g).length);
  const rows = counts.reduce((n, c) => n + Math.ceil(c / columns), 0);
  const between = wide ? 14 : 4;
  const free = region.height - GROUPS.length * label - (GROUPS.length - 1) * between;
  const tile = { width: (region.width - (columns - 1) * gap) / columns, height: Math.min(wide ? 40 : 34, Math.max(12, free / rows - gap)) };
  const used = rows * (tile.height + gap) + GROUPS.length * label + (GROUPS.length - 1) * between;
  const top = region.y + Math.max(0, (region.height - used) / 2);
  const labels: Stage["labels"] = [];
  const grid: Placement[] = new Array<Placement>(tiles.length);
  let y = top;
  GROUPS.forEach((group) => {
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

  // The hero: loose sheets, spread evenly by a jittered lattice beside or below the copy.
  const loose = wide
    ? { x: left + column * 0.53, y: 84, width: width - (left + column * 0.53) + 24, height: height - 100 }
    : { x: -12, y: heroBottom + 20, width: width + 24, height: Math.max(120, height - heroBottom - 8) };
  const across = Math.max(4, Math.round(Math.sqrt(tiles.length * (loose.width / tile.width) / (loose.height / tile.height))));
  const down = Math.ceil(tiles.length / across);
  const order = tiles.map((_, i) => i).sort((a, b) => noise(a, 5) - noise(b, 5));
  const hero: Placement[] = new Array<Placement>(tiles.length);
  order.forEach((i, slot) => {
    const cell = { width: loose.width / across, height: loose.height / down };
    hero[i] = {
      x: loose.x + (slot % across) * cell.width + (noise(i, 1) - 0.3) * cell.width * 0.7,
      y: loose.y + Math.floor(slot / across) * cell.height + (noise(i, 2) - 0.5) * cell.height * 0.9,
      turn: (noise(i, 3) - 0.5) * 48, scale: 0.8 + noise(i, 4) * 0.55, opacity: 1,
    };
  });

  // The tender: the same sheets fall and pile up along the bottom edge.
  const heavy = wide ? 1.4 : 1.15;
  const step = tile.width * heavy * 0.9;
  const perRow = Math.ceil(width / step) + 1;
  const pile: Placement[] = new Array<Placement>(tiles.length);
  order.forEach((i, slot) => {
    pile[i] = {
      x: (slot % perRow) * step + (noise(i, 6) - 0.75) * tile.width * 0.6,
      y: height - tile.height * heavy * (0.95 + Math.floor(slot / perRow) * 0.74) + noise(i, 7) * tile.height * 0.3,
      turn: (noise(i, 8) - 0.5) * 26, scale: heavy, opacity: 1,
    };
  });

  const middle = { x: region.x + (region.width - tile.width) / 2, y: region.y + (region.height - tile.height) / 2 };
  return {
    wide, tile, region, labels,
    scenes: {
      hero, tender: pile, order: grid, category: grid, progress: grid,
      // One measure comes forward; the others step back towards it and make room.
      measure: grid.map((p, i) => tiles[i]!.focus
        ? { ...middle, turn: 0, scale: 2.4, opacity: 0 }
        : { ...p, x: p.x + (middle.x - p.x) * 0.06, y: p.y + (middle.y - p.y) * 0.06, scale: 0.94, opacity: 0 }),
      // Every measure lands on the same document.
      dossier: grid.map((_, i) => ({ ...middle, y: middle.y + (noise(i, 9) - 0.5) * region.height * 0.5, turn: (noise(i, 10) - 0.5) * 6, scale: 1.1, opacity: 0 })),
    },
  };
}

/** Eased progress of one tile inside a scene change: the first in reading order leaves first. */
export function staggered(progress: number, index: number, count: number, spread = 0.45): number {
  const t = Math.min(1, Math.max(0, progress * (1 + spread) - (index / Math.max(1, count - 1)) * spread));
  return t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
}
