// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DiagnosisPage } from "@/components/public/diagnosis-page";
import { EnsPage } from "@/components/public/ens-page";
import { PublicHeader } from "@/components/public-header";
import { PublicFooter } from "@/components/public/public-footer";
import { loadEnsCatalog } from "@/lib/catalog/ens";
import { loadEnsStory } from "@/lib/catalog/ens-story";
import { applicableGroups, asSheet, fromFragment } from "@/lib/diagnosis";
import { buildIndex } from "../../scripts/assistant-index";
import faq from "@/content/assistant-faq.json";
import en from "../../messages/en.json";
import es from "../../messages/es.json";
import { renderWithProviders } from "./render";

/** The public self-diagnosis (landing-legal amendment A7, issue 686). */
const CATALOG = join(import.meta.dirname, "../../../../catalog");
const catalog = loadEnsCatalog(CATALOG);
const index = buildIndex(CATALOG, faq);
const ORDER = ["BAJO", "MEDIO", "ALTO"];
type Requirement = { id: string; attributes: { selection_basis: string; selection_rules: { level: string; rule: string }[] } };
const { requirements } = load(readFileSync(join(CATALOG, "frameworks/ens_rd311_2022/requirements.yaml"), "utf8")) as { requirements: Requirement[] };
const all = (level: string) => ({ C: level, I: level, T: level, A: level, D: level });
const codes = (picked: Record<string, string>) => applicableGroups(catalog, picked, ORDER).flatMap((g) => g.measures.map((m) => m.code));

beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(index)))); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists what the selection table asks for, dimension by dimension", () => {
  expect([codes(all("BAJO")).length, codes(all("MEDIO")).length, codes(all("ALTO")).length]).toEqual([52, 68, 73]);
  // One high dimension makes the category ALTA without raising the measures of the others.
  const picked = { ...all("BAJO"), D: "ALTO" };
  const category = { BAJO: "BÁSICA", MEDIO: "MEDIA", ALTO: "ALTA" }.ALTO;
  const expected = requirements.filter(({ attributes: { selection_basis, selection_rules } }) => {
    const keys = selection_basis.split(" · ")[1]!;
    const level = keys === "Todas" ? category : keys.split(" ").includes("D") ? "ALTO" : "BAJO";
    return selection_rules.find((r) => r.level === level)!.rule !== "n.a.";
  }).map((r) => r.id);
  expect(codes(picked).toSorted()).toEqual(expected.toSorted());
  expect(expected.length).toBeLessThan(73);
  expect(codes({ C: "ALTO" })).not.toContain("op.cont.1"); // an unanswered dimension proposes nothing
});

it("writes one measure per row for a spreadsheet", () => {
  const rows = asSheet(["Código", "Medida", "Exigencia"], applicableGroups(catalog, all("BAJO"), ORDER)).split("\n");
  expect(rows).toHaveLength(53);
  expect(rows[1]).toBe("org.1\tPolítica de seguridad\taplica");
  for (const row of rows) expect(row.split("\t")).toHaveLength(3);
  // No cell starts with a character a spreadsheet reads as a formula.
  const high = asSheet(["Código", "Medida", "Exigencia"], applicableGroups(catalog, all("ALTO"), ORDER)).split("\n").flatMap((row) => row.split("\t"));
  expect(high.filter((cell) => /^[+=@-]/.test(cell))).toEqual([]);
  expect(high.some((cell) => /^aplica \+/.test(cell))).toBe(true);
});

async function answer(level: string) {
  for (const group of await screen.findAllByRole("radiogroup")) fireEvent.click(within(group).getByRole("radio", { name: level }));
}

it("asks five questions, then lists the measures and carries the category to the request", async () => {
  renderWithProviders(<DiagnosisPage catalog={catalog} />);
  expect(screen.queryByRole("heading", { level: 2, name: /de 73/ })).toBeNull();
  await answer("MEDIO");
  const result = screen.getByRole("heading", { level: 2, name: "Te tocan 68 medidas de 73" }).closest("section")!;
  expect(result.id).toBe("resultado");
  expect(screen.getByRole("link", { name: "Ver las 68 medidas" }).getAttribute("href")).toBe("#resultado");
  expect(result.querySelectorAll(".diagnosis-list li")).toHaveLength(68);
  expect(result.textContent).toContain("categoría MEDIA");
  expect(result.textContent).toContain("Es una orientación");
  expect(within(result).getByRole("link", { name: "org.1" }).getAttribute("href")).toMatch(/^https:\/\/www\.boe\.es\//);
  expect(screen.getByRole("link", { name: "Solicitar acceso" }).getAttribute("href")).toContain(encodeURIComponent("categoría MEDIA"));
  // Changing an answer changes the list.
  await answer("BAJO");
  expect(screen.getByRole("heading", { level: 2, name: "Te tocan 52 medidas de 73" })).toBeTruthy();
});

it("sends and stores nothing: the only request is the site's own index", async () => {
  localStorage.clear();
  sessionStorage.clear();
  renderWithProviders(<DiagnosisPage catalog={catalog} />);
  await answer("ALTO");
  expect(vi.mocked(fetch).mock.calls.map(([url]) => url)).toEqual(["/assistant/index.json"]);
  expect([localStorage.length, sessionStorage.length, document.cookie]).toEqual([0, 0, ""]);
  expect(document.querySelector("input[type=email], input[type=text], form")).toBeNull();
});

it("reads the scale of harm as the guide's note does", () => {
  const note = index.flows.valuation!.notes.find((n) => n.cite.kind === "guide" && n.cite.section === "2.1")!;
  expect(note.text.es).toContain("limitado es bajo, grave es medio y muy grave es alto");
  expect(note.cite).toMatchObject({ guide: "CCN-STIC 803", edition: "2025-06", page: 7 });
  expect(es.diagnostico.scale.source).toContain("CCN-STIC 803 (2025-06), apartado 2.1, p. 7");
});

it("is in the site's menu and linked from /ens", async () => {
  const site = renderWithProviders(<><PublicHeader /><PublicFooter /></>);
  expect(site.container.querySelectorAll("a[href=\"/diagnostico\"]").length).toBeGreaterThan(1);
  cleanup();
  renderWithProviders(<EnsPage catalog={catalog} story={loadEnsStory(CATALOG)} />);
  await answer("BAJO");
  const href = screen.getByRole("link", { name: "Ver las medidas que te tocan" }).getAttribute("href")!;
  expect(href).toBe("/diagnostico#C=BAJO&I=BAJO&T=BAJO&A=BAJO&D=BAJO");
  // The answers given on /ens are not asked for again.
  cleanup();
  window.history.replaceState(null, "", href);
  renderWithProviders(<DiagnosisPage catalog={catalog} />);
  expect(await screen.findByRole("heading", { level: 2, name: "Te tocan 52 medidas de 73" })).toBeTruthy();
  expect(screen.getAllByRole("radio", { name: "BAJO", checked: true })).toHaveLength(5);
  // They leave the address once read: a reload never brings back answers that were changed since.
  expect(window.location.href).toMatch(/\/diagnostico$/);
  window.history.replaceState(null, "", "/");
});

it("ignores an address that does not answer every question with a level of the table", () => {
  const keys = ["C", "I", "T", "A", "D"];
  expect(fromFragment("#C=BAJO&I=ALTO&T=BAJO&A=MEDIO&D=BAJO", keys, ORDER)).toEqual({ C: "BAJO", I: "ALTO", T: "BAJO", A: "MEDIO", D: "BAJO" });
  for (const hash of ["", "#resultado", "#C=BAJO", "#C=x&I=ALTO&T=BAJO&A=MEDIO&D=BAJO"]) expect(fromFragment(hash, keys, ORDER)).toBeNull();
});

it.each([["es", es], ["en", en]])("keeps the %s copy within 200 words and free of promises", (_, messages) => {
  const text = JSON.stringify(Object.values(messages.diagnostico));
  expect(text.split(/\s+/).length).toBeLessThanOrEqual(200);
  expect(text).not.toMatch(/garantiza|certifica|cumples|guarantee|certif|you comply/i);
});

it("renders the English page completely", async () => {
  renderWithProviders(<DiagnosisPage catalog={catalog} />, "en");
  await answer("Low (BAJO)");
  expect(screen.getByRole("heading", { level: 2, name: "52 measures apply to you, of 73" })).toBeTruthy();
});
