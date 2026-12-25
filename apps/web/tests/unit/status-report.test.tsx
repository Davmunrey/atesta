// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import { IncidentView } from "@/components/incident-view";
import { IncidentsView } from "@/components/incidents-view";
import { framework } from "../fixtures/framework";
import { openMeasures, renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = "/api/v1/orgs/primary";
const base = `${org}/frameworks/synthetic_alpha`;
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const auditor = { ...owner, role: "auditor" as const, access_expires_on: "2027-01-01" };
const refs = [{ guide: "Guía sintética", edition: "2026-05", section: "2.1", page: 8 }];
const scale = {
  category_axis: "tier", required_by_category: { LOW: "L1" }, compliance_target: 95, refs, reviewed_by: null, reviewed_on: null,
  levels: [{ key: "L0", points: 0, es: "Inexistente", en: "Nonexistent" }, { key: "L1", points: 50, es: "Repetible", en: "Repeatable" }],
};
const register = {
  framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "c", axes: {}, scope: null, review: null, groups_es: [], term_labels: [], profiles: [], scope_guide: null, maturity_scale: scale,
  items: [{ code: "R1", title_es: "Protección de cuentas de prueba", title_en: null, selection_basis: null, proposal: { decision: "applies", rule: null, level: null }, assessment: null, assignment: null }],
};
const report = { framework_key: "synthetic_alpha", framework_name: "S", scale, category: "LOW", undecided: 1, rows: [],
  maturity: { value: 62.5, rated: 1, total: 2, target: 50 }, compliance: { value: 100, rated: 1, total: 1, target: 95 } };
const post = (requests: Request[]) => vi.waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });

function framed(maturity: object, over: object = {}) {
  return stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [200, { ...register, ...over }], [`GET ${base}/maturity`]: [200, maturity], [`POST ${base}/register/R1`]: [201, {}] });
}

it("says an index is partial while measures lack a level", async () => {
  framed(report);
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  fireEvent.click(await screen.findByRole("button", { name: /^Maturity/ }));
  expect((await screen.findByText(/Partial: 1 of 2 measures with a level/)).textContent).toContain("Target: 50");
  expect(screen.getByText(/^1 measure with a level/)).toBeTruthy();
  expect(screen.getByText(/1 measure has no decision/)).toBeTruthy();
  expect(screen.getByText(/pending qualified review/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Download levels as CSV" }).getAttribute("href")).toBe(`${base}/maturity.csv`);
});

it("asks for the category before it shows an index", async () => {
  framed({ ...report, category: null, maturity: null, compliance: null });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  fireEvent.click(await screen.findByRole("button", { name: /^Maturity/ }));
  expect(await screen.findByText("Define the system category in the scope to work out the indices.")).toBeTruthy();
});

it("records the level a person chooses, and none when the measure does not apply", async () => {
  const requests = framed(report);
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  await openMeasures();
  fireEvent.click(await screen.findByRole("button", { name: "Assess this measure", hidden: true }));
  const level = screen.getByLabelText("Maturity level") as HTMLSelectElement;
  expect(level.value).toBe(""); // Grulla proposes none
  fireEvent.change(level, { target: { value: "L1" } });
  fireEvent.submit(level.closest("form")!);
  expect(await (await post(requests)).clone().json()).toMatchObject({ applicability: "applies", maturity: "L1" });
  cleanup();
  const again = framed(report);
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  await openMeasures();
  fireEvent.click(await screen.findByRole("button", { name: "Assess this measure", hidden: true }));
  const form = screen.getByLabelText("Maturity level").closest("form")!;
  fireEvent.change(screen.getByLabelText("Maturity level"), { target: { value: "L1" } });
  fireEvent.click(within(form).getByLabelText("Not applicable"));
  fireEvent.submit(form);
  expect(await (await post(again)).clone().json()).toMatchObject({ applicability: "not_applicable", maturity: null });
});

it("shows no maturity for a framework without a scale", async () => {
  framed(report, { maturity_scale: null });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  await openMeasures();
  fireEvent.click(await screen.findByRole("button", { name: "Assess this measure", hidden: true }));
  expect(screen.queryByLabelText("Maturity level")).toBeNull();
  expect(screen.queryByText("Maturity for the yearly report")).toBeNull();
});

const exchange = { framework_key: "synthetic_alpha", framework_name: "Marco sintético", platform: "PLATAFORMA", classification_guide: "Guía 2", classes: ["Código dañino", "Otros"], impacts: ["I0 – Irrelevante", "I4 - Muy Alto"], refused_names: [], refs,
  years: [{ year: 2026, incidents: 2, rated: 1 }, { year: 2025, incidents: 1, rated: 1 }] };
const incident = { id: "i1", title: "Correo caído", aware_at: "2026-11-20T09:30:00Z", classified_at: null, significant: false, personal_data: false, created_at: "2026-11-20T10:00:00Z", closed_at: "2026-11-21T10:00:00Z", next_due_at: null, overdue: 0, unfollowed: [], clocks: [],
  updates: [
    { kind: "rated", clock: null, note: "", recorded_at: "2026-11-22T10:00:00Z", rating: { framework_key: "synthetic_alpha", incident_class: "Otros", impact: "I0 – Irrelevante" } },
    { kind: "rated", clock: null, note: "", recorded_at: "2026-11-23T10:00:00Z", rating: { framework_key: "synthetic_alpha", incident_class: "Código dañino", impact: "I0 – Irrelevante" } },
  ] };

it("offers the file only for years whose incidents are all rated", async () => {
  stubApi({ [`GET ${org}/incidents`]: [200, []], [`GET ${org}/incidents/exchanges`]: [200, [exchange]], [`GET ${org}/incidents/criteria`]: [200, []] });
  renderWithProviders(<IncidentsView org={owner} />);
  expect(await screen.findByText("1 incident still to rate")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Download the 2026 XML" })).toBeNull();
  expect(screen.getByRole("link", { name: "Download the 2025 XML" }).getAttribute("href")).toBe(`${base}/incidents.xml?year=2025`);
});

it("rates a closed incident with the guide's words, starting from the latest rating", async () => {
  const requests = stubApi({ [`GET ${org}/incidents/i1`]: [200, incident], [`GET ${org}/incidents/exchanges`]: [200, [exchange]], [`POST ${org}/incidents/i1/ratings`]: [201, incident] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  const kind = await screen.findByLabelText("Incident class") as HTMLSelectElement;
  expect(kind.value).toBe("Código dañino");
  fireEvent.change(screen.getByLabelText("Impact"), { target: { value: "I4 - Muy Alto" } });
  fireEvent.submit(kind.closest("form")!);
  expect(await (await post(requests)).clone().json()).toEqual({ framework_key: "synthetic_alpha", incident_class: "Código dañino", impact: "I4 - Muy Alto" });
});

it("lets an auditor read a rating but not change it", async () => {
  stubApi({ [`GET ${org}/incidents/i1`]: [200, incident], [`GET ${org}/incidents/exchanges`]: [200, [exchange]] });
  renderWithProviders(<IncidentView org={auditor} incidentId="i1" />);
  expect(await screen.findByRole("heading", { name: "Class and impact: Marco sintético" })).toBeTruthy();
  expect(screen.getByText(/^Recorded:/).textContent).toBe("Recorded: Código dañino, I0 – Irrelevante.");
  expect(screen.queryByLabelText("Impact")).toBeNull();
});
