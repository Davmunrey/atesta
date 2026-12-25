// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MyWorkView } from "@/components/my-work-view";
import { RiskView } from "@/components/risk-view";
import { RisksView } from "@/components/risks-view";
import type { RiskDetail, RiskEvaluation, RiskSummary } from "@/lib/api/risk-register";
import { registerSummary } from "@/lib/summaries";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/components/auth-gate", () => ({ useMe: () => ({ id: "u-ana", email: "ana@example.test", memberships: [] }) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const api = "/api/v1/orgs/primary";
const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const term = (key: string, es: string, en: string) => ({ key, es, en });
const method = {
  id: "synthetic", name: "Método sintético", version: "1", reviewed_by: null, reviewed_on: null, sources: [], dimensions: [], degradations: [], impact: {}, asset_types: [], threats: [],
  levels: [term("B", "Bajo", "Low"), term("A", "Alto", "High")], likelihoods: [term("B", "Raro", "Rare"), term("A", "Probable", "Likely")],
  risks: [term("B", "Leve", "Minor"), term("M", "Medio", "Medium"), term("A", "Grave", "Severe")], risk: { B: ["B", "M"], A: ["M", "A"] },
  controls: [{ key: "ctl.x", title_es: "Copias de prueba", title_en: "Test backups" }],
};
const members = [{ user_id: "u-ana", email: "ana@example.test", display_name: "Ana", role: "member" }];
const evaluation = (over: Partial<RiskEvaluation> = {}): RiskEvaluation => ({ impact: "A", likelihood: "A", level: "A", residual_impact: "B", residual_likelihood: "B", residual_level: "B", treatment: "mitigate",
  rationale: "", accepted_by: null, evaluated_on: "2026-12-01", review_on: "2999-06-01", recorded_by: "u-ana", recorded_at: "2026-12-01T10:00:00Z", ...over });
const risk = (id: string, over: Partial<RiskSummary> = {}): RiskSummary => ({ id, title: `Riesgo ${id}`, description: "", category: "financial", owner_user_id: "u-ana", supplier_id: null, supplier_name: null,
  control_keys: [], status: "open", created_at: "2026-12-01T09:00:00Z", evaluation: evaluation(), above_appetite: false, needs_decision: false, review_overdue: false, open_actions: 0, ...over });
const detail = (over: Partial<RiskDetail> = {}): RiskDetail => ({ ...risk("r1"), version_id: "v1", limit: "B", actions: [], evaluations: [evaluation()],
  versions: [{ title: "Riesgo r1", description: "", category: "financial", owner_user_id: "u-ana", control_keys: [], status: "open", note: "", recorded_by: "u-ana", recorded_at: "2026-12-01T09:00:00Z" }], ...over });
const high = evaluation({ residual_impact: "A", residual_likelihood: "A", residual_level: "A" });
const appetite = { limits: { financial: "B" }, statement: "", approver_name: "Consejo", approved_on: "2026-12-01", recorded_at: "2026-12-01T00:00:00Z" };
const analysis = { id: "a1", title: "ERP 2026", method_name: "Método sintético", residual_level: "A", residual: { A: 1, B: 3 }, above_appetite: 1, needs_decision: false, review_on: "2999-01-01", review_overdue: false };

function list(risks: RiskSummary[], over: object = {}, role: "owner" | "auditor" = "owner", locale?: "en") {
  const requests = stubApi({ [`GET ${api}/risks`]: [200, { risks, analyses: [], supplier_candidates: [], appetite: null, ...over }], [`GET ${api}/risk-method`]: [200, method], [`GET ${api}/members`]: [200, members],
    [`GET ${api}/suppliers`]: [200, []], [`POST ${api}/risk-appetite`]: [201, appetite], [`POST ${api}/risks`]: [422, { detail: { code: "compliance.risk_invalid" } }] });
  renderWithProviders(<RisksView org={{ ...org, role }} />, locale);
  return requests;
}
function open(data: RiskDetail, role: "owner" | "member" | "auditor" = "owner") {
  const requests = stubApi({ [`GET ${api}/risks/r1`]: [200, data], [`GET ${api}/risk-method`]: [200, method], [`GET ${api}/members`]: [200, members], [`GET ${api}/suppliers`]: [200, []],
    ...Object.fromEntries(["evaluations", "close", "reopen", "actions", "actions/t1/close"].map((p) => [`POST ${api}/risks/r1/${p}`, [201, data]])), [`PUT ${api}/risks/r1`]: [200, data] });
  renderWithProviders(<RiskView org={{ ...org, role }} riskId="r1" />);
  return requests;
}
const sent = (requests: Request[], method = "POST") => vi.waitFor(() => { const r = requests.find((q) => q.method === method); if (!r) throw new Error("nothing sent"); return r; });
const fill = (label: string | RegExp, value: string, at: { getByLabelText: typeof screen.getByLabelText } = screen) => fireEvent.change(at.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("leads with what needs action and says each risk's state in words", async () => {
  list([risk("a", { evaluation: null, above_appetite: null }), risk("b", { evaluation: high, above_appetite: true, needs_decision: true }),
    risk("c", { evaluation: { ...high, treatment: "accept", accepted_by: "Marta" }, above_appetite: true }), risk("d")]);
  expect((await screen.findByText(/1 riesgo por encima del límite y 1 riesgo sin valorar/)).closest(".record-summary")).toBeTruthy();
  const rows = within(await screen.findByRole("region", { name: "Tabla de riesgos" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => r.querySelector(".badge")?.textContent)).toEqual(["Sin valorar", "Supera el límite", "Aceptado por encima del límite", "Dentro del límite"]);
  expect(rows.map((r) => r.querySelector(".badge")?.getAttribute("data-severity"))).toEqual(["missing", "overdue", "missing", "done"]);
  expect(await within(rows[0]!).findByText("Financiero · Ana")).toBeTruthy();
});

it("offers a high-risk supplier and fills in only its name and supplier", async () => {
  const supplier_candidates = [{ supplier_id: "s1", name: "Nube Ejemplo", service: "Correo", level: "very_high", assessment_id: "a1" }];
  const requests = list([], { supplier_candidates });
  expect((await screen.findByRole("link", { name: "Nube Ejemplo" })).getAttribute("href")).toBe("/app/supplier-assessment?org=primary&id=a1");
  expect(screen.getByText("Muy alto")).toBeTruthy();
  press("Registrar riesgo de Nube Ejemplo");
  const title = screen.getByLabelText<HTMLInputElement>("Nombre del riesgo");
  expect(document.activeElement).toBe(title);
  expect(title.value).toBe("Riesgo del proveedor Nube Ejemplo");
  expect(screen.getByLabelText<HTMLSelectElement>("Categoría").value).toBe(""); // a person chooses it
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fill("Categoría", "operational");
  press("Registrar riesgo");
  expect(await (await sent(requests)).json()).toMatchObject({ title: "Riesgo del proveedor Nube Ejemplo", supplier_id: "s1", category: "operational" });
  cleanup();
  list([], { supplier_candidates }, "auditor");
  expect(await screen.findByRole("link", { name: "Nube Ejemplo" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Registrar riesgo/ })).toBeNull();
});

it("starts a new register with its empty list alone", async () => {
  list([]);
  expect(await screen.findByText("Aún no hay riesgos registrados.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Nuevo riesgo" })).toBeTruthy();
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Ver y crear análisis" })).toBeTruthy();
});

it("tells a reader that nothing is recorded, with no form", async () => {
  list([], {}, "auditor");
  expect(await screen.findByText("Aún no hay riesgos registrados.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Registrar riesgo" })).toBeNull();
});

it("sends the version the form was opened on", async () => {
  const requests = open(detail({ version_id: "v7" }));
  fireEvent.click(await screen.findByRole("button", { name: "Editar" }));
  press("Guardar cambios");
  expect(await (await sent(requests, "PUT")).clone().json()).toMatchObject({ version_id: "v7" });
});

it("filters by category, by status and by a cell of the map", async () => {
  list([risk("a", { evaluation: high }), risk("b", { category: "legal" }), risk("c", { status: "closed" })]);
  const titles = () => within(screen.getByRole("region", { name: "Tabla de riesgos" })).getAllByRole("link").map((l) => l.textContent);
  const map = await screen.findByRole("region", { name: "Mapa de riesgo residual" });
  expect(titles()).toEqual(["Riesgo a", "Riesgo b"]);
  const cell = within(map).getAllByRole("button", { name: "1 riesgo" })[0]!; // the highest impact comes first
  fireEvent.click(cell);
  expect(cell.getAttribute("aria-pressed")).toBe("true");
  expect(titles()).toEqual(["Riesgo a"]);
  fill("Categoría", "operational", within(screen.getByRole("group", { name: "Filtros" })));
  press("Quitar filtros");
  fill("Situación", "closed");
  expect(titles()).toEqual(["Riesgo c"]);
});

it("shows accepted analyses without copying them, and no limit as no limit", async () => {
  list([], { analyses: [analysis] });
  const panel = await screen.findByRole("region", { name: "Análisis de sistemas" });
  expect(within(panel).getByRole("link", { name: "ERP 2026" }).getAttribute("href")).toBe("/app/risk-analysis?org=primary&id=a1");
  expect(within(panel).getByText("Grave: 1 · Leve: 3")).toBeTruthy();
  expect(screen.getByText(/Nadie ha fijado el límite/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Ver y crear análisis" }).getAttribute("href")).toBe("/app/risk-analyses?org=primary");
});

it("records the limit a person chooses per category", async () => {
  const requests = list([risk("a")]);
  fireEvent.click(await screen.findByRole("button", { name: "Fijar el límite" }));
  const form = within(screen.getByRole("form", { name: "Límite aceptable" }));
  fill("Financiero", "M", form); fill("Legal", "B", form); fill("Legal", "", form);
  fill("Aprobado por", "Consejo", form); fill("Fecha de aprobación", "2026-12-01", form);
  press("Registrar el límite");
  expect(await (await sent(requests)).json()).toEqual({ limits: { financial: "M" }, statement: "", approver_name: "Consejo", approved_on: "2026-12-01" });
});

it("lets an auditor read and nothing else, in English", async () => {
  list([risk("a")], { appetite }, "auditor", "en");
  expect(await screen.findByText("Financial · Assigned")).toBeTruthy();
  expect(screen.getByText("Up to Minor")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Change the limit" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Record risk" })).toBeNull();
  expect(screen.getByRole("link", { name: "Download CSV" }).getAttribute("href")).toBe(`${api}/risks/export.csv?lang=en`);
});

it("evaluates: nothing is preselected, the table gives the level, and accepting above the limit needs a reason", async () => {
  const requests = open(detail({ evaluation: null, evaluations: [], above_appetite: null }));
  fireEvent.click(await screen.findByRole("button", { name: "Valorar el riesgo" }));
  const before = within(screen.getByRole("group", { name: "Sin controles (inherente)" }));
  const after = within(screen.getByRole("group", { name: "Con los controles actuales (residual)" }));
  expect((before.getByLabelText("Impacto") as HTMLSelectElement).value).toBe("");
  fill("Impacto", "A", before); fill("Probabilidad", "B", before);
  expect(before.getByRole("status").textContent).toContain("Medio");
  expect(within(after.getByLabelText("Probabilidad")).queryByRole("option", { name: "Probable" })).toBeNull(); // never above the inherent one
  fill("Impacto", "A", after); fill("Probabilidad", "B", after);
  expect(screen.getByText(/por encima del límite aceptable de su categoría \(Leve\)/)).toBeTruthy();
  fill("Tratamiento", "accept"); fill("Aceptado por", "Marta Ruiz");
  const why = screen.getByLabelText("Motivo para aceptarlo por encima del límite") as HTMLTextAreaElement;
  expect(why.required).toBe(true);
  fireEvent.change(why, { target: { value: "Lo cubre el seguro" } });
  fill("Fecha de valoración", "2026-12-01");
  expect((screen.getByLabelText("Próxima revisión") as HTMLInputElement).max).toBe("2027-12-01");
  fill("Próxima revisión", "2027-06-01");
  press("Registrar valoración");
  expect(await (await sent(requests)).json()).toEqual({ impact: "A", likelihood: "B", residual_impact: "A", residual_likelihood: "B", treatment: "accept", limit: "B", rationale: "Lo cubre el seguro",
    accepted_by: "Marta Ruiz", evaluated_on: "2026-12-01", review_on: "2027-06-01" });
});

it("offers acceptance to admins only", async () => {
  open(detail(), "member");
  fireEvent.click(await screen.findByRole("button", { name: "Volver a valorar" }));
  expect(screen.queryByRole("option", { name: "Aceptar" })).toBeNull();
  expect(screen.getByText("Aceptar un riesgo corresponde a un administrador.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Añadir tarea" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Cerrar el riesgo" })).toBeNull();
});

it("adds a task with no measure to choose, and blocks closing while one is open", async () => {
  const task = { id: "t1", title: "Pedir garantía", detail: "", requirement_code: null, created_by: "u-ana", created_at: "2026-12-01T10:00:00Z", status: "open" as const, owner_user_id: "u-ana", starts_on: null, due_on: null, history: [] };
  const requests = open(detail({ actions: [task], open_actions: 1 }));
  fireEvent.click(await screen.findByRole("button", { name: "Añadir tarea" }));
  expect(screen.queryByLabelText("Medida")).toBeNull();
  fill("Qué hay que hacer", "Pedir aval");
  press("Guardar");
  const request = await sent(requests);
  expect(new URL(request.url).pathname).toBe(`${api}/risks/r1/actions`);
  expect(await request.json()).toEqual({ title: "Pedir aval", detail: "", owner_user_id: null, starts_on: null, due_on: null });
  expect(screen.getByText(/Queda 1 tarea abierta/)).toBeTruthy();
});

it("closes with a reason, and a closed risk only offers to reopen", async () => {
  const requests = open(detail());
  fireEvent.click(await screen.findByRole("button", { name: "Cerrar el riesgo" }));
  fill("Por qué se cierra", "Contrato terminado");
  press("Cerrar el riesgo");
  expect(await (await sent(requests)).json()).toEqual({ note: "Contrato terminado" });
  cleanup();
  open(detail({ status: "closed" }));
  expect(await screen.findByRole("button", { name: "Reabrir el riesgo" })).toBeTruthy();
  for (const name of ["Volver a valorar", "Editar", "Añadir tarea"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

it("edits without the supplier, and says what each version changed", async () => {
  const versions = [{ ...detail().versions[0]!, category: "legal" as const, recorded_at: "2026-12-02T09:00:00Z" }, detail().versions[0]!];
  const requests = open(detail({ versions, supplier_id: "s1", supplier_name: "Nube" }));
  expect(await screen.findByText(/Cambió: Categoría/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Nube" }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  press("Editar");
  expect(screen.queryByLabelText("Proveedor (opcional)")).toBeNull();
  fireEvent.click(screen.getByLabelText("Copias de prueba"));
  press("Guardar cambios");
  expect(await (await sent(requests, "PUT")).json()).toEqual({ title: "Riesgo r1", description: "", category: "financial", owner_user_id: "u-ana", control_keys: ["ctl.x"], version_id: "v1" });
});

it("links a risk's task from Mi trabajo to its detail in the plan", async () => {
  stubApi({ [`GET ${api}/my-work`]: [200, []], [`GET ${api}/my-work/corrective-actions`]: [200, [{ id: "t1", title: "Pedir aval", framework_key: null, framework_name: null, risk_id: "r1", risk_title: "Impago", requirement_code: null, due_on: null }]] });
  renderWithProviders(<MyWorkView org={org} />);
  expect((await screen.findByRole("link", { name: "Pedir aval" })).getAttribute("href")).toBe("/app/plan?org=primary&task=t1");
  expect(screen.getByText("Riesgo: Impago")).toBeTruthy();
});

it("counts what needs action from open risks and accepted analyses", () => {
  const risks = [risk("a", { review_overdue: true }), risk("b", { status: "closed", evaluation: null }), risk("c", { evaluation: { ...high, treatment: "accept" }, above_appetite: true })];
  expect(registerSummary({ risks, analyses: [{ ...analysis, review_overdue: true }] })).toEqual({ unevaluated: 0, above: 0, overdue: 2 });
  expect(registerSummary({ risks: [risk("d", { above_appetite: true, needs_decision: true })], analyses: [{ ...analysis, needs_decision: true }] }).above).toBe(2);
});
