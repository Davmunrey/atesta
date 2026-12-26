// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, expect, it, vi } from "vitest";
import { staggered } from "@/components/landing/stage-layout";
import { layoutStage, SCENES } from "@/components/landing/story-layout";
import { sampleStatus } from "@/components/landing/story-parts";
import { EnsPage } from "@/components/public/ens-page";
import { legalEntity } from "@/content/legal-entity";
import article from "@/content/ens-article-2.json";
import fixture from "@/content/landing-fixture.json";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { loadEnsStory } from "@/lib/catalog/ens-story";
import { renderWithProviders } from "./render";

// The ENS story (landing-legal A6, issue 588), which opens /ens since A8 (issue 706).
vi.mock("next/navigation", () => ({ usePathname: () => "/ens" }));
afterEach(cleanup);

const CATALOG = join(import.meta.dirname, "../../../../catalog");
const catalog = loadEnsStory(CATALOG);
const list = loadEnsCatalog(CATALOG);
const page = () => renderWithProviders(<EnsPage catalog={list} story={catalog} />);
type Requirement = { id: string; title_es: string; source: string; attributes: Record<string, unknown> };
const requirements = (load(readFileSync(join(CATALOG, "frameworks/ens_rd311_2022/requirements.yaml"), "utf8")) as { requirements: Requirement[] }).requirements;

it("tells the story of the 73 measures whole, then the cycle, the categories, the questions and the list", () => {
  page();
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "The ENS arrives with the tender", "All 73, each in its place", "They may not all apply to you",
    "What the law asks, next to what you do", "What is missing and who owns it", "The auditor gets a single dossier",
    "The audit comes back, at least every two years", "Three categories", "Which category am I in?", "The 73 measures", "Prepare the ENS with Grulla.",
  ]);
  expect([...document.querySelectorAll<HTMLElement>("[data-scene]")].map((el) => el.dataset.scene)).toEqual([...SCENES]);
  const ids = [...document.querySelectorAll("[id]")].map((el) => el.id);
  expect(new Set(ids).size, "every id once").toBe(ids.length);
});

it("leads with the 73 measures and asks for access by email", () => {
  page();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("The ENS is 73 measures. Grulla puts them in order.");
  for (const link of screen.getAllByRole("link", { name: "Request access" })) expect(link.getAttribute("href")).toBe(`mailto:${legalEntity.email}?subject=Access%20to%20Grulla`);
  for (const name of ["See which ones apply to me", "I don't know my category"]) expect(screen.getByRole("link", { name }).getAttribute("href")).toBe("/ens-check");
});

it("counts the measures of each category from the official selection tables, and carries the choice to the request", () => {
  const asks = (levels: string[]) => requirements.filter((r) => (r.attributes.selection_rules as { level: string; rule: string }[])
    .some((x) => levels.includes(x.level) && x.rule !== "n.a.")).length;
  const expected = { "BÁSICA": asks(["BÁSICA", "BAJO"]), MEDIA: asks(["MEDIA", "MEDIO"]), ALTA: asks(["ALTA", "ALTO"]) };
  expect(expected).toEqual({ "BÁSICA": 52, MEDIA: 68, ALTA: 73 });
  page();
  const scene = document.querySelector<HTMLElement>('[data-scene="category"]')!;
  expect(within(scene).getByRole("status").textContent).toContain("68");
  for (const [name, count] of Object.entries(expected)) {
    fireEvent.click(within(scene).getByRole("radio", { name }));
    expect(within(scene).getByRole("status").textContent).toContain(`${count} measures at most`);
    expect(scene.querySelectorAll('.story-tile[data-off="false"]')).toHaveLength(count);
    expect(screen.getAllByRole("link", { name: "Request access" })[0]!.getAttribute("href")).toContain(encodeURIComponent(`category ${name}`));
  }
});

it("quotes the law from its sources: article 2.3 in fragments of the stored text, the measure from the catalog", () => {
  for (const part of article.excerpt_es.flatMap((p) => p.split(/ ?\[…\],? ?/)).filter(Boolean)) expect(article.text_es).toContain(part);
  page();
  const tender = document.querySelector<HTMLElement>('[data-scene="tender"]')!;
  expect(within(tender).getByRole("link", { name: /article 2\.3/i }).getAttribute("href")).toBe(article.source);
  expect(tender.querySelector(".official-text")!.getAttribute("lang")).toBe("es");
  const measure = requirements.find((r) => r.id === catalog.measure.code)!;
  expect(String(measure.attributes.official_text_es)).toContain(catalog.measure.paragraphs.join("\n\n"));
  const scene = document.querySelector<HTMLElement>('[data-scene="measure"]')!;
  expect(scene.querySelector("mark")!.textContent).toBe(catalog.measure.paragraphs.at(-1));
  expect(within(scene).getByRole("link", { name: /BOE/ }).getAttribute("href")).toBe(measure.source);
});

it("adds up the sample record, labels it, and never counts what the table does not ask for", () => {
  const states = catalog.story.measures.map(sampleStatus);
  const having = (state: string) => states.filter((x) => x === state).length;
  const { partial, missing, pending } = fixture.story;
  // No code is listed twice or outside the measures the sample's category asks for.
  expect([having("partial"), having("missing"), having("pending")]).toEqual([partial.length, missing.length, pending.length]);
  const c = fixture.counts;
  expect([having("implemented"), having("partial"), having("missing"), having("na")]).toEqual([c.implemented, c.partial, c.not_implemented, c.not_applicable]);
  expect(states.length - having("pending")).toBe(c.assessed);
  page();
  const scene = document.querySelector<HTMLElement>('[data-scene="progress"]')!;
  expect(scene.textContent).toContain("58 of 73 measures assessed");
  expect(within(scene).getByText("Sample data")).toBeTruthy();
});

it("places every tile inside the stage's region, off the copy, at any size", () => {
  const tiles = catalog.story.measures.map((m) => ({ group: m.group, focus: m.code === catalog.measure.code }));
  for (const [width, height, heroBottom] of [[360, 640, 480], [390, 664, 470], [768, 1024, 520], [1024, 768, 560], [1440, 900, 620], [1920, 1080, 700]] as const) {
    const stage = layoutStage(tiles, { width, height, heroBottom, inkBottom: 300 });
    const r = stage.region;
    for (const p of stage.scenes.order) {
      expect(p.x, `${width}`).toBeGreaterThanOrEqual(r.x - 1);
      expect(p.x + stage.tile.width, `${width}`).toBeLessThanOrEqual(r.x + r.width + 1);
      expect(p.y + stage.tile.height, `${width}`).toBeLessThanOrEqual(r.y + r.height + 1);
    }
    expect(new Set(stage.scenes.order.map((p) => `${Math.round(p.x)},${Math.round(p.y)}`)).size).toBe(73);
    if (!stage.wide) for (const p of stage.scenes.hero) expect(p.y, `${width}`).toBeGreaterThan(heroBottom);
  }
  expect([staggered(0, 72, 73), staggered(1, 72, 73), staggered(0, 0, 73), staggered(1, 0, 73)]).toEqual([0, 1, 0, 1]);
});
