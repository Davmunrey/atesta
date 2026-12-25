// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import type { Crosswalk, Register } from "@/lib/api/register-hooks";
import { framework } from "../fixtures/framework";
import { openMeasures, renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/frameworks/synthetic_alpha";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const item = (code: string) => ({ code, title_es: `Measure ${code}`, title_en: null, selection_basis: null, proposal: { decision: "undecided" as const, rule: null, level: null }, assessment: null, assignment: null, has_evidence: false });
const register: Register = {
  framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2", axes: {}, scope: null, review: null,
  groups_es: [], term_labels: [], profiles: [], scope_guide: null, items: ["R1", "R2", "R3", "R4"].map(item),
};
const ref = (page: number) => ({ guide: "Guía sintética", edition: "2099-01", section: "6", page });
/** Synthetic relation: never a real normative pack. */
const crosswalk: Crosswalk = {
  framework_key: "synthetic_beta", framework_name: "Marco Beta", readable: true, source: "https://example.test/guide",
  limits_es: "Límites sintéticos.", limits_en: "Synthetic limits.", reviewed_by: null, reviewed_on: null,
  items: [
    { code: "R1", level: "analogous", refs: [ref(30)], note_es: "Nota sintética.", note_en: "Synthetic note.", related: [
      { code: "B.1", main: true, title_es: "Access", title_en: "Access", state: "implemented" },
      { code: "B.2", main: false, title_es: "Records", title_en: "Logs", state: null }] },
    { code: "R2", level: "partial", refs: [ref(31)], note_es: null, note_en: null, related: [{ code: "B.2", main: true, title_es: "Records", title_en: "Logs", state: null }] },
    { code: "R3", level: "none", refs: [ref(32)], note_es: null, note_en: null, related: [] },
    { code: "R4", level: "none", refs: [ref(33)], note_es: null, note_en: null, related: [] },
  ],
};
const render = (body: Crosswalk[]) => {
  stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [200, register], [`GET ${base}/crosswalks`]: [200, body] });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
};
const codes = () => [...document.querySelectorAll("details.requirement-row > summary .requirement-code")].map((n) => n.textContent);
const row = (code: string) => within([...document.querySelectorAll<HTMLElement>("details.requirement-row")].find((r) => r.querySelector(".requirement-code")?.textContent === code)!);

it("filters the measures by what the other framework prepares, and back", async () => {
  render([crosswalk]);
  const group = within(await screen.findByRole("group", { name: "Filter by match with Marco Beta" }));
  const none = group.getByRole("button", { name: "No counterpart 2" });
  expect(none.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(none);
  expect(codes()).toEqual(["R3", "R4"]);
  expect(none.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(none);
  expect(codes()).toHaveLength(framework.requirements.length);
});

it("shows each reference with the organization's own record and the citation", async () => {
  render([crosswalk]);
  await openMeasures();
  const r1 = within((await screen.findAllByText("Marco Beta: Analogous"))[0]!.closest("details")!);
  const references = r1.getAllByRole("listitem", { hidden: true }).map((li) => li.textContent);
  expect(references).toEqual(["B.1 Access · mainImplemented", "B.2 LogsNot recorded"]);
  expect(r1.getByText("Synthetic note.")).toBeTruthy();
  expect(r1.getByText(/Guía sintética.*p\. 30/)).toBeTruthy();
  // Context only: the measure itself is still pending.
  expect(row("R1").getByText("Pending")).toBeTruthy();
  expect(screen.getByText(/Awaiting qualified review/)).toBeTruthy();
});

it("shows identifiers only when the plan closes the other framework", async () => {
  render([{ ...crosswalk, readable: false, items: crosswalk.items.map((i) => ({ ...i, related: i.related.map((r) => ({ ...r, title_es: null, title_en: null, state: null })) })) }]);
  expect(await screen.findByText(/Your plan does not open Marco Beta/)).toBeTruthy();
  expect(screen.queryByText("Not recorded")).toBeNull();
});

it("reads in English and disappears without a crosswalk", async () => {
  render([crosswalk]);
  expect(await screen.findByRole("button", { name: "No counterpart 2" })).toBeTruthy();
  await openMeasures();
  expect(screen.getByText("Synthetic note.")).toBeTruthy();
  cleanup();
  render([]);
  await screen.findByRole("heading", { name: "Your organization's self-assessment" });
  expect(screen.queryByText(/If you already work with/)).toBeNull();
});
