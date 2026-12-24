"use client";

import { type RefObject, useEffect, useRef } from "react";
import type { StoryCatalog } from "@/lib/catalog/landing";
import { layoutStage, SCENES, type Stage, staggered } from "./story-layout";
import { type CategoryIndex, sampleStatus } from "./story-parts";

/** The same condition as the live layout in landing.css: motion allowed and a screen tall enough. */
export const LIVE = "(prefers-reduced-motion: no-preference) and (min-height: 30rem)";
const FOLLOW_MS = 90;
const INTRO_MS = 1100;

const clamp = (v: number) => Math.min(1, Math.max(0, v));
/** 0 to 1 as `p` goes from `a` to `b`. */
const ramp = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
const between = (p: number, a: number, b: number, c: number, d: number) => Math.min(ramp(p, a, b), 1 - ramp(p, c, d));

/**
 * The story's engine (landing-legal amendment A6). The page scrolls natively; this only reads the
 * scroll position and places the tiles for it, with a short follow so that a wheel's steps do not
 * show. One frame loop, which stops when the tiles arrive. It writes `transform` and `opacity`
 * through the CSSOM, so the strict CSP holds and nothing lays out while scrolling. The stage says
 * whether it moves in `data-moving`, because no browser API lists motion that a script drives.
 */
export function useStory(root: RefObject<HTMLElement | null>, story: StoryCatalog, focus: string, category: CategoryIndex) {
  const chosen = useRef(category);
  const repaint = useRef<() => void>(() => undefined);
  useEffect(() => { chosen.current = category; repaint.current(); }, [category]);

  useEffect(() => {
    const el = root.current;
    if (!el || typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(LIVE);
    const find = <T extends HTMLElement>(selector: string) => [...el.querySelectorAll<T>(selector)];
    const [stageEl] = find(".story-stage");
    const tiles = find(".story-stage .story-tile");
    const labels = find(".story-stage .story-group");
    const sections = SCENES.map((scene) => el.querySelector<HTMLElement>(`[data-scene="${scene}"]`)!);
    const [card] = find(".story-stage .story-card");
    const [dossier] = find(".story-stage .story-dossier");
    const [figure] = find("[data-count]");
    const heroCopy = el.querySelector<HTMLElement>(".story-hero-copy");
    if (!stageEl || !card || !dossier || !heroCopy) return;
    const kinds = story.measures.map((m) => ({ group: m.group, focus: m.code === focus }));
    const status = story.measures.map(sampleStatus);
    const count = tiles.length;

    /** What each tile already shows, so that a still tile costs nothing. */
    const written: string[] = [];
    let stage: Stage | null = null;
    let tops: number[] = [];
    let holds: number[] = [];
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
      stage = layoutStage(kinds, { ...view, heroBottom });
      stageEl.dataset.codes = String(stage.tile.width >= 78);
      for (const tile of tiles) { tile.style.width = `${stage.tile.width}px`; tile.style.height = `${stage.tile.height}px`; }
      const { x, y, width, height } = stage.region;
      Object.assign(card.style, { left: `${x}px`, top: `${y + height / 2}px`, width: `${width}px`, maxHeight: `${height}px` });
      Object.assign(dossier.style, { left: `${x}px`, top: `${y}px`, width: `${width}px`, height: `${height}px` });
    };

    /** The story's position: 0 in the hero, n once scene n has arrived. */
    const target = () => {
      const from = view.height * (stage!.wide ? 0.92 : 1);
      const to = view.height * (stage!.wide ? 0.12 : 0.5);
      return tops.slice(1).reduce((p, top) => p + clamp((from - (top - window.scrollY)) / (from - to)), 0);
    };

    const place = (box: HTMLElement, opacity: number, y: string) => {
      box.style.opacity = String(opacity);
      box.style.visibility = opacity === 0 ? "hidden" : "visible";
      box.style.transform = `translate3d(0, ${y}, 0)`;
    };

    const paint = (p: number, intro: number) => {
      if (!stage) return;
      const at = Math.min(SCENES.length - 2, Math.floor(p));
      const from = stage.scenes[SCENES[at]!];
      const to = stage.scenes[SCENES[at + 1]!];
      const recorded = SCENES.indexOf("progress");
      // The sample record fills in while the reader stays in its scene.
      const filled = p < recorded - 0.35 ? 0 : clamp((window.scrollY - tops[recorded]! + view.height * 0.55) / (holds[recorded]! - view.height * 0.7));
      let assessed = 0;
      for (let i = 0; i < count; i += 1) {
        const tile = tiles[i]!;
        const a = from[i]!;
        const b = to[i]!;
        const t = staggered(p - at, i, count);
        const arrive = staggered(intro, i, count, 0.8);
        const y = a.y + (b.y - a.y) * t - (1 - arrive) * 90;
        const transform = `translate3d(${(a.x + (b.x - a.x) * t).toFixed(1)}px, ${y.toFixed(1)}px, 0) rotate(${((a.turn + (b.turn - a.turn) * t) * (2 - arrive)).toFixed(2)}deg) scale(${(a.scale + (b.scale - a.scale) * t).toFixed(3)})`;
        const opacity = Math.min(arrive, a.opacity + (b.opacity - a.opacity) * t).toFixed(3);
        if (written[i] !== transform + opacity) {
          written[i] = transform + opacity;
          tile.style.transform = transform;
          tile.style.opacity = opacity;
        }
        const picking = p > 2.45 && p < recorded - 0.6;
        const applies = story.measures[i]!.applies[chosen.current];
        const tone = p > 0.2 && p < 1.35 ? "ink" : p > 3.04 && p < 4.4 && kinds[i]!.focus ? "focus" : picking && applies ? "yours" : "paper";
        if (tile.dataset.tone !== tone) tile.dataset.tone = tone;
        const off = String(picking && !applies);
        if (tile.dataset.off !== off) tile.dataset.off = off;
        const done = p > recorded - 0.35 && filled >= (i + 1) / count;
        if (done && status[i] !== "pending") assessed += 1;
        const state = done ? status[i]! : "pending";
        if (tile.dataset.status !== state) tile.dataset.status = state;
      }
      if (figure && figure.textContent !== String(assessed)) figure.textContent = String(assessed);
      const named = Math.max(between(p, 1.6, 2, 3, 3.3), between(p, 4.6, 5, 5.05, 5.35));
      labels.forEach((labelEl, i) => {
        const { x, y } = stage!.labels[i]!;
        labelEl.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        labelEl.style.opacity = String(named);
      });
      const cardIn = between(p, 3.55, 3.97, 4.05, 4.4);
      place(card, cardIn, `calc(-50% + ${(1 - cardIn) * 28}px)`);
      const dossierIn = ramp(p, 5.45, 6);
      place(dossier, dossierIn, `${(1 - dossierIn) * 40}px`);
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
    const wake = () => {
      if (!stage || frame) return;
      stageEl.dataset.moving = "true";
      frame = requestAnimationFrame(tick);
    };
    const resize = () => { if (query.matches) { measure(); wake(); } };
    const start = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      stage = null;
      if (!query.matches) {
        if (figure) figure.textContent = String(status.filter((s) => s !== "pending").length);
        return;
      }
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
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      query.removeEventListener("change", start);
      window.removeEventListener("scroll", wake);
      window.removeEventListener("resize", resize);
      repaint.current = () => undefined;
    };
  }, [root, story, focus]);
}
