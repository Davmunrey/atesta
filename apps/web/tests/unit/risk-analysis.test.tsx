// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RiskAnalysesView } from "@/components/risk-analyses-view";
import { RiskAnalysisView } from "@/components/risk-analysis-view";
import { goTo } from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const api = "/api/v1/orgs/primary";
const base = `${api}/risk-analyses`;
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const term = (key: string, es: string, en: string) => ({ key, es, en });
const method = {
  id: "synthetic", name: "Método sintético", version: "1", reviewed_by: null, reviewed_on: null, sources: [{ title: "Libro sintético", url: "https://example.com/m" }],
  dimensions: [term("D", "Availability", "Availability"), term("C", "Confidentiality", "Confidentiality")],
  levels: [term("B", "Low", "Low"), term("A", "High", "High")], likelihoods: [term("B", "Raro", "Rare"), term("A", "Probable", "Likely")],
  degradations: [term("1", "1%", "1%"), term("100", "100%", "100%")], risks: [term("B", "Leve", "Minor"), term("A", "Severe", "Severe")],
  impact: {}, risk: {}, asset_types: [term("S", "Services", "Services"), term("HW", "Equipos", "Hardware")],
  threats: [{ code: "A.1", title_es: "Corte sintético", asset_types: ["HW"], dimensions: ["D"] }, { code: "A.2", title_es: "Copia sintética", asset_types: ["S"], dimensions: ["C"] }],
  controls: [{ key: "ctl.x", title_es: "Copias de prueba", title_en: "Test backups" }],
};
const threat = {
  asset_id: "srv", revision: 4, threat: "A.1", likelihood: "A", degradation: { D: "100" }, safeguards: "", control_keys: [], residual_likelihood: null, residual_degradation: null,
  treatment: null, action: "", responsible: "", due_on: null, recorded_at: "2026-12-01T00:00:00Z", potential: { risk: "A", dimensions: { D: { impact: "A", risk: "A" } } }, residual: null, complete: false,
};
const done = { ...threat, residual_likelihood: "B", residual_degradation: { D: "1" }, residual: { risk: "B", dimensions: {} }, treatment: "mitigate", action: "Duplicar", responsible: "Ana", complete: true };
const summary = { id: "r1", title: "ERP 2026", scope: "Sede", method: "synthetic", method_name: "Método sintético", copied_from: null, superseded: false, created_at: "2026-12-01T00:00:00Z", acceptance: null, assets: 2, threats: 1, incomplete: 1, residual: {} };
const analysis = {
  ...summary, version: 9, threat_rows: [threat],
  asset_rows: [
    { asset_id: "web", revision: 1, name: "Portal", asset_type: "S", owner: "Ana", values: { D: "A" }, accumulated: { D: "A" }, depends_on: ["srv"] },
    { asset_id: "srv", revision: 1, name: "Servidor", asset_type: "HW", owner: "", values: {}, accumulated: { D: "A" }, depends_on: [] },
  ],
};
const post = (requests: Request[]) => vi.waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });

function open(data: object = analysis, role: "owner" | "member" | "auditor" = "owner") {
  const requests = stubApi({
    [`GET ${api}/risk-method`]: [200, method], [`GET ${base}/r1`]: [200, data], [`POST ${base}/r1/assets`]: [201, data],
    [`POST ${base}/r1/threats`]: [201, data], [`POST ${base}/r1/assets/srv/remove`]: [201, data], [`POST ${base}/r1/acceptance`]: [201, data],
  });
  renderWithProviders(<RiskAnalysisView org={{ ...owner, role }} analysisId="r1" />);
  return requests;
}

it("shows inherited value, computed risk and what is missing", async () => {
  open();
  const assets = await screen.findByRole("region", { name: "Asset table" });
  expect(within(assets).getAllByText("(inherited)")).toHaveLength(1);
  const threats = screen.getByRole("region", { name: "Threat table" });
  expect(within(threats).getByText("Severe")).toBeTruthy();
  expect(within(threats).getByText("Not decided")).toBeTruthy();
  expect(screen.getByText(/1 threat is incomplete/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record acceptance" })).toBeNull();
  expect(screen.getByText(/Content awaiting qualified review/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Download CSV" }).getAttribute("href")).toBe(`${base}/r1/export.csv`);
});

it("records an asset with the values and dependencies a person chooses", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Add asset" }));
  fireEvent.change(screen.getByLabelText("Asset"), { target: { value: "Email" } });
  fireEvent.change(screen.getByLabelText("Type"), { target: { value: "S" } });
  fireEvent.change(screen.getByLabelText("Confidentiality"), { target: { value: "A" } });
  fireEvent.click(screen.getByLabelText("Servidor"));
  fireEvent.submit(screen.getByRole("form", { name: "Add asset" }));
  expect(await (await post(requests)).clone().json()).toEqual({ asset_id: null, revision: null, name: "Email", asset_type: "S", owner: "", values: { C: "A" }, depends_on: ["srv"] });
});

it("preselects no level, and groups the threats usual for the asset", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Add threat" }));
  const likelihood = screen.getByLabelText("Likelihood without safeguards") as HTMLSelectElement;
  expect(likelihood.value).toBe("");
  expect((screen.getByRole("button", { name: "Save threat" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Asset"), { target: { value: "web" } });
  const usual = screen.getByRole("group", { name: "Usual for this type of asset" });
  expect(within(usual).getAllByRole("option").map((o) => o.textContent)).toEqual(["A.2 · Copia sintética"]);
  fireEvent.change(screen.getByLabelText("Threat"), { target: { value: "A.2" } });
  expect(screen.getByText(/For this threat the catalogue lists: Confidentiality\./)).toBeTruthy();
  fireEvent.change(likelihood, { target: { value: "A" } });
  fireEvent.change(screen.getByLabelText("Availability"), { target: { value: "100" } });
  fireEvent.submit(screen.getByRole("form", { name: "Add threat" }));
  expect(await (await post(requests)).clone().json()).toMatchObject({ asset_id: "web", threat: "A.2", likelihood: "A", degradation: { D: "100" }, residual_likelihood: null, residual_degradation: null, treatment: null, due_on: null });
});

it("asks for the whole residual assessment once it starts, and for an action", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Assess A.1" }));
  const after = screen.getByLabelText("Likelihood with safeguards") as HTMLSelectElement;
  expect(after.required).toBe(false);
  fireEvent.change(after, { target: { value: "B" } });
  const residual = screen.getByRole("group", { name: "Degradation with safeguards" });
  const select = within(residual).getByRole("combobox") as HTMLSelectElement;
  expect(select.required).toBe(true);
  fireEvent.change(select, { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("Treatment"), { target: { value: "mitigate" } });
  const action = screen.getByLabelText("What will be done") as HTMLInputElement;
  expect(action.required).toBe(true);
  fireEvent.change(action, { target: { value: "Duplicar" } });
  fireEvent.submit(screen.getByRole("form", { name: "Assess A.1" }));
  expect(await (await post(requests)).clone().json()).toMatchObject({ revision: 4, residual_likelihood: "B", residual_degradation: { D: "1" }, treatment: "mitigate", action: "Duplicar" });
});

it("removes an asset only after confirming", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Remove Servidor" }));
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Yes, remove" }));
  expect(new URL((await post(requests)).url).pathname).toBe(`${base}/r1/assets/srv/remove`);
});

it("records who accepts the residual risk", async () => {
  const requests = open({ ...analysis, incomplete: 0, residual: { B: 1 }, threat_rows: [done] });
  fireEvent.change(await screen.findByLabelText("Accepted by"), { target: { value: "Marta Ruiz" } });
  expect(screen.getByText("Minor: 1")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Next review"), { target: { value: "2027-12-01" } });
  fireEvent.submit(screen.getByRole("button", { name: "Record acceptance" }).closest("form")!);
  expect(await (await post(requests)).clone().json()).toMatchObject({ version: 9, approver_name: "Marta Ruiz", review_on: "2027-12-01" });
});

it("offers no change to an auditor, nor once accepted", async () => {
  open(analysis, "auditor");
  expect(await screen.findByText("An owner or administrator records it.")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("Corte sintético").getAttribute("lang")).toBe("es");
  cleanup();
  open({ ...analysis, acceptance: { approver_name: "Marta Ruiz", accepted_on: "2026-12-01", review_on: "2999-12-01", recorded_at: "2026-12-01T00:00:00Z" } });
  expect(await screen.findByText(/The analysis is closed/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("leads the register with what needs action and starts a copy", async () => {
  const accepted = { ...summary, id: "r0", title: "ERP 2025", acceptance: { approver_name: "M", accepted_on: "2020-01-01", review_on: "2021-01-01", recorded_at: "2020-01-01T00:00:00Z" } };
  const requests = stubApi({ [`GET ${base}`]: [200, [summary, accepted]], [`POST ${base}`]: [201, { ...analysis, id: "r2" }] });
  renderWithProviders(<RiskAnalysesView org={owner} />);
  expect(await screen.findByText("1 analysis with its review overdue and 1 analysis whose residual risk is not accepted.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "New analysis" }));
  fireEvent.change(screen.getByLabelText("Analysis name"), { target: { value: "ERP 2027" } });
  fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "r0" } });
  fireEvent.submit(screen.getByRole("button", { name: "Create analysis" }).closest("form")!);
  expect(await (await post(requests)).clone().json()).toEqual({ title: "ERP 2027", scope: "", copy_from: "r0" });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/risk-analysis?org=primary&id=r2"));
});

it("takes assets from the inventory, without those the analysis has", async () => {
  const requests = stubApi({
    [`GET ${api}/risk-method`]: [200, method], [`GET ${base}/r1`]: [200, analysis], [`POST ${base}/r1/assets/from-inventory`]: [201, analysis],
    [`GET ${api}/assets`]: [200, { assets: [{ id: "srv", name: "Another name" }, { id: "x", name: "PORTAL" }, { id: "gone", name: "Fax", ended_on: "2026-01-01" }, { id: "mail", name: "Mail", asset_type: "S" }], missing: 0, reviews: [] }],
  });
  renderWithProviders(<RiskAnalysisView org={owner} analysisId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Take from the inventory" }));
  const form = within(await screen.findByRole("form", { name: "Take from the inventory" }));
  expect(form.getAllByRole("checkbox")).toHaveLength(1);
  fireEvent.click(form.getByLabelText(/Mail/));
  fireEvent.click(form.getByRole("button", { name: "Add 1 asset" }));
  expect(await (await post(requests)).clone().json()).toEqual({ asset_ids: ["mail"] });
});
