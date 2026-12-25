// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, expect, it, vi } from "vitest";
import { LandingPage } from "@/components/landing/landing-page";
import { layoutStage, SCENES, staggered } from "@/components/landing/story-layout";
import { sampleStatus } from "@/components/landing/story-parts";
import { IncidentView } from "@/components/landing/moment-views";
import { PublicHeader } from "@/components/public-header";
import { legalEntity } from "@/content/legal-entity";
import article from "@/content/ens-article-2.json";
import fixture from "@/content/landing-fixture.json";
import { loadLandingCatalog } from "@/lib/catalog/landing";
import en from "../../messages/en.json";
import es from "../../messages/es.json";
import { legalIssues } from "../../scripts/check-legal";
import { renderWithProviders } from "./render";

// Landing (landing-legal spec, L6; amendment A6, issue 588: the 73 measures tell it).
vi.mock("next/navigation", () => ({ usePathname: () => "/" }));
afterEach(cleanup);

const WEB = join(import.meta.dirname, "../..");
const CATALOG = join(WEB, "../../catalog");
const catalog = loadLandingCatalog(CATALOG);
const landing = (locale: "es" | "en" = "es") => renderWithProviders(<LandingPage catalog={catalog} />, locale);
const mappingTable = () => within(document.querySelector<HTMLElement>('[aria-labelledby="frameworks-title"]')!).getByRole("table");
const yaml = <T,>(path: string) => load(readFileSync(join(CATALOG, path), "utf8")) as T;
type Requirement = { id: string; title_es: string; source: string; attributes: Record<string, unknown> };
const requirement = (pack: string, id: string) => yaml<{ requirements: Requirement[] }>(`frameworks/${pack}/requirements.yaml`).requirements.find((r) => r.id === id)!;

function words(value: unknown): number {
  if (typeof value === "string") return value.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  if (value && typeof value === "object") return Object.entries(value).filter(([key]) => key !== "view").reduce((n, [, v]) => n + words(v), 0);
  return 0;
}

// Amendment A7: the other registers and the three readers need more words than A6's 630.
it.each([["es", es], ["en", en]])("keeps the %s marketing copy within 900 words, product views excluded", (_, messages) => {
  expect(words(messages.landing)).toBeLessThanOrEqual(900);
  expect(words(messages.landing)).toBeGreaterThan(300);
});

it("tells the story of the 73 measures, then answers and asks", () => {
  landing();
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "El ENS llega con el pliego", "Las 73, cada una en su sitio", "Quizá no te toquen todas",
    "Lo que pide la ley, junto a lo que haces tú", "Qué falta y quién lo lleva", "El auditor recibe un solo dossier",
    "La auditoría vuelve, al menos cada dos años", "No solo el ENS: riesgos, proveedores, auditorías y dirección", "La misma evidencia, también para NIS2, RGPD y DORA",
    "Por qué Atesta, según quién seas", "Lo que conviene saber antes de escribirnos", "Trae el pliego y sales con tu lista de medidas",
  ]);
  expect([...document.querySelectorAll<HTMLElement>("[data-scene]")].map((el) => el.dataset.scene)).toEqual([...SCENES]);
});

it("leads with the ENS and asks for access by email", () => {
  landing();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("El ENS son 73 medidas. Atesta las pone en orden.");
  const requests = screen.getAllByRole("link", { name: "Solicitar acceso" });
  expect(requests).toHaveLength(3);
  for (const link of requests) expect(link.getAttribute("href")).toBe(`mailto:${legalEntity.email}?subject=Acceso%20a%20Atesta`);
});

it("counts the measures of each category from the official selection tables, and carries the choice to the request", () => {
  const ens = yaml<{ requirements: Requirement[] }>("frameworks/ens_rd311_2022/requirements.yaml").requirements;
  const asks = (levels: string[]) => ens.filter((r) => (r.attributes.selection_rules as { level: string; rule: string }[])
    .some((x) => levels.includes(x.level) && x.rule !== "n.a.")).length;
  const expected = { "BÁSICA": asks(["BÁSICA", "BAJO"]), MEDIA: asks(["MEDIA", "MEDIO"]), ALTA: asks(["ALTA", "ALTO"]) };
  expect(expected).toEqual({ "BÁSICA": 52, MEDIA: 68, ALTA: 73 });
  landing();
  const scene = document.querySelector<HTMLElement>('[data-scene="category"]')!;
  expect(within(scene).getByRole("status").textContent).toContain("68");
  for (const [name, count] of Object.entries(expected)) {
    fireEvent.click(within(scene).getByRole("radio", { name }));
    expect(within(scene).getByRole("status").textContent).toContain(`${count} medidas como máximo`);
    expect(scene.querySelectorAll('.story-tile[data-off="false"]')).toHaveLength(count);
    expect(screen.getAllByRole("link", { name: "Solicitar acceso" })[0]!.getAttribute("href")).toContain(encodeURIComponent(`categoría ${name}`));
  }
});

it("quotes the law from its sources: article 2.3 in fragments of the stored text, the measure from the catalog", () => {
  for (const part of article.excerpt_es.flatMap((p) => p.split(/ ?\[…\],? ?/)).filter(Boolean)) expect(article.text_es).toContain(part);
  landing();
  const tender = document.querySelector<HTMLElement>('[data-scene="tender"]')!;
  expect(within(tender).getByRole("link", { name: /artículo 2\.3/ }).getAttribute("href")).toBe(article.source);
  expect(tender.querySelector(".official-text")!.getAttribute("lang")).toBe("es");
  const measure = requirement("ens_rd311_2022", catalog.measure.code);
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
  landing();
  const scene = document.querySelector<HTMLElement>('[data-scene="progress"]')!;
  expect(scene.textContent).toContain("58 de 73 medidas evaluadas");
  expect(within(scene).getByText("Datos de ejemplo")).toBeTruthy();
});

it("says what Atesta is not, and hides the stage from assistive technology", () => {
  landing();
  expect(screen.getByText(/^No\. Atesta prepara tus medidas/)).toBeTruthy();
  expect(screen.getByText(/son un borrador, pendiente de revisión/)).toBeTruthy();
  expect(screen.getByText(/^Próximamente, y solo con permisos de lectura/)).toBeTruthy();
  expect(screen.getByText(/^Todavía no está abierto al público/)).toBeTruthy();
  expect(document.querySelector(".story-rail")!.getAttribute("aria-hidden")).toBe("true");
});

it("places every tile inside the stage's region, off the copy, at any size", () => {
  const tiles = catalog.story.measures.map((m) => ({ group: m.group, focus: m.code === catalog.measure.code }));
  for (const [width, height, heroBottom] of [[360, 640, 480], [390, 664, 470], [768, 1024, 520], [1024, 768, 560], [1440, 900, 620], [1920, 1080, 700]] as const) {
    const stage = layoutStage(tiles, { width, height, heroBottom });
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

it("maps one common control to ENS, NIS2, RGPD and DORA from signed mappings only, without the reviewer's name", () => {
  const packs = ["ens_rd311_2022", "nis2", "gdpr_art32", "dora"];
  const signed = packs.map((pack) => yaml<{ mappings: { requirement_id: string; control_id: string; reviewed_by: string | null }[] }>(`frameworks/${pack}/mappings.yaml`)
    .mappings.filter((m) => m.control_id === catalog.mapping.control.id && m.reviewed_by).map((m) => m.requirement_id));
  expect(catalog.mapping.rows.map((r) => r.framework)).toEqual(packs);
  catalog.mapping.rows.forEach((row, i) => {
    expect(signed[i]).toContain(row.id);
    const source = requirement(row.framework, row.id);
    expect(row.title_es).toBe(source.title_es);
    expect(row.source).toBe(source.source);
  });
  landing();
  const table = mappingTable();
  expect(within(table).getByText(catalog.mapping.control.title_es, { exact: false })).toBeTruthy();
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getByRole("rowheader").textContent)).toEqual(["ENS", "NIS2", "RGPD", "DORA"]);
  expect(rows[0]!.querySelector("a")!.getAttribute("href")).toBe(catalog.mapping.rows[0]!.source);
  expect(screen.getByRole("main").textContent).not.toMatch(/Muñoz|según (?:el|tu) plan/i);
});

it("shows the ENS incident duty, art. 33.7 of RD 311/2022, with no invented deadline", () => {
  renderWithProviders(<IncidentView />);
  const view = screen.getByRole("figure");
  expect(view.textContent).toContain("art. 33.7");
  expect(view.textContent).toContain("INCIBE-CERT");
  expect(view.textContent).not.toMatch(/NIS2|2022\/2555|Vence|\b\d+ ?h\b/);
  expect(view.querySelector(".li-bar, .li-clock")).toBeNull();
});

it("says how the trial works and gives no price, which is the owner's to set (L6)", () => {
  for (const m of [es, en]) {
    expect(m.landing.questions.cost.a).toMatch(/14/);
    expect(JSON.stringify(m.landing)).not.toMatch(/€|EUR|\$\d/);
  }
});

it("closes by saying what happens after writing to us", () => {
  landing();
  const close = screen.getByRole("heading", { level: 2, name: "Trae el pliego y sales con tu lista de medidas" }).closest("section")!;
  expect(within(close).getByText(/vemos tu categoría, las medidas que te tocan/)).toBeTruthy();
  expect(within(close).getByText(legalEntity.email)).toBeTruthy();
});

it("renders the English landing completely", () => {
  landing("en");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("The ENS is 73 measures. Atesta puts them in order.");
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(12);
  expect(within(mappingTable()).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["ENS", "NIS2", "GDPR", "DORA"]);
});

// The critique's lines (A4): a sober, direct tone has no taglines, puns or plan wording.
const BANNED = [
  "El ENS no cabe en una hoja de cálculo", "Tu próxima auditoría, preparada", "Míralo con tus propias medidas",
  "Lo que Atesta puede tocar", "Sin fuente, no hay respuesta", "Según el plan", "según tu plan", "Un año de ENS",
  "does not fit in a spreadsheet", "Your next audit, prepared", "See it with your own measures", "What Atesta can touch, ",
  "No source, no answer", "By plan", "more by plan", "A year of ENS",
];
it.each([["es", es], ["en", en]])("keeps the replaced lines out of the %s messages", (_, messages) => {
  const text = JSON.stringify(messages);
  for (const line of BANNED) expect(text, line).not.toContain(line);
});

it("never breaks body text inside a word, and keeps figures and headlines in their limits", () => {
  const base = readFileSync(join(WEB, "../../packages/ui/src/styles/base.css"), "utf8");
  const css = readFileSync(join(WEB, "src/styles/landing.css"), "utf8");
  const tokens = readFileSync(join(WEB, "../../packages/ui/src/styles/tokens.css"), "utf8");
  // Public pages break a word only when it cannot fit; the console keeps `anywhere` for long names.
  expect(base).toMatch(/\.landing :is\(h1, h2, p, li\) \{ overflow-wrap: break-word; \}/);
  expect(base).toMatch(/text-wrap: pretty/);
  // Nothing overshoots: no cubic-bezier with a y control point above 1.
  for (const [, , y1, , y2] of tokens.matchAll(/cubic-bezier\(([\d.]+), ([\d.]+), ([\d.]+), ([\d.]+)\)/g)) {
    expect(Number(y1)).toBeLessThanOrEqual(1);
    expect(Number(y2)).toBeLessThanOrEqual(1);
  }
  // The hero headline stops at 5rem (DESIGN.md).
  for (const [, max] of css.matchAll(/\.landing-title[^{]*\{[^}]*font-size: clamp\([^,]+,[^,]+, ([\d.]+)rem\)/g)) expect(Number(max)).toBeLessThanOrEqual(5);
});

it("names every ENS measure in the product views exactly as the catalog does", () => {
  const ens = yaml<{ requirements: Requirement[] }>("frameworks/ens_rd311_2022/requirements.yaml").requirements;
  const names = new Map(ens.map((r) => [r.id, r.title_es]));
  expect(fixture.origin).toBe("illustrative");
  for (const item of fixture.attention) expect(names.get(item.code), item.code).toBe(item.title_es);
  expect(fixture.counts.total).toBe(names.size);
});

it("puts the brand lockup, sign-in and the access request in the landing header", () => {
  renderWithProviders(<PublicHeader />);
  const home = screen.getByRole("link", { name: "Volver al inicio de Atesta" });
  expect(home.querySelector("svg[aria-hidden='true']")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Entrar" }).getAttribute("href")).toBe("/auth/login?lang=es");
  expect(screen.getByRole("link", { name: "Solicitar acceso" }).getAttribute("href")).toBe(`mailto:${legalEntity.email}`);
});

it("blocks a release while any legal field is still a placeholder", () => {
  expect(legalIssues(legalEntity)).toEqual(["name", "nif", "address", "registry"]);
  expect(legalEntity.email).toBe("hello@atesta.cloud");
  expect(legalIssues({ name: "A", nif: "B", address: "C", registry: "D", email: "pendiente@atesta.invalid" })).toEqual(["email"]);
});

it("shows the other registers with the console's own columns and states, labelled once (A7, issue 685)", () => {
  landing();
  const section = document.querySelector<HTMLElement>(".landing-breadth")!;
  expect(within(section).getAllByText("Datos de ejemplo")).toHaveLength(1);
  const tabs = within(section).getAllByRole("tab");
  expect(tabs.map((x) => x.textContent)).toEqual(["Riesgos", "Proveedores", "Auditorías internas", "Continuidad", "Gobierno", "Informe mensual"]);
  // Every view is in the page, the first one showing, so nothing depends on a script but the choice.
  const panels = [...section.querySelectorAll<HTMLElement>("[role=tabpanel]")];
  expect(panels.map((p) => p.hidden)).toEqual([false, true, true, true, true, true]);
  const columns = { 0: es.risks.residual, 1: es.routines.suppliers.criticality, 2: es.routines.audits.findings, 3: es.routines.continuity.rto, 4: es.governance.objectives.target, 5: es.report.worse };
  for (const [i, column] of Object.entries(columns)) expect(panels[Number(i)]!.textContent).toContain(column);
  // The risk levels are the method's own words.
  const levels = yaml<{ risks: { es: string; en: string }[] }>("risk_methods/magerit_v3.yaml").risks;
  for (const [m, lang] of [[es, "es"], [en, "en"]] as const) for (const risk of Object.values(m.landing.view.breadth.risks)) expect(levels.map((l) => l[lang])).toContain(risk.level);
});

it("moves between the registers with the keyboard, selection following focus", () => {
  landing();
  const tab = (name: string) => screen.getByRole("tab", { name });
  tab("Riesgos").focus();
  for (const [key, name] of [["ArrowRight", "Proveedores"], ["ArrowDown", "Auditorías internas"], ["End", "Informe mensual"], ["ArrowDown", "Riesgos"], ["ArrowUp", "Informe mensual"], ["Home", "Riesgos"]] as const) {
    fireEvent.keyDown(document.activeElement!, { key });
    expect(document.activeElement).toBe(tab(name));
    expect(tab(name).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe(tab(name).id);
    expect(screen.getAllByRole("tab").filter((x) => x.tabIndex === 0)).toEqual([tab(name)]);
  }
  fireEvent.keyDown(document.activeElement!, { key: "a" });
  fireEvent.keyDown(document.activeElement!, { key: "ArrowLeft", altKey: true }); // the browser's "back"
  expect(tab("Riesgos").getAttribute("aria-selected")).toBe("true");
  fireEvent.click(tab("Continuidad"));
  expect(screen.getByRole("tabpanel").textContent).toContain("La última prueba tuvo problemas");
});

it("keeps the sample report in step with the other views", () => {
  landing();
  fireEvent.click(screen.getByRole("tab", { name: "Informe mensual" }));
  const text = screen.getByRole("tabpanel").textContent!;
  expect(text).toContain(`${fixture.counts.implemented} de ${fixture.counts.total} medidas implantadas`);
  expect(text).toContain("aprobar 1 plan de continuidad y tratar o aceptar 1 riesgo por encima del límite");
});

it("names every framework of the catalog as a draft, and announces nothing that is not in it", () => {
  const packs = { ENS: "ens_rd311_2022", NIS2: "nis2", DORA: "dora", RGPD: "gdpr_art32", LOPDGDD: "lopdgdd", "ISO 27001": "iso27001_2022", "SOC 2": "soc2" };
  for (const [name, pack] of Object.entries(packs)) {
    expect(es.landing.breadth.frameworks).toContain(name);
    expect(yaml<{ status: string }>(`frameworks/${pack}/pack.yaml`).status, `${pack} is no longer a draft: change the landing's line`).toBe("draft");
  }
});

it("says why Atesta to a company, a consultancy and an auditor", () => {
  landing();
  const section = screen.getByRole("heading", { level: 2, name: "Por qué Atesta, según quién seas" }).closest("section")!;
  expect(within(section).getAllByRole("heading", { level: 3 })).toHaveLength(3);
  expect(within(section).getByRole("link", { name: "Atesta para consultoras" }).getAttribute("href")).toBe("/consultoras");
});

it("sends every «which ones apply to me» to the self-diagnosis (issue 686)", () => {
  landing();
  for (const name of ["Ver cuáles me tocan", "No sé mi categoría", "Hacer antes el autodiagnóstico"]) expect(screen.getByRole("link", { name }).getAttribute("href")).toBe("/diagnostico");
});
