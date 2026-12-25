// @vitest-environment jsdom
/** /frameworks/<slug>/self-check, the sample rehearsal of the first framework, and SOC 2 (landing-legal amendment A10). */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkPage } from "@/components/public/framework-page";
import { PublicFooter } from "@/components/public/public-footer";
import { SelfCheckPage } from "@/components/public/self-check-page";
import { CHECKS, FRAMEWORKS } from "@/components/public/site-map";
import { PublicHeader } from "@/components/public-header";
import fixture from "@/content/landing-fixture.json";
import { checkSlugs, loadFrameworkPage, loadSelfCheck } from "@/lib/catalog/frameworks";
import en from "../../messages/en.json";
import { renderWithProviders } from "./render";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const CATALOG = join(import.meta.dirname, "../../../../catalog");
const yaml = <T,>(path: string) => load(readFileSync(join(CATALOG, path), "utf8")) as T;
type Requirement = { id: string; title_en: string; attributes: { guidance_en: string } };

it("opens the menu and the footer with ISO 27001, then SOC 2 and the ENS", () => {
  expect(FRAMEWORKS.map((f) => f.key)).toEqual(["iso27001", "soc2", "ens", "nis2", "dora", "gdpr"]);
  expect(CHECKS.map((c) => c.href)).toEqual(["/frameworks/iso-27001/self-check"]);
  renderWithProviders(<><PublicHeader /><PublicFooter /></>);
  expect(screen.getByRole("contentinfo").querySelector('a[href="/frameworks/iso-27001/self-check"]')!.textContent).toBe("ISO\u00a027001 self-check");
});

it("asks with the pack's own title and evidence, and never with words of the standard", () => {
  expect(checkSlugs()).toEqual(["iso-27001"]);
  expect(() => loadSelfCheck("nis2", CATALOG)).toThrow();
  const check = loadSelfCheck("iso-27001", CATALOG);
  const pack = new Map(yaml<{ requirements: Requirement[] }>("frameworks/iso27001_2022/requirements.yaml").requirements.map((r) => [r.id, r]));
  expect(check.total).toBe(pack.size);
  expect(check.questions).toHaveLength(12);
  for (const q of check.questions) {
    expect(q.title).toBe(pack.get(q.code)!.title_en);
    expect(pack.get(q.code)!.attributes.guidance_en.toLowerCase()).toContain(`evidence: ${q.evidence.toLowerCase()}`);
  }
});

it("lists what is missing, with no score, and sends and stores nothing", () => {
  const sent = vi.fn();
  vi.stubGlobal("fetch", sent);
  localStorage.clear();
  sessionStorage.clear();
  const check = loadSelfCheck("iso-27001", CATALOG);
  renderWithProviders(<SelfCheckPage check={check} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("What could you show an ISO\u00a027001 auditor tomorrow?");
  const main = screen.getByRole("main");
  const result = main.querySelector<HTMLElement>(".rehearsal-result")!;
  const written = vi.fn(async () => {});
  vi.stubGlobal("navigator", { clipboard: { writeText: written } });
  const questions = within(main).getAllByRole("group");
  expect(questions).toHaveLength(12);
  expect(within(main).queryByRole("button", { name: "Copy the list for Excel" })).toBeNull();
  fireEvent.click(within(questions[2]!).getByRole("radio", { name: "I cannot show it" }));
  expect(result.textContent).toContain("Answered 1 of 12. You cannot show 1.");
  expect(within(result).getAllByRole("listitem")).toHaveLength(1);
  expect(within(result).getByRole("listitem").textContent).toContain(check.questions[2]!.evidence);
  // The count is announced; the list is not, or every answer would read it whole.
  expect(within(result).getByRole("status").textContent).toBe("Answered 1 of 12. You cannot show 1.");
  fireEvent.click(within(main).getByRole("button", { name: "Copy the list for Excel" }));
  // A bare "6.1.3" or "6.2" would paste as a date or a number.
  expect(written).toHaveBeenCalledWith(`Reference\tSubject\tEvidence\nISO 27001 ${check.questions[2]!.code}\t${check.questions[2]!.title}\t${check.questions[2]!.evidence}`);
  for (const q of questions) fireEvent.click(within(q).getByRole("radio", { name: "I can show it" }));
  expect(within(result).queryByRole("listitem")).toBeNull();
  expect(result.textContent).toContain("An auditor may ask about any of the other 111.");
  expect(main.textContent).not.toMatch(/%|you comply|you will pass|\bready\b/i);
  expect(main.textContent).toContain("await qualified review");
  expect(main.textContent).toContain("not the standard's text");
  fireEvent.click(within(main).getByRole("button", { name: "Start again" }));
  expect(within(main).queryAllByRole("radio", { checked: true })).toHaveLength(0);
  expect(document.activeElement).toBe(within(questions[0]!).getAllByRole("radio")[0]);
  expect(sent).not.toHaveBeenCalled();
  expect([localStorage.length, sessionStorage.length]).toEqual([0, 0]);
});

it("keeps the check's copy within 200 words and free of promises", () => {
  const text = JSON.stringify(Object.values(en.selfCheck));
  expect(text.split(/\s+/).length).toBeLessThanOrEqual(200);
  expect(text).not.toMatch(/guarantee|certif|you comply/i);
});

it("rehearses ISO 27001 as the sample: each question sits on a requirement the product would ask it from", () => {
  const { framework, questions } = fixture.rehearsal.example;
  expect(framework).toBe("iso27001_2022");
  const mappings = yaml<{ mappings: { requirement_id: string; control_id: string }[] }>(`frameworks/${framework}/mappings.yaml`).mappings;
  // The register each question comes from (rehearsal_threads.py) and its common control.
  const control = { accounts_to_remove: "ctl.access_review", supplier_unreviewed: "ctl.supplier_cloud_review", training_reach: "ctl.people_awareness", unanswered: null };
  for (const [code, kind] of Object.entries(questions)) {
    const from = control[kind as keyof typeof control];
    expect(mappings.some((m) => m.requirement_id === code && (from === null || m.control_id === from)), code).toBe(true);
  }
  renderWithProviders(<FrameworkPage catalog={loadFrameworkPage("iso-27001", CATALOG)} />);
  const section = document.getElementById("try")!;
  expect(within(section).getAllByRole("group").map((g) => g.querySelector(".lv-code")!.textContent)).toEqual(Object.keys(questions));
  expect(screen.getByRole("link", { name: "Take the free self-check" }).getAttribute("href")).toBe("/frameworks/iso-27001/self-check");
});

it("says of SOC 2 what it is: a report by an independent auditor, over a period, on draft content", () => {
  const catalog = loadFrameworkPage("soc-2", CATALOG);
  expect([catalog.count, catalog.official]).toEqual([61, false]);
  renderWithProviders(<FrameworkPage catalog={catalog} />);
  const main = screen.getByRole("main").textContent!;
  expect(main).toContain("issued by an independent auditor (CPA), not by Grulla");
  expect(main).toContain("A Type 2 report covers months, not one day");
  expect(main).toMatch(/Draft framework/);
  // A group's title already carries its number: it is not written twice.
  expect(main).not.toMatch(/CC1\s*CC1/);
  expect(document.getElementById("try")).toBeNull();
  expect(screen.queryByRole("link", { name: "Take the free self-check" })).toBeNull();
});
