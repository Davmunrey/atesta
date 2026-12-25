// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ContinuityServiceView } from "@/components/continuity-service-view";
import { ContinuityView } from "@/components/continuity-view";
import { inUnit } from "@/components/duration";
import { AttentionList, useAttention } from "@/components/readiness";
import type { Continuity, ContinuitySummary, ContinuityTest } from "@/lib/api/continuity";
import { continuitySummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Business continuity (business-continuity spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/continuity";
const plan = { name: "Tienda", purpose: "Vender", impact_4h: "low", impact_1d: "moderate", impact_3d: "severe", impact_1w: "severe", tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 90,
  depends_on: "Base de datos", leader: "Marta", plan: "Restaurar la copia.", plan_url: null, review_months: 12, test_months: 6, ended_on: null } as const;
const approval = { id: "p1", version_id: "v2", approver_name: "Dirección", approved_on: "2026-06-01", recorded_at: "2026-06-01T00:00:00Z" };
const test = (over: Partial<ContinuityTest> = {}): ContinuityTest => ({ id: "t1", tested_on: "2026-11-05", kind: "restore", scenario: "Copia del lunes", outcome: "with_problems", recovery_minutes: 600, data_loss_minutes: 60,
  improvements: "Automatizar el arranque", rto_minutes: 480, rpo_minutes: 90, recorded_at: "2026-11-05T00:00:00Z", ...over });
const summary = (over: Partial<ContinuitySummary> = {}): ContinuitySummary => ({ id: "s1", version_id: "v2", created_at: "2026-01-01T00:00:00Z", ...plan, approval, next_review_on: "2027-06-01", last_test: test({ outcome: "worked", improvements: "" }), next_test_on: "2027-05-05", ...over });
const detail = (over: Partial<Continuity> = {}): Continuity => ({ ...summary(), tests: [test()], approvals: [approval],
  versions: [{ ...plan, id: "v2", recorded_at: "2026-02-01T00:00:00Z" }, { ...plan, id: "v1", rto_minutes: 240, plan: "Otro", recorded_at: "2026-01-01T00:00:00Z" }], ...over });
const unapproved = { approval: null, next_review_on: null, last_test: null, next_test_on: null };

it("shows minutes in the largest unit that holds them exactly", () => {
  expect([0, 90, 480, 1440, 1500].map((m) => Object.values(inUnit(m)).join(" "))).toEqual(["0 minute", "90 minute", "8 hour", "1 day", "25 hour"]);
});

it("counts what each active service needs, and never asks to test a plan nobody approved", () => {
  expect(continuitySummary([summary(), summary(unapproved), summary({ last_test: null, next_test_on: null }), summary({ next_review_on: "2026-12-01", next_test_on: "2026-12-01" }), summary({ ...unapproved, ended_on: "2026-01-01" })], "2026-12-24"))
    .toEqual({ active: 4, unapproved: 1, reviews: 1, untested: 1, tests: 1, failed: 0, problems: 0 });
});

it("never calls a service up to date when its last test failed or had problems", async () => {
  const list = [summary({ last_test: test({ outcome: "failed" }) }), summary({ id: "s2", name: "Correo", last_test: test() }), summary({ id: "s3", name: "Fax", last_test: test({ outcome: "failed" }), ended_on: "2026-01-01" })];
  expect(continuitySummary(list, "2026-12-24")).toMatchObject({ active: 2, failed: 1, problems: 1 });
  stubApi({ [`GET ${base}`]: [200, list] });
  renderWithProviders(<ContinuityView org={org("auditor")} />);
  const lead = (await screen.findByText(/última prueba fallida/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Requiere acción 1 servicio con la última prueba fallida y 1 servicio con problemas en la última prueba.");
  const table = screen.getByRole("region", { name: "Servicios" });
  for (const text of ["La última prueba falló", "La última prueba tuvo problemas"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(within(table).queryByText("Al día")).toBeNull();
});

it("leads the list with what needs action and gives each service its state", async () => {
  stubApi({ [`GET ${base}`]: [200, [summary(), summary({ id: "s2", name: "Correo", ...unapproved }), summary({ id: "s3", name: "ERP", next_test_on: "2026-12-01" }), summary({ id: "s4", name: "Fax", ended_on: "2026-01-01" })]] });
  renderWithProviders(<ContinuityView org={org("auditor")} />);
  const lead = (await screen.findByText(/sin aprobar y/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Requiere acción 1 servicio sin aprobar y 1 prueba vencida.");
  const table = screen.getByRole("region", { name: "Servicios" });
  expect(within(table).getByRole("link", { name: "Tienda" }).getAttribute("href")).toBe("/app/continuity-service?org=primary&id=s1");
  for (const text of ["Al día", "Sin aprobar", "Prueba vencida el 1 dic 2026", "De baja desde el 1 ene 2026"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(within(table).getAllByText("8 horas")).toHaveLength(4);
  expect(actions()).toEqual([]); // an auditor only reads
});

function fill(values: Record<string, string>) {
  for (const [label, value] of Object.entries(values)) fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
const answers = { Servicio: "Tienda", "Para qué sirve": "Vender", "A las 4 horas": "low", "Al cabo de 1 día": "low", "A los 3 días": "moderate", "Tras 1 semana": "severe",
  "Interrupción máxima tolerada": "24", "Tiempo de recuperación objetivo": "30", "Pérdida de datos máxima": "15", "Qué se hace si se detiene": "Restaurar", "Quién dirige el plan": "Marta" };

it("explains an incoherent analysis before sending it, and records it in minutes", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`POST ${base}`]: [201, detail()] });
  renderWithProviders(<ContinuityView org={org("member")} />);
  await screen.findByText("Aún no hay servicios registrados.");
  fireEvent.click(screen.getByRole("button", { name: "Registrar un servicio" }));
  fill(answers);
  const save = screen.getByRole("button", { name: "Registrar servicio" });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toBe("El tiempo de recuperación objetivo no puede superar la interrupción máxima tolerada.");
  fill({ "Tiempo de recuperación objetivo": "8", "A los 3 días": "none" });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toBe("El impacto no puede bajar según pasa el tiempo. Revisa los cuatro valores.");
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fill({ "A los 3 días": "moderate" });
  fireEvent.change(screen.getByLabelText("Pérdida de datos máxima: unidad"), { target: { value: "minute" } });
  fireEvent.click(save);
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ name: "Tienda", purpose: "Vender", impact_4h: "low", impact_1d: "low", impact_3d: "moderate", impact_1w: "severe",
    tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 15, depends_on: "", leader: "Marta", plan: "Restaurar", plan_url: null, review_months: 12, test_months: 12, ended_on: null });
});

it("shows an auditor the analysis, the approval and each test against its objectives, with nothing to press", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<ContinuityServiceView org={org("auditor")} serviceId="s1" />);
  expect(await screen.findByText(/^Aprobado por Dirección el 1 jun 2026/)).toBeTruthy();
  expect(screen.getByText("Tiempo de recuperación: 10 horas (objetivo: 8 horas)").textContent).toBe("Tiempo de recuperación: 10 horas (objetivo: 8 horas) Fuera del objetivo");
  expect(screen.getByText("Pérdida de datos: 60 minutos (objetivo: 90 minutos)").textContent).toBe("Pérdida de datos: 60 minutos (objetivo: 90 minutos) Dentro del objetivo");
  expect(screen.getByText("Cambió: Tiempo de recuperación objetivo y Qué se hace si se detiene")).toBeTruthy();
  expect(actions()).toEqual([]);
});

it("approves the version on screen, and only an admin may", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail({ ...unapproved, tests: [] })], [`POST ${base}/s1/approvals`]: [201, detail()] });
  const { unmount } = renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
  expect(await screen.findByText("El análisis o el plan ha cambiado desde la última aprobación.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Registrar aprobación" })).toBeNull();
  unmount();
  renderWithProviders(<ContinuityServiceView org={org("owner")} serviceId="s1" />);
  fireEvent.change(await screen.findByLabelText("Quién lo aprueba"), { target: { value: "Dirección" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar aprobación" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ version_id: "v2", approver_name: "Dirección", approved_on: "2026-12-24" });
});

it("asks for the times measured unless it was a desk exercise, in English too", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`POST ${base}/s1/tests`]: [201, detail()] });
  renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />, "en");
  fireEvent.click(await screen.findByRole("button", { name: "Record a test" }));
  expect((await screen.findByLabelText("Recovery time measured") as HTMLInputElement).required).toBe(true);
  fill({ "Kind of test": "desk", Outcome: "failed", "What was tested": "Phone tree" });
  expect((screen.getByLabelText("Recovery time measured (optional)") as HTMLInputElement).required).toBe(false);
  expect((screen.getByLabelText("What has to improve") as HTMLTextAreaElement).required).toBe(true);
  fill({ "What has to improve": "Update numbers" });
  fireEvent.click(screen.getByRole("button", { name: "Record test" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ tested_on: "2026-12-24", kind: "desk", outcome: "failed", scenario: "Phone tree", improvements: "Update numbers", recovery_minutes: null, data_loss_minutes: null });
});

it("takes today's date in Spain just after midnight, when the UTC day is still yesterday", async () => {
  vi.setSystemTime(new Date("2026-12-24T23:30:00Z"));
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Registrar una prueba" }));
  const date = await screen.findByLabelText("Fecha de la prueba") as HTMLInputElement;
  expect([date.value, date.max]).toEqual(["2026-12-25", "2026-12-25"]);
});

it("saves against the version the form was opened on, and says so when someone else changed it", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`PUT ${base}/s1`]: [409, { detail: { code: "compliance.continuity_changed" } }] });
  renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Cambiar" }));
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  expect(await screen.findByText(/Alguien ha cambiado este servicio mientras lo tenías abierto/)).toBeTruthy();
  expect((await requests.find((r) => r.method === "PUT")!.json()).version_id).toBe("v2");
});

it("puts what a service needs in the task list, linked to it", async () => {
  const item = { id: "s1", item_id: null, due_at: null, clock: null, title: "Tienda", overdue: false, due_on: null };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, kind: "continuity_untested" }, { ...item, kind: "continuity_review", overdue: true, due_on: "2026-12-01" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Hacer la primera prueba de continuidad de «Tienda»/ })).getAttribute("href")).toBe("/app/continuity-service?org=primary&id=s1");
  expect(screen.getByText("Revisar la continuidad de «Tienda» antes del 1 de diciembre de 2026")).toBeTruthy();
});
