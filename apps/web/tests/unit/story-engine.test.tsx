// @vitest-environment jsdom
import { join } from "node:path";
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { EnsPage } from "@/components/public/ens-page";
import { LandingPage } from "@/components/landing/landing-page";
import { REHEARSAL_SCENES } from "@/components/landing/rehearsal-layout";
import { SCENES } from "@/components/landing/story-layout";
import fixture from "@/content/landing-fixture.json";
import { sampleStatus } from "@/components/landing/story-parts";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { loadHome } from "@/lib/catalog/frameworks";
import { loadEnsStory } from "@/lib/catalog/ens-story";
import { renderWithProviders } from "./render";

// The story's engine (landing-legal A6, issue 588) on a page of known geometry: every scene is
// 2,000 px tall in a 1280 by 800 window, and the test steps the frames.
const CATALOG = join(import.meta.dirname, "../../../../catalog");
const catalog = loadEnsStory(CATALOG);
const list = loadEnsCatalog(CATALOG);
const home = loadHome(CATALOG);
const Page = () => <EnsPage catalog={list} story={catalog} />;
const { measures } = catalog.story;
const SCENE = 2000;
let ORDER: readonly string[] = SCENES;
let frames: Map<number, FrameRequestCallback>;
let clock: number;
let live: boolean;
let changed: () => void;

beforeEach(() => {
  frames = new Map();
  ORDER = SCENES;
  clock = 1000;
  live = true;
  let id = 0;
  vi.stubGlobal("requestAnimationFrame", (run: FrameRequestCallback) => { id += 1; frames.set(id, run); return id; });
  vi.stubGlobal("cancelAnimationFrame", (key: number) => frames.delete(key));
  vi.stubGlobal("matchMedia", () => ({ get matches() { return live; }, addEventListener: (_: string, run: () => void) => { changed = run; }, removeEventListener: vi.fn() }));
  vi.spyOn(performance, "now").mockImplementation(() => clock);
  vi.stubGlobal("innerWidth", 1280);
  vi.stubGlobal("innerHeight", 800);
  vi.stubGlobal("scrollY", 0);
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(SCENE);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const at = ORDER.indexOf(this.closest<HTMLElement>("[data-scene]")?.dataset.scene ?? "hero");
    return new DOMRect(0, at * SCENE - window.scrollY, 1280, 500);
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

/** Runs frames, 16 ms apart, until the story has settled. */
function settle() {
  let steps = 0;
  while (frames.size > 0 && steps < 1000) {
    const [[key, run]] = [...frames] as [[number, FrameRequestCallback]];
    frames.delete(key);
    clock += 16;
    act(() => run(clock));
    steps += 1;
  }
  expect(frames.size, "the frame loop stops once the tiles have arrived").toBe(0);
}
function readAt(scene: string, into = 0) {
  vi.stubGlobal("scrollY", ORDER.indexOf(scene) * SCENE + into);
  fireEvent.scroll(window);
  settle();
}
const stage = () => document.querySelector<HTMLElement>(".story-stage")!;
const tiles = () => [...stage().querySelectorAll<HTMLElement>(".story-tile")];
const figure = () => document.querySelector("[data-count]")!.textContent;
const assessed = measures.map(sampleStatus).filter((s) => s !== "pending").length;

it("drops the sheets in, then rests with every tile in view and nothing assessed", () => {
  renderWithProviders(<Page />);
  expect(stage().dataset.moving).toBe("true");
  settle();
  expect(stage().dataset.moving, "the stage says it rests").toBe("false");
  expect(tiles()).toHaveLength(73);
  expect(tiles().every((t) => Number(t.style.opacity) > 0 && t.style.transform.includes("translate3d"))).toBe(true);
  expect(figure()).toBe("0");
});

it("marks the measures of the chosen category, and repaints when the choice changes", () => {
  renderWithProviders(<Page />);
  readAt("category");
  const yours = () => tiles().map((t) => t.dataset.tone === "yours");
  for (const [index, name] of ["BÁSICA", "MEDIA", "ALTA"].entries()) {
    fireEvent.click(screen.getByRole("radio", { name }));
    expect(yours()).toEqual(measures.map((m) => m.applies[index]));
    expect(tiles().map((t) => t.dataset.off === "true")).toEqual(measures.map((m) => !m.applies[index]));
  }
});

it("opens the measure's sheet in its scene and closes it before the next", () => {
  renderWithProviders(<Page />);
  const card = stage().querySelector<HTMLElement>(".story-card")!;
  readAt("order");
  expect(card.style.visibility).toBe("hidden");
  readAt("measure");
  expect([card.style.visibility, card.style.opacity]).toEqual(["visible", "1"]);
  readAt("progress");
  expect(card.style.visibility).toBe("hidden");
});

it("fills the sample record to its real count, takes it back on the way up, and ends in the dossier", () => {
  renderWithProviders(<Page />);
  readAt("progress", 1100);
  expect(figure()).toBe(String(assessed));
  expect(tiles().map((t) => t.dataset.status)).toEqual(measures.map(sampleStatus));
  readAt("category");
  expect(figure()).toBe("0");
  readAt("dossier");
  expect(stage().querySelector<HTMLElement>(".story-dossier")!.style.opacity).toBe("1");
});

it("lays the stage out again for a new width, and ignores a phone's browser bars", () => {
  renderWithProviders(<Page />);
  settle();
  const width = () => tiles()[0]!.style.width;
  const wide = width();
  vi.stubGlobal("innerHeight", 740);
  fireEvent(window, new Event("resize"));
  settle();
  expect(width()).toBe(wide);
  vi.stubGlobal("innerWidth", 375);
  fireEvent(window, new Event("resize"));
  settle();
  expect(width()).not.toBe(wide);
});

it("moves nothing under reduced motion, shows the final count, and starts if the setting changes", () => {
  live = false;
  renderWithProviders(<Page />);
  fireEvent.scroll(window);
  fireEvent(window, new Event("resize"));
  expect(frames.size).toBe(0);
  expect(tiles().every((t) => t.style.transform === "")).toBe(true);
  expect(figure()).toBe(String(assessed));
  live = true;
  act(() => changed());
  settle();
  expect(tiles()[0]!.style.transform).toContain("translate3d");
});

it("stops listening and cancels its frame when the page goes away", () => {
  const { unmount } = renderWithProviders(<Page />);
  expect(frames.size).toBe(1);
  unmount();
  fireEvent.scroll(window);
  expect(frames.size).toBe(0);
});

it("draws the home's sample, asks, answers, asks again, and lights up what one control shares (A8)", () => {
  ORDER = REHEARSAL_SCENES;
  renderWithProviders(<LandingPage catalog={home} />);
  settle();
  expect(tiles()).toHaveLength(80);
  const being = (key: "tone" | "status", value: string) => home.sheets.filter((_, i) => tiles()[i]!.dataset[key] === value).map((s) => s.code).sort();
  const { sample, focus, solved } = fixture.rehearsal;
  const open = (...cards: string[]) => expect([...stage().querySelectorAll<HTMLElement>(".story-card")].filter((c) => c.style.visibility === "visible").map((c) => c.classList[1])).toEqual(cards);
  readAt("sample");
  expect(being("tone", "focus")).toEqual([...sample].sort());
  open();
  readAt("question");
  expect(being("tone", "focus")).toEqual([focus]);
  expect(tiles().filter((x) => Number(x.style.opacity) > 0)).toHaveLength(sample.length);
  open("rehearsal-asks");
  readAt("answer");
  expect(being("status", "missing")).toEqual([focus, ...solved].sort());
  open("rehearsal-answers");
  readAt("repeat");
  expect(being("status", "missing")).toEqual([]);
  expect(being("status", "partial")).toEqual([focus]);
  open("rehearsal-again");
  readAt("frameworks");
  expect(being("tone", "yours")).toEqual(home.sheets.filter((s) => s.shared).map((s) => s.code).sort());
  expect(being("status", "pending")).toHaveLength(80);
  open();
});

it("passes the question, the answer and the repeat sideways, each with its copy, and takes them back (A12)", () => {
  ORDER = REHEARSAL_SCENES;
  renderWithProviders(<LandingPage catalog={home} />);
  const card = (name: string) => stage().querySelector<HTMLElement>(`.rehearsal-${name}`)!;
  const left = (el: HTMLElement) => Number(/translate3d\((-?[\d.]+)px/.exec(el.style.transform)?.[1]);
  const copy = (scene: string) => document.querySelector<HTMLElement>(`[data-scene="${scene}"] .story-copy-inner`)!;
  const film = [["question", "asks"], ["answer", "answers"], ["repeat", "again"]] as const;
  const check = (shown: number) => film.forEach(([scene, name], i) => {
    const at = Math.sign(i - shown) * 1280;
    expect(left(copy(scene)), `${scene} copy`).toBeCloseTo(at);
    expect(card(name).style.visibility, name).toBe(i === shown ? "visible" : "hidden");
    if (i === shown) expect(left(card(name)), name).toBeCloseTo(0);
  });
  for (const shown of [0, 1, 2, 1, 0]) { readAt(film[shown]![0]); check(shown); }
});

it("never shows the back of a sheet, while it is drawn (A12)", () => {
  ORDER = REHEARSAL_SCENES;
  renderWithProviders(<LandingPage catalog={home} />);
  settle();
  // Drawn sheets turn over while they fly: one frame for each short step of the scroll.
  for (let y = 1200; y <= SCENE + 200; y += 6) {
    vi.stubGlobal("scrollY", y);
    fireEvent.scroll(window);
    const [[key, run]] = [...frames] as [[number, FrameRequestCallback]];
    frames.delete(key);
    clock += 16;
    run(clock);
    const over = tiles().map((t) => Math.abs(Number(/rotateX\((-?[\d.]+)deg/.exec(t.style.transform)?.[1] ?? 0)));
    expect(Math.max(...over), `at ${y}`).toBeLessThanOrEqual(90);
  }
});

it("lays the film's scenes over one another only while it runs (A12)", () => {
  live = false;
  ORDER = REHEARSAL_SCENES;
  renderWithProviders(<LandingPage catalog={home} />);
  const story = document.querySelector<HTMLElement>(".story-film")!.closest<HTMLElement>(".story")!;
  expect(story.hasAttribute("data-live")).toBe(false);
  live = true;
  act(() => changed());
  expect(story.hasAttribute("data-live")).toBe(true);
  live = false;
  act(() => changed());
  expect(story.hasAttribute("data-live")).toBe(false);
});

it("leaves every sheet flat once it rests (A12)", () => {
  ORDER = REHEARSAL_SCENES;
  renderWithProviders(<LandingPage catalog={home} />);
  settle();
  for (const scene of REHEARSAL_SCENES) {
    readAt(scene);
    expect(tiles().filter((t) => t.style.transform.includes("rotateX")).map((t) => t.textContent), scene).toEqual([]);
  }
});
