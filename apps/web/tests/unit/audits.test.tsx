// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuditView } from "@/components/audit-view";
import { AuditsView } from "@/components/audits-view";
import { AttentionList, useAttention } from "@/components/readiness";
import type { Audit, AuditFinding, AuditSummary } from "@/lib/api/audits";
import { auditSummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Internal audits (internal-audits spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/internal-audits";
const plan = { title: "Accesos", scope: "Altas y bajas", criteria: "Política de accesos", frameworks: ["alpha"], auditor: "Marta", planned_on: "2027-01-10", cancelled_reason: "" };
const report = { finished_on: "2026-12-20", auditor: "Marta Ejemplo", independence: "Es externa.", conclusion: "Las bajas llegan tarde.", report_url: null, recorded_at: "2026-12-20T00:00:00Z" };
const summary = (over: Partial<AuditSummary> = {}): AuditSummary => ({ id: "a1", version_id: "v2", created_at: "2026-01-01T00:00:00Z", ...plan, report: null, major: 0, minor: 0, observations: 0, without_action: 0, ...over });
const finding = (over: Partial<AuditFinding> = {}): AuditFinding => ({ id: "f1", kind: "major", title: "Cuentas sin baja", detail: "Tres cuentas activas.", recorded_at: "2026-12-01T00:00:00Z", withdrawn_at: null, action: null, ...over });
const detail = (over: Partial<Audit> = {}): Audit => ({
  ...summary({ major: 1, without_action: 1 }), findings: [finding()],
  versions: [{ ...plan, recorded_at: "2026-02-01T00:00:00Z" }, { ...plan, planned_on: "2026-11-01", frameworks: [], recorded_at: "2026-01-01T00:00:00Z" }], ...over,
});
const framework = (key: string, name: string) => ({ key, name, version: "1", status: "released", requirements: 3, snapshot: null });
const overview = { "GET /api/v1/orgs/primary/overview": [200, { frameworks: [framework("alpha", "Marco Alfa"), framework("beta", "Marco Beta")], scans: [], evidence_count: 0, development: false }] as [number, unknown] };

it("counts what is still to be done, and nonconformities only once their audit is concluded", () => {
  expect(auditSummary([summary({ without_action: 2 }), summary({ planned_on: "2026-12-01" }), summary({ planned_on: "2026-01-01", cancelled_reason: "x" }), summary({ report, without_action: 3 })], "2026-12-24"))
    .toEqual({ planned: 2, overdue: 1, unanswered: 3 });
});

it("leads the programme with what needs action and lists each audit with its state", async () => {
  stubApi({ ...overview, [`GET ${base}`]: [200, [summary({ auditor: "" }), summary({ id: "a2", title: "Copias", planned_on: "2026-12-01" }), summary({ id: "a3", title: "Red", report, major: 1, observations: 2, without_action: 1 }), summary({ id: "a4", title: "Web", cancelled_reason: "No procede" })]] });
  renderWithProviders(<AuditsView org={org("member")} />);
  const lead = (await screen.findByText(/pasada de fecha y/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Requiere acción 1 auditoría pasada de fecha y 1 no conformidad sin acción correctora.");
  const table = screen.getByRole("region", { name: "Programa de auditorías" });
  expect(within(table).getByRole("link", { name: "Accesos" }).getAttribute("href")).toBe("/app/audit?org=primary&id=a1");
  for (const text of ["Por decidir", "Prevista para el 10 ene 2027", "Prevista para el 1 dic 2026, sin terminar", "Terminada el 20 dic 2026", "Cancelada", "1 mayor, 0 menores y 2 observaciones"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Planificar auditoría" })).toBeNull(); // only an admin plans
});

it("plans an audit for the frameworks ticked", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}`]: [200, []], [`POST ${base}`]: [201, detail()] });
  renderWithProviders(<AuditsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Planificar una auditoría" }));
  fireEvent.click(await screen.findByLabelText("Marco Beta"));
  fireEvent.change(screen.getByLabelText("Nombre de la auditoría"), { target: { value: "Copias" } });
  fireEvent.change(screen.getByLabelText("Fecha prevista"), { target: { value: "2027-03-01" } });
  fireEvent.change(screen.getByLabelText("Qué se audita"), { target: { value: "ERP" } });
  fireEvent.change(screen.getByLabelText("Contra qué se audita"), { target: { value: "Política" } });
  fireEvent.click(screen.getByRole("button", { name: "Planificar auditoría" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ title: "Copias", scope: "ERP", criteria: "Política", auditor: "", planned_on: "2027-03-01", frameworks: ["beta"], cancelled_reason: "" });
});

it("keeps a framework the plan no longer grants when the plan changes", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ frameworks: ["gone", "alpha"] })], [`PUT ${base}/a1`]: [200, detail()] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Cambiar el plan" }));
  await screen.findByLabelText("Marco Alfa");
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(requests.some((r) => r.method === "PUT")).toBe(true));
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ frameworks: ["gone", "alpha"], version_id: "v2" });
});

it("shows an auditor a concluded audit, with nothing to press", async () => {
  const action = { id: "x", framework_key: "alpha", status: "open" as const, owner_user_id: null, due_on: "2026-12-01" };
  stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ report, findings: [finding({ action }), finding({ id: "f2", title: "Otro", withdrawn_at: "2026-12-02T00:00:00Z" })] })] });
  renderWithProviders(<AuditView org={org("auditor")} auditId="a1" />);
  expect(await screen.findByText("Las bajas llegan tarde.")).toBeTruthy();
  expect(screen.getByText("Es externa.")).toBeTruthy();
  const link = screen.getByRole("link", { name: "Acción correctora" });
  expect(link.getAttribute("href")).toBe("/app/framework?org=primary&framework=alpha#corrective-actions");
  await waitFor(() => expect(link.closest("p")!.textContent).toBe("Acción correctora en Marco Alfa Vencida"));
  expect(screen.getByText("Retirado el 2 dic 2026")).toBeTruthy();
  expect(screen.getByText("Cambió: Marcos que cubre y Fecha prevista")).toBeTruthy();
  expect(actions()).toEqual([]);
});

it("lets a contributor record and withdraw findings, but not conclude or open actions", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail()], [`POST ${base}/a1/findings/f1/withdraw`]: [200, detail()] });
  renderWithProviders(<AuditView org={org("member")} auditId="a1" />);
  expect(await screen.findByRole("button", { name: "Anotar un hallazgo" })).toBeTruthy();
  for (const name of [/Abrir acción/, "Terminar la auditoría", "Cambiar el plan"]) expect(screen.queryByRole("button", { name })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retirar «Cuentas sin baja»" }));
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Retirar" })).getByRole("button", { name: "Retirar" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
});

it("opens a corrective action after the conclusion, in the audit's own framework", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ report })], "GET /api/v1/orgs/primary/members": [200, []],
    "GET /api/v1/orgs/primary/frameworks/alpha/register": [200, { items: [{ code: "op.acc.1" }] }], [`POST ${base}/a1/findings/f1/action`]: [201, detail({ report })] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Abrir acción correctora «Cuentas sin baja»" }));
  expect((await screen.findByLabelText("Marco donde se corrige") as HTMLSelectElement).value).toBe("alpha");
  await screen.findByRole("option", { name: "op.acc.1" });
  fireEvent.change(screen.getByLabelText("Medida"), { target: { value: "op.acc.1" } });
  fireEvent.change(screen.getByLabelText("Fecha límite"), { target: { value: "2027-02-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Abrir acción correctora" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ framework_key: "alpha", requirement_code: "op.acc.1", owner_user_id: null, starts_on: null, due_on: "2027-02-01" });
});

it("concludes an audit, in English too", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail()], [`POST ${base}/a1/conclude`]: [201, detail({ report })] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />, "en");
  fireEvent.click(await screen.findByRole("button", { name: "Finish the audit" }));
  const form = within(screen.getByRole("dialog"));
  expect((await screen.findByLabelText("Who audited") as HTMLInputElement).value).toBe("Marta");
  fireEvent.change(screen.getByLabelText("Why they are independent of what they audited"), { target: { value: "External." } });
  fireEvent.change(screen.getByLabelText("Conclusion"), { target: { value: "Late leavers." } });
  fireEvent.click(form.getByRole("button", { name: "Finish the audit" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ finished_on: "2026-12-24", auditor: "Marta", independence: "External.", conclusion: "Late leavers.", report_url: null });
});

it("puts late audits and unanswered findings in the task list, linked to the audit", async () => {
  const item = { id: "a1", due_at: null, clock: null };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, kind: "internal_audit", item_id: null, title: "Accesos", overdue: true, due_on: "2026-12-01" },
    { ...item, kind: "audit_finding", item_id: "f1", title: "Cuentas sin baja", overdue: false, due_on: null }, { ...item, kind: "audit_finding", item_id: "f2", title: "Otro", overdue: false, due_on: null }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Terminar la auditoría interna «Accesos», prevista para el 1 de diciembre de 2026/ })).getAttribute("href")).toBe("/app/audit?org=primary&id=a1");
  expect(screen.getByText("Abrir la acción correctora del hallazgo «Cuentas sin baja»")).toBeTruthy();
  expect(screen.getByText("Abrir la acción correctora del hallazgo «Otro»")).toBeTruthy();
});
