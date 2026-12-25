// @vitest-environment jsdom
/** /frameworks/<slug> (landing-legal amendment A8, issue 707). */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkPage } from "@/components/public/framework-page";
import { FRAMEWORKS } from "@/components/public/site-map";
import { PublicFooter } from "@/components/public/public-footer";
import { PublicHeader } from "@/components/public-header";
import { ComparePage } from "@/components/public/compare-page";
import { ORIGIN } from "@/lib/site";
import { breadcrumbData } from "@/lib/structured-data";
import { frameworkSlugs, loadComparison, loadFrameworkPage } from "@/lib/catalog/frameworks";
import en from "../../messages/en.json";
import { renderWithProviders } from "./render";

vi.mock("next/navigation", () => ({ usePathname: () => "/frameworks/nis2" }));
afterEach(cleanup);
const CATALOG = join(import.meta.dirname, "../../../../catalog");
type Requirement = { id: string; title_es: string; title_en?: string | null; source: string; attributes: { official_text_es?: string; guidance_en?: string } };
const pack = (key: string) => (load(readFileSync(join(CATALOG, `frameworks/${key}/requirements.yaml`), "utf8")) as { requirements: Requirement[] }).requirements;

function words(value: unknown): number {
  if (typeof value === "string") return value.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  return Object.values(value as object).reduce((n: number, v) => n + words(v), 0);
}

it("keeps each page's own copy within 200 words, and claims no certification", () => {
  const messages = en;
  for (const page of Object.values(messages.frameworkPages.pages)) expect(words(page)).toBeLessThanOrEqual(200);
  expect(JSON.stringify(messages.frameworkPages)).not.toMatch(/garantiza|guarantee|certificad[oa]s? por|cumples|compliant|pasar(?:ás)? la auditoría/i);
});

it("has a page for each framework but the ENS, which has its own", () => {
  expect(frameworkSlugs()).toEqual(["iso-27001", "soc-2", "nis2", "dora", "gdpr"]);
  expect(() => loadFrameworkPage("ens", CATALOG)).toThrow();
});

it.each(["iso-27001", "soc-2", "nis2", "dora", "gdpr"])("/frameworks/%s lists every requirement of its pack once, and says it is a draft", (slug) => {
  const catalog = loadFrameworkPage(slug, CATALOG);
  const requirements = pack(catalog.pack);
  renderWithProviders(<FrameworkPage catalog={catalog} />);
  const main = screen.getByRole("main");
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  expect(within(main).getByText(/^Draft framework/)).toBeTruthy();
  expect(within(main).getByText(/Evidence requests taken from an official guide exist only for the ENS today/)).toBeTruthy();
  const items = [...main.querySelectorAll(".framework-items li, .evidence-table tbody tr")];
  expect(items).toHaveLength(requirements.length);
  expect(catalog.groups.flatMap((g) => g.items.map((r) => r.id)).sort()).toEqual(requirements.map((r) => r.id).sort());
  for (const r of requirements) expect(items.some((li) => li.textContent!.includes(r.title_en ?? r.title_es)), r.id).toBe(true);
  // Every link of the index of the page has somewhere to go.
  for (const a of main.querySelectorAll('a[href^="#"]')) expect(document.querySelector(a.getAttribute("href")!)).toBeTruthy();
  expect(within(main).getByRole("table", { name: /^Common control/ }).querySelectorAll("tbody tr")).toHaveLength(6);
  expect(main.textContent).toContain(en.landing.view.map.note);
  expect(main.textContent).not.toMatch(/Muñoz/);
});

it("names an article by its number, never by the chapter and section of its code", () => {
  for (const slug of ["dora", "gdpr"]) {
    const labels = loadFrameworkPage(slug, CATALOG).groups.flatMap((g) => g.items.map((i) => i.label));
    expect(labels.filter((label) => !/^art\. \d/.test(label)), slug).toEqual([]);
  }
});

it("shows beside each requirement the evidence its pack's own guide ends with, and none where there is no guide (A11)", () => {
  for (const slug of ["iso-27001", "soc-2"]) {
    const catalog = loadFrameworkPage(slug, CATALOG);
    const guides = new Map(pack(catalog.pack).map((r) => [r.id, r.attributes.guidance_en!]));
    renderWithProviders(<FrameworkPage catalog={catalog} />);
    const rows = [...document.querySelectorAll(".evidence-table tbody tr")];
    expect(rows).toHaveLength(guides.size);
    for (const r of catalog.groups.flatMap((g) => g.items)) {
      expect(guides.get(r.id)!.toLowerCase(), r.id).toContain(`evidence: ${r.evidence!.toLowerCase()}`);
      expect(rows.some((row) => row.querySelector("th")!.textContent === r.label && row.lastElementChild!.textContent === r.evidence), r.id).toBe(true);
    }
    expect(screen.getByText(/await qualified review/, { selector: ".product-body" })).toBeTruthy();
    cleanup();
  }
  renderWithProviders(<FrameworkPage catalog={loadFrameworkPage("nis2", CATALOG)} />);
  expect(document.querySelector(".evidence-table")).toBeNull();
});

it("compares the frameworks with their own count and source, and says it is a summary (A11)", () => {
  const catalog = loadComparison(CATALOG);
  expect(catalog.frameworks.map((f) => f.href)).toEqual(FRAMEWORKS.map((f) => f.href));
  renderWithProviders(<ComparePage catalog={catalog} />);
  const rows = [...screen.getByRole("region", { name: "The six frameworks side by side" }).querySelectorAll("tbody tr")];
  expect(rows).toHaveLength(6);
  catalog.frameworks.forEach((f, i) => {
    expect(rows[i]!.querySelector("th a")!.getAttribute("href")).toBe(f.href);
    expect(rows[i]!.textContent).toContain(`${pack(f.pack).length} requirements`);
    expect(rows[i]!.querySelector(".compare-source")!.getAttribute("href")).toBe(f.source);
  });
  expect(screen.getByText(/summary, not legal advice/)).toBeTruthy();
  expect(screen.getByText(/ISO itself does not certify/)).toBeTruthy();
  expect(words(en.compare)).toBeLessThanOrEqual(450);
});

it("shows where the page sits, and tells search engines the same (A11)", () => {
  renderWithProviders(<FrameworkPage catalog={loadFrameworkPage("iso-27001", CATALOG)} />);
  const trail = screen.getByRole("navigation", { name: "Breadcrumbs" });
  const data = JSON.parse(breadcrumbData("/frameworks/iso-27001")) as { "@type": string; itemListElement: { position: number; name: string; item: string }[] };
  expect(data["@type"]).toBe("BreadcrumbList");
  expect([...trail.querySelectorAll("li")].map((li) => li.textContent)).toEqual(data.itemListElement.map((s) => s.name));
  expect(data.itemListElement.map((s) => s.item)).toEqual(["/", "/frameworks", "/frameworks/iso-27001"].map((p) => `${ORIGIN}${p}`));
  expect([...trail.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual(["/", "/frameworks"]);
});

it("says whose words the titles are: the law's, or Grulla's where the standard is copyrighted", () => {
  expect(loadFrameworkPage("iso-27001", CATALOG).official).toBe(false);
  for (const slug of ["nis2", "dora", "gdpr"]) expect(loadFrameworkPage(slug, CATALOG).official, slug).toBe(true);
  renderWithProviders(<FrameworkPage catalog={loadFrameworkPage("iso-27001", CATALOG)} />);
  expect(screen.getByText(/The standard's text is copyrighted/)).toBeTruthy();
  expect(document.querySelectorAll('.framework-items [lang="es"]')).toHaveLength(0);
});

it("lists the six frameworks in the menu and the footer", () => {
  expect(FRAMEWORKS.map((f) => f.href)).toEqual(["/frameworks/iso-27001", "/frameworks/soc-2", "/ens", "/frameworks/nis2", "/frameworks/dora", "/frameworks/gdpr"]);
  renderWithProviders(<><PublicHeader /><PublicFooter /></>);
  const button = screen.getByRole("button", { name: "Frameworks" });
  const panel = document.getElementById(button.getAttribute("aria-controls")!)!;
  for (const { href } of FRAMEWORKS) {
    expect(panel.querySelector(`a[href="${href}"]`), href).toBeTruthy();
    expect(screen.getByRole("contentinfo").querySelector(`a[href="${href}"]`), href).toBeTruthy();
  }
});
