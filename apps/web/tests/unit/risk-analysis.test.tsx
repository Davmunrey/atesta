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
  dimensions: [term("D", "Disponibilidad", "Availability"), term("C", "Confidencialidad", "Confidentiality")],
  levels: [term("B", "Bajo", "Low"), term("A", "Alto", "High")], likelihoods: [term("B", "Raro", "Rare"), term("A", "Probable", "Likely")],
  degradations: [term("1", "1 %", "1%"), term("100", "100 %", "100%")], risks: [term("B", "Leve", "Minor"), term("A", "Grave", "Severe")],
  impact: {}, risk: {}, asset_types: [term("S", "Servicios", "Services"), term("HW", "Equipos", "Hardware")],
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

function open(data: object = analysis, role: "owner" | "member" | "auditor" = "owner", locale?: "en") {
  const requests = stubApi({
    [`GET ${api}/risk-method`]: [200, method], [`GET ${base}/r1`]: [200, data], [`POST ${base}/r1/assets`]: [201, data],
    [`POST ${base}/r1/threats`]: [201, data], [`POST ${base}/r1/assets/srv/remove`]: [201, data], [`POST ${base}/r1/acceptance`]: [201, data],
  });
  renderWithProviders(<RiskAnalysisView org={{ ...owner, role }} analysisId="r1" />, locale);
  return requests;
}

it("shows inherited value, computed risk and what is missing", async () => {
  open();
  const assets = await screen.findByRole("region", { name: "Tabla de activos" });
  expect(within(assets).getAllByText("(heredado)")).toHaveLength(1);
  const threats = screen.getByRole("region", { name: "Tabla de amenazas" });
  expect(within(threats).getByText("Grave")).toBeTruthy();
  expect(within(threats).getByText("Sin decidir")).toBeTruthy();
  expect(screen.getByText(/Falta 1 amenaza por completar/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Registrar aceptación" })).toBeNull();
  expect(screen.getByText(/pendiente de revisión cualificada/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Descargar en CSV" }).getAttribute("href")).toBe(`${base}/r1/export.csv?lang=es`);
});

it("records an asset with the values and dependencies a person chooses", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Añadir activo" }));
  fireEvent.change(screen.getByLabelText("Activo"), { target: { value: "Correo" } });
  fireEvent.change(screen.getByLabelText("Tipo"), { target: { value: "S" } });
  fireEvent.change(screen.getByLabelText("Confidencialidad"), { target: { value: "A" } });
  fireEvent.click(screen.getByLabelText("Servidor"));
  fireEvent.submit(screen.getByRole("form", { name: "Añadir activo" }));
  expect(await (await post(requests)).clone().json()).toEqual({ asset_id: null, revision: null, name: "Correo", asset_type: "S", owner: "", values: { C: "A" }, depends_on: ["srv"] });
});

it("preselects no level, and groups the threats usual for the asset", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Añadir amenaza" }));
  const likelihood = screen.getByLabelText("Probabilidad sin salvaguardas") as HTMLSelectElement;
  expect(likelihood.value).toBe("");
  expect((screen.getByRole("button", { name: "Guardar amenaza" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Activo"), { target: { value: "web" } });
  const usual = screen.getByRole("group", { name: "Habituales en este tipo de activo" });
  expect(within(usual).getAllByRole("option").map((o) => o.textContent)).toEqual(["A.2 · Copia sintética"]);
  fireEvent.change(screen.getByLabelText("Amenaza"), { target: { value: "A.2" } });
  expect(screen.getByText(/El catálogo indica para esta amenaza: Confidencialidad\./)).toBeTruthy();
  fireEvent.change(likelihood, { target: { value: "A" } });
  fireEvent.change(screen.getByLabelText("Disponibilidad"), { target: { value: "100" } });
  fireEvent.submit(screen.getByRole("form", { name: "Añadir amenaza" }));
  expect(await (await post(requests)).clone().json()).toMatchObject({ asset_id: "web", threat: "A.2", likelihood: "A", degradation: { D: "100" }, residual_likelihood: null, residual_degradation: null, treatment: null, due_on: null });
});

it("asks for the whole residual assessment once it starts, and for an action", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Valorar A.1" }));
  const after = screen.getByLabelText("Probabilidad con salvaguardas") as HTMLSelectElement;
  expect(after.required).toBe(false);
  fireEvent.change(after, { target: { value: "B" } });
  const residual = screen.getByRole("group", { name: "Degradación con salvaguardas" });
  const select = within(residual).getByRole("combobox") as HTMLSelectElement;
  expect(select.required).toBe(true);
  fireEvent.change(select, { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("Tratamiento"), { target: { value: "mitigate" } });
  const action = screen.getByLabelText("Qué se hará") as HTMLInputElement;
  expect(action.required).toBe(true);
  fireEvent.change(action, { target: { value: "Duplicar" } });
  fireEvent.submit(screen.getByRole("form", { name: "Valorar A.1" }));
  expect(await (await post(requests)).clone().json()).toMatchObject({ revision: 4, residual_likelihood: "B", residual_degradation: { D: "1" }, treatment: "mitigate", action: "Duplicar" });
});

it("removes an asset only after confirming", async () => {
  const requests = open();
  fireEvent.click(await screen.findByRole("button", { name: "Quitar Servidor" }));
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Sí, quitar" }));
  expect(new URL((await post(requests)).url).pathname).toBe(`${base}/r1/assets/srv/remove`);
});

it("records who accepts the residual risk", async () => {
  const requests = open({ ...analysis, incomplete: 0, residual: { B: 1 }, threat_rows: [done] });
  fireEvent.change(await screen.findByLabelText("Aceptado por"), { target: { value: "Marta Ruiz" } });
  expect(screen.getByText("Leve: 1")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Próxima revisión"), { target: { value: "2027-12-01" } });
  fireEvent.submit(screen.getByRole("button", { name: "Registrar aceptación" }).closest("form")!);
  expect(await (await post(requests)).clone().json()).toMatchObject({ version: 9, approver_name: "Marta Ruiz", review_on: "2027-12-01" });
});

it("offers no change to an auditor, nor once accepted", async () => {
  open(analysis, "auditor", "en");
  expect(await screen.findByText("An owner or administrator records it.")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("Corte sintético").getAttribute("lang")).toBe("es");
  cleanup();
  open({ ...analysis, acceptance: { approver_name: "Marta Ruiz", accepted_on: "2026-12-01", review_on: "2999-12-01", recorded_at: "2026-12-01T00:00:00Z" } });
  expect(await screen.findByText(/El análisis está cerrado/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("leads the register with what needs action and starts a copy", async () => {
  const accepted = { ...summary, id: "r0", title: "ERP 2025", acceptance: { approver_name: "M", accepted_on: "2020-01-01", review_on: "2021-01-01", recorded_at: "2020-01-01T00:00:00Z" } };
  const requests = stubApi({ [`GET ${base}`]: [200, [summary, accepted]], [`POST ${base}`]: [201, { ...analysis, id: "r2" }] });
  renderWithProviders(<RiskAnalysesView org={owner} />);
  expect(await screen.findByText("1 análisis con la revisión vencida y 1 análisis sin aceptar el riesgo residual.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Nuevo análisis" }));
  fireEvent.change(screen.getByLabelText("Nombre del análisis"), { target: { value: "ERP 2027" } });
  fireEvent.change(screen.getByLabelText("Partir de"), { target: { value: "r0" } });
  fireEvent.submit(screen.getByRole("button", { name: "Crear análisis" }).closest("form")!);
  expect(await (await post(requests)).clone().json()).toEqual({ title: "ERP 2027", scope: "", copy_from: "r0" });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/risk-analysis?org=primary&id=r2"));
});
