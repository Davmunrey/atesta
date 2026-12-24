// @vitest-environment jsdom
import { join } from "node:path";
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LandingPage } from "@/components/landing/landing-page";
import { sampleStatus } from "@/components/landing/story-parts";
import { loadLandingCatalog } from "@/lib/catalog/landing";
import { renderWithProviders } from "./render";

// The story's engine (landing-legal A6, issue 588) on a page of known geometry: every scene is
// 2,000 px tall in a 1280 by 800 window, and the test steps the frames.
const catalog = loadLandingCatalog(join(import.meta.dirname, "../../../../catalog"));
const { measures } = catalog.story;
const SCENE = 2000;
const ORDER = ["hero", "tender", "order", "category", "measure", "progress", "dossier"];
let frames: Map<number, FrameRequestCallback>;
let clock: number;
let live: boolean;
let changed: () => void;

beforeEach(() => {
  frames = new Map();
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
  renderWithProviders(<LandingPage catalog={catalog} />);
  expect(stage().dataset.moving).toBe("true");
  settle();
  expect(stage().dataset.moving, "the stage says it rests").toBe("false");
  expect(tiles()).toHaveLength(73);
  expect(tiles().every((t) => Number(t.style.opacity) > 0 && t.style.transform.includes("translate3d"))).toBe(true);
  expect(figure()).toBe("0");
});

it("marks the measures of the chosen category, and repaints when the choice changes", () => {
  renderWithProviders(<LandingPage catalog={catalog} />);
  readAt("category");
  const yours = () => tiles().map((t) => t.dataset.tone === "yours");
  for (const [index, name] of ["BÁSICA", "MEDIA", "ALTA"].entries()) {
    fireEvent.click(screen.getByRole("radio", { name }));
    expect(yours()).toEqual(measures.map((m) => m.applies[index]));
    expect(tiles().map((t) => t.dataset.off === "true")).toEqual(measures.map((m) => !m.applies[index]));
  }
});

it("opens the measure's sheet in its scene and closes it before the next", () => {
  renderWithProviders(<LandingPage catalog={catalog} />);
  const card = stage().querySelector<HTMLElement>(".story-card")!;
  readAt("order");
  expect(card.style.visibility).toBe("hidden");
  readAt("measure");
  expect([card.style.visibility, card.style.opacity]).toEqual(["visible", "1"]);
  readAt("progress");
  expect(card.style.visibility).toBe("hidden");
});

it("fills the sample record to its real count, takes it back on the way up, and ends in the dossier", () => {
  renderWithProviders(<LandingPage catalog={catalog} />);
  readAt("progress", 1100);
  expect(figure()).toBe(String(assessed));
  expect(tiles().map((t) => t.dataset.status)).toEqual(measures.map(sampleStatus));
  readAt("category");
  expect(figure()).toBe("0");
  readAt("dossier");
  expect(stage().querySelector<HTMLElement>(".story-dossier")!.style.opacity).toBe("1");
});

it("lays the stage out again for a new width, and ignores a phone's browser bars", () => {
  renderWithProviders(<LandingPage catalog={catalog} />);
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
  renderWithProviders(<LandingPage catalog={catalog} />);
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
  const { unmount } = renderWithProviders(<LandingPage catalog={catalog} />);
  expect(frames.size).toBe(1);
  unmount();
  fireEvent.scroll(window);
  expect(frames.size).toBe(0);
});
