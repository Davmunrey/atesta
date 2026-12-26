"use client";

import { type RefObject, useEffect, useRef } from "react";
import { between, type Box, entrance, filmOffset, flipped, ramp, type Stage, staggered, tumble, type Viewport, WIDE } from "./stage-layout";

/** The same condition as the live layout in landing.css: motion allowed and a screen tall enough. */
export const LIVE = "(prefers-reduced-motion: no-preference) and (min-height: 30rem)";
const FOLLOW_MS = 90;
const INTRO_MS = 1100;
/** The last `data-tight` step landing.css knows. */
const TIGHTEST = 3;

const clamp = (v: number) => Math.min(1, Math.max(0, v));

/** How a card stands at a point of the story: `x` and `y` in pixels from its place, `lean` in degrees about its upright axis. */
export type Pose = { opacity: number; x?: number; y?: number; scale?: number; lean?: number };

/** What a tile shows at a point of the story, written to its `data-*` attributes. */
export type Dress = { tone: string; off: string; status: string };
export type StageScript<Scene extends string = string> = {
  scenes: readonly Scene[];
  count: number;
  layout: (view: Viewport) => Stage<Scene>;
  /** Tile `i` at position `p`; `filled` goes from 0 to 1 while the reader stays in the `fills` scene. */
  dress: (i: number, p: number, filled: number) => Dress;
  fills?: Scene;
  /** The figure in `[data-count]`: while it fills, and at rest without motion. */
  figure?: { at: (p: number, filled: number) => number; rest: number };
  /** How visible the groups' labels are. */
  labels: (p: number) => number;
  /** How far tile `i` has turned over, from 0 to 1. Its new face shows from the half on. */
  flip?: (i: number, p: number) => number;
  /** The scenes, first and last, that pass sideways like a film: their copy and their card share one offset, so they never cross. */
  film?: readonly [Scene, Scene];
  /** The cards over the tiles: where they sit and how they stand. */
  cards: { selector: string; box: (stage: Stage<Scene>) => Partial<Box>; /** Its own height, up to the box's: from the top, or centred. */ fit?: "top" | "centre"; pose: (p: number, view: { width: number; height: number }) => Pose }[];
};

/**
 * The stories' engine (landing-legal amendments A6 and A8). The page scrolls natively; this only reads
 * the scroll position and places the tiles for it, with a short follow so that a wheel's steps do not
 * show. One frame loop, which stops when the tiles arrive. It writes `transform` and `opacity`
 * through the CSSOM, so the strict CSP holds and nothing lays out while scrolling. The stage says
 * whether it moves in `data-moving`, because no browser API lists motion that a script drives.
 * A new script repaints what is on screen; its scenes and tiles never change while mounted.
 */
export function useStage<Scene extends string>(root: RefObject<HTMLElement | null>, given: StageScript<Scene>) {
  const script = useRef(given);
  const repaint = useRef<() => void>(() => undefined);
  useEffect(() => { script.current = given; repaint.current(); }, [given]);

  useEffect(() => {
    const el = root.current;
    if (!el || typeof window.matchMedia !== "function") return;
    const { scenes, count, layout, fills, figure: total } = script.current;
    const query = window.matchMedia(LIVE);
    const find = <T extends HTMLElement>(selector: string) => [...el.querySelectorAll<T>(selector)];
    const [stageEl] = find(".story-stage");
    const tiles = find(".story-stage .story-tile");
    const labels = find(".story-stage .story-group");
    const sections = scenes.map((scene) => el.querySelector<HTMLElement>(`[data-scene="${scene}"]`)!);
    const cards = script.current.cards.map((card) => ({ ...card, el: find(`.story-stage ${card.selector}`)[0]! }));
    const [figure] = find("[data-count]");
    const heroCopy = el.querySelector<HTMLElement>(".story-hero-copy");
    // The hero's copy is there from the start and simply scrolls away.
    const copies = sections.map((section, i) => i === 0 ? null : section.querySelector<HTMLElement>(".story-tender-copy, .story-copy-inner"));
    if (!stageEl || !heroCopy) return;
    const filling = fills ? scenes.indexOf(fills) : -1;
    const film = script.current.film?.map((scene) => scenes.indexOf(scene)) as [number, number] | undefined;
    const onFilm = (i: number) => film !== undefined && i >= film[0] && i <= film[1];

    /** What each tile already shows, so that a still tile costs nothing. */
    const written: string[] = [];
    let stage: Stage<Scene> | null = null;
    let tops: number[] = [];
    let holds: number[] = [];
    /** How much of a scene's copy does not fit its room. */
    let hidden: number[] = [];
    let view = { width: 0, height: 0 };
    let shown = 0;
    let frame = 0;
    let last = 0;
    let introStart = 0;

    const measure = () => {
      // The browser's bars change the height while scrolling on a phone; that alone moves nothing.
      if (stage && view.width === window.innerWidth && Math.abs(view.height - window.innerHeight) < 140) return;
      view = { width: window.innerWidth, height: window.innerHeight };
      const scroll = window.scrollY;
      const heroBottom = heroCopy.getBoundingClientRect().bottom + scroll;
      tops = sections.map((s) => s.getBoundingClientRect().top + scroll);
      holds = sections.map((s) => s.offsetHeight);
      hidden = sections.map((s, i) => {
        const over = onFilm(i) ? (copies[i]!.parentElement!.offsetHeight + 16) - view.height * (view.width >= WIDE ? 1 : 0.5) : 0;
        return over > 16 ? over : 0;
      });
      const ink = copies[1];
      const inkBottom = ink ? parseFloat(getComputedStyle(sections[1]!).paddingTop) + ink.offsetHeight : 0;
      stage = layout({ ...view, heroBottom, inkBottom });
      stageEl.dataset.codes = String(stage.tile.width >= 78);
      for (const tile of tiles) { tile.style.width = `${stage.tile.width}px`; tile.style.height = `${stage.tile.height}px`; }
      for (const { el: card, box, fit } of cards) {
        const { x, y, width, height } = { ...stage.region, ...box(stage) };
        Object.assign(card.style, { left: `${x}px`, top: `${fit === "centre" ? y + height / 2 : y}px`, width: `${width}px`, [fit ? "maxHeight" : "height"]: `${height}px` });
        // A card that does not fit its room drops its details, one step at a time (landing.css); it is never cut.
        for (let step = 0; step <= TIGHTEST; step += 1) {
          card.dataset.tight = String(step);
          if (card.scrollHeight <= card.clientHeight + 1) break;
        }
      }
    };

    /** Where a scene starts to arrive and where it rests, as the distance from the top of the window to its own. */
    const arrives = () => view.height * (stage!.wide ? 0.92 : 1);
    // The first scene, on ink, rests at the top, and on a desktop so does what arrives sideways. On a phone
    // the copy of the others holds in the bottom half.
    const rests = (i: number) => view.height * (i === 0 ? 0 : !stage!.wide ? 0.5 : onFilm(i) && onFilm(i + 1) ? 0 : 0.12);

    /** Copy taller than its room goes up with the scroll before the film takes it away, so that its end is read. */
    const lift = (i: number) => {
      const over = hidden[i]!;
      if (over === 0 || i === film![1]) return 0;
      const leaves = tops[i + 1]! - arrives() - view.height * 0.15;
      return Math.min(over, Math.max(0, window.scrollY - (leaves - over)));
    };

    /** The story's position: 0 in the hero, n once scene n has arrived. */
    const target = () => {
      return tops.slice(1).reduce((p, top, i) => p + clamp((arrives() - (top - window.scrollY)) / (arrives() - rests(i))), 0);
    };

    const place = (box: HTMLElement, { opacity, x = 0, y = 0, scale = 1, lean = 0 }: Pose, centred: boolean) => {
      box.style.opacity = opacity.toFixed(3);
      box.style.visibility = opacity === 0 ? "hidden" : "visible";
      box.style.transform = `translate3d(${x.toFixed(1)}px, ${centred ? `calc(-50% + ${y.toFixed(1)}px)` : `${y.toFixed(1)}px`}, 0) perspective(1200px) rotateY(${lean.toFixed(2)}deg) scale(${scale.toFixed(4)})`;
    };

    const paint = (p: number, intro: number) => {
      if (!stage) return;
      const { dress, flip, labels: named, figure: counted } = script.current;
      const at = Math.min(scenes.length - 2, Math.floor(p));
      const from = stage.scenes[scenes[at]!];
      const to = stage.scenes[scenes[at + 1]!];
      const filled = filling < 0 || p < filling - 0.35 ? 0 : clamp((window.scrollY - tops[filling]! + view.height * 0.55) / (holds[filling]! - view.height * 0.7));
      for (let i = 0; i < count; i += 1) {
        const tile = tiles[i]!;
        const a = from[i]!;
        const b = to[i]!;
        const t = staggered(p - at, i, count);
        const arrive = staggered(intro, i, count, 0.8);
        const away = arrive < 1 ? entrance(i, view) : null;
        const y = a.y + (b.y - a.y) * t + (away ? away.y * (1 - arrive) : 0);
        // Out of the hero a sheet falls first and then spreads, so that it does not cross the hero's copy.
        const along = at === 0 ? ramp(t, 0.45, 1) : t;
        const x = a.x + (b.x - a.x) * along + (away ? away.x * (1 - arrive) : 0);
        const air = away ? tumble(i, arrive) : t > 0 && t < 1 && (a.x !== b.x || a.y !== b.y) ? tumble(i, t) : null;
        const over = flip ? flipped(flip(i, p)) : 0;
        // The more a sheet turns over, the less it tumbles: together they never show its back.
        const tilt = air || over ? ` perspective(800px) rotateX(${(over + (air?.x ?? 0) * (1 - Math.abs(over) / 90)).toFixed(1)}deg) rotateY(${(air?.y ?? 0).toFixed(1)}deg)` : "";
        const transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)${tilt} rotate(${((a.turn + (b.turn - a.turn) * t) * (2 - arrive)).toFixed(2)}deg) scale(${((a.scale + (b.scale - a.scale) * t) * (air?.near ?? 1)).toFixed(3)})`;
        const opacity = Math.min(arrive, a.opacity + (b.opacity - a.opacity) * t).toFixed(3);
        if (written[i] !== transform + opacity) {
          written[i] = transform + opacity;
          tile.style.transform = transform;
          tile.style.opacity = opacity;
        }
        const shows = dress(i, p, filled);
        for (const key of ["tone", "off", "status"] as const) if (tile.dataset[key] !== shows[key]) tile.dataset[key] = shows[key];
      }
      if (figure && counted) {
        const value = String(counted.at(p, filled));
        if (figure.textContent !== value) figure.textContent = value;
      }
      const naming = String(named(p));
      labels.forEach((labelEl, i) => {
        const { x, y } = stage!.labels[i]!;
        labelEl.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        labelEl.style.opacity = naming;
      });
      // The first two copies come in from the bottom, where the sheets still are: each shows once they have
      // made room, and the first is gone before they rise across it. From there on the sheets keep to
      // their own side, and the copy only scrolls.
      const [, first, second] = copies;
      if (first) first.style.opacity = between(p, 0.96, 1, 1.05, 1.3).toFixed(3);
      if (second) second.style.opacity = ramp(p, 1.88, 2).toFixed(3);
      copies.forEach((copy, i) => {
        if (!copy || !onFilm(i)) return;
        const offset = filmOffset(i, Math.min(film![1], Math.max(film![0], p)));
        copy.style.transform = `translate3d(${(offset * view.width).toFixed(1)}px, ${(-lift(i)).toFixed(1)}px, 0)`;
        // Out of the window it is not drawn, and it stays there for whoever listens to the page.
        if (copy !== second || p > 2) copy.style.opacity = Math.abs(offset) < 1 ? "1" : "0";
      });
      for (const { el: card, pose, fit } of cards) place(card, pose(p, view), fit === "centre");
    };

    const tick = (now: number) => {
      const goal = target();
      const step = last ? now - last : 16;
      last = now;
      shown += (goal - shown) * (1 - Math.exp(-step / FOLLOW_MS));
      if (Math.abs(goal - shown) < 0.0015) shown = goal;
      const intro = clamp((now - introStart) / INTRO_MS);
      paint(shown, intro);
      if (shown !== goal || intro < 1) frame = requestAnimationFrame(tick);
      else { frame = 0; last = 0; stageEl.dataset.moving = "false"; }
    };
    // Every wake asks for its own frame. A browser that drops one would otherwise leave the stage still
    // for good, waiting for it (issue 800); a frame asked for while scrolling still runs in the same update.
    const wake = () => {
      if (!stage) return;
      stageEl.dataset.moving = "true";
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(tick);
    };
    const resize = () => { if (query.matches) { measure(); wake(); } };
    const start = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      stage = null;
      if (!query.matches) {
        if (figure && total) figure.textContent = String(total.rest);
        el.toggleAttribute("data-live", false);
        for (const copy of copies) for (const property of ["opacity", "transform"]) copy?.style.removeProperty(property);
        return;
      }
      // The scenes of the film lie over one another only from here on, when this script keeps them apart.
      el.toggleAttribute("data-live", true);
      measure();
      shown = target();
      // The sheets drop in once, and only for a reader who starts at the top.
      introStart = window.scrollY < 40 ? performance.now() : performance.now() - INTRO_MS;
      wake();
    };
    repaint.current = () => { if (stage) paint(shown, 1); };
    const settle = () => { if (query.matches) { view = { width: 0, height: 0 }; measure(); wake(); } };

    start();
    query.addEventListener("change", start);
    window.addEventListener("scroll", wake, { passive: true });
    window.addEventListener("resize", resize);
    // The fonts and the language change the height of the copy, and so where each scene begins.
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(settle);
    observer?.observe(heroCopy);
    observer?.observe(el);
    // A font that arrives late can also rewrap a card, which neither of the two shows.
    document.fonts?.addEventListener("loadingdone", settle);
    return () => {
      cancelAnimationFrame(frame);
      el.toggleAttribute("data-live", false);
      observer?.disconnect();
      document.fonts?.removeEventListener("loadingdone", settle);
      query.removeEventListener("change", start);
      window.removeEventListener("scroll", wake);
      window.removeEventListener("resize", resize);
      repaint.current = () => undefined;
    };
  }, [root]);
}
