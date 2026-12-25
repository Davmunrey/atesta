// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GovernanceView } from "@/components/governance-view";
import { MeetingView } from "@/components/meeting-view";
import { ObjectiveView } from "@/components/objective-view";
import { AttentionList, useAttention } from "@/components/readiness";
import { RecordsGlance } from "@/components/records-glance";
import type { Meeting, MeetingSummary, Objective, ObjectiveSummary, ReviewFigures } from "@/lib/api/governance";
import { governanceSummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Objectives, committees, meetings and the management review (governance spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
type Role = "owner" | "member" | "auditor";
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";
const plan = { title: "Contener antes", indicator: "Horas hasta contener", unit: "horas", source: "manual" as const, framework_key: null, direction: "at_most" as const, target: 8, due_on: "2027-06-30", owner_user_id: null, check_months: 3 };
const goal = (over: Partial<ObjectiveSummary> = {}): ObjectiveSummary => ({ id: "o1", created_at: "2026-01-01T00:00:00Z", ...plan, outcome: null, outcome_note: "", last: null, on_target: null, next_check_on: "2027-03-24", ...over });
const objective = (over: Partial<Objective> = {}): Objective => ({ ...goal(), version_id: "v1", values: [], measurements: [], versions: [{ ...plan, outcome: null, outcome_note: "", recorded_at: "2026-01-01T00:00:00Z" }], ...over });
const sitting = (over: Partial<MeetingSummary> = {}): MeetingSummary => ({ id: "m1", kind: "meeting", title: "Comité de diciembre", held_on: "2026-12-20", committee_id: null, committee_name: null, cancelled: false, approval: null, decisions: 0, open_actions: 0, ...over });
const meeting = (over: Partial<Meeting> = {}): Meeting => ({ ...sitting(), version_id: "v1", attendees: "Marta\nLuis", agenda: "", minutes: "Se revisa todo.", context_changes: "", feedback: "", improvements: "", cancelled_reason: "", decision_rows: [], figures: null,
  changes: [{ fields: ["minutes"], recorded_at: "2026-12-20T10:00:00Z" }, { fields: [], recorded_at: "2026-12-01T10:00:00Z" }], ...over });
const approval = { approver_name: "Marta Ejemplo", approved_on: "2026-12-22", recorded_at: "2026-12-22T10:00:00Z" };
const figures: ReviewFigures = {
  since: "2025-12-20", first: false, generated_at: "2026-12-22T10:00:00Z", earlier_decisions: [{ title: "Comprar copias", status: "open", due_on: "2027-01-10" }, { title: "Seguir igual", status: null, due_on: null }],
  frameworks: [{ key: "alpha", name: "Marco Alfa", total: 10, assessed: 6, implemented: 4, not_applicable: 0, overdue: 1 }], actions: { open: 3, overdue: 1, closed: 2 },
  audits: [{ title: "Accesos", finished_on: "2026-05-01", major: 1, minor: 0, observations: 2, without_action: 1 }], incidents: { recorded: 2, closed: 1, open: 1 }, risks: [],
  suppliers: { active: 5, critical: 1, unreviewed: 2, overdue: 0 },
  continuity: [{ name: "Tienda en línea", approved: false, tested_on: "2026-11-05", outcome: "with_problems" }, { name: "Nóminas", approved: true, tested_on: null, outcome: null }],
  objectives: [goal({ last: { value: 11, measured_on: "2026-12-01" }, on_target: false })],
};
const lists = (o: ObjectiveSummary[] = [], m: MeetingSummary[] = [], c: unknown[] = []) => ({ [`GET ${base}/objectives`]: [200, o], [`GET ${base}/meetings`]: [200, m], [`GET ${base}/committees`]: [200, c] }) as Record<string, [number, unknown]>;
const committee = { id: "c1", version_id: "v1", name: "Comité de seguridad", purpose: "", members: "Marta\nLuis", active: true, versions: [] };
const framework = { key: "alpha", name: "Marco Alfa", version: "1", status: "released", requirements: 3, snapshot: null };
const around: Record<string, [number, unknown]> = { [`GET ${base}/overview`]: [200, { frameworks: [framework], scans: [], evidence_count: 0, development: false }], [`GET ${base}/members`]: [200, []] };
const posted = async (requests: Request[], method = "POST") => { await waitFor(() => expect(requests.some((r) => r.method === method)).toBe(true)); return requests.find((r) => r.method === method)!; };
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("counts what is late, each objective once, and never a closed or cancelled one", () => {
  expect(governanceSummary([goal({ due_on: "2026-12-01", next_check_on: "2026-11-01" }), goal({ next_check_on: "2026-12-23" }), goal({ due_on: "2026-01-01", outcome: "dropped", on_target: false }), goal({ on_target: false }), goal({ on_target: true })],
    [sitting(), sitting({ held_on: "2026-12-24" }), sitting({ cancelled: true }), sitting({ approval })], "2026-12-24")).toEqual({ late: 1, offTarget: 1, unmeasured: 1, unapproved: 1 });
});

it("asks nothing of an organization that has recorded nothing", async () => {
  stubApi(lists());
  renderWithProviders(<GovernanceView org={org("owner")} />);
  expect(await screen.findByText("Aún no hay objetivos.")).toBeTruthy();
  expect(await screen.findByText("Aún no hay comités. Puedes registrar reuniones sin crear ninguno.")).toBeTruthy();
  expect(document.querySelector(".record-summary")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull(); // no form until it is asked for
});

it("shows a reader the records and nothing to press", async () => {
  stubApi(lists([goal({ last: { value: 6, measured_on: "2026-12-01" }, on_target: true }), goal({ id: "o2", title: "Cobertura", unit: "%", direction: "at_least", target: 90, last: { value: 45.3, measured_on: "2026-12-01" }, on_target: false })], [sitting({ kind: "management_review", committee_name: "Comité de seguridad", decisions: 2, open_actions: 1 })]));
  renderWithProviders(<GovernanceView org={org("auditor")} />);
  await screen.findByText("Cobertura");
  const table = screen.getByRole("heading", { name: "Objetivos" }).closest("section")!;
  expect(within(table).getAllByRole("row").slice(1).map((r) => r.textContent!.replaceAll("\u00a0", " "))).toEqual([
    "Contener antesHoras hasta contener6 horas1 dic 2026Como máximo 8 horas30 jun 2027En la meta", "CoberturaHoras hasta contener45,3 %1 dic 2026Al menos 90 %30 jun 2027Fuera de la meta"]);
  expect(screen.getByRole("link", { name: "Comité de diciembre" }).getAttribute("href")).toBe("/app/meeting?org=primary&id=m1");
  expect(screen.getByText("Revisión por la dirección · Comité de seguridad")).toBeTruthy();
  expect(screen.getByText("1 acción abierta")).toBeTruthy();
  expect(document.querySelector(".record-summary")!.textContent).toBe("Requiere acción 1 objetivo fuera de la meta y 1 reunión sin acta aprobada.");
  expect(actions()).toEqual([]);
  expect(screen.queryByText("Comités")).toBeNull();
});

it("sets an objective people measure", async () => {
  const requests = stubApi({ ...lists(), ...around, [`POST ${base}/objectives`]: [201, objective()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Fijar un objetivo" }));
  type("Qué quieres conseguir", "Contener antes"); type("Indicador", "Horas"); type("La meta es", "at_most"); type("Meta", "7.5"); type("Unidad", "horas"); type("Fecha", "2027-06-30"); type("Se mide", "3");
  fireEvent.click(screen.getByRole("button", { name: "Guardar objetivo" }));
  expect(await (await posted(requests)).json()).toEqual({ title: "Contener antes", indicator: "Horas", unit: "horas", source: "manual", framework_key: null, direction: "at_most", target: 7.5, due_on: "2027-06-30", owner_user_id: null, check_months: 3 });
});

it("sets an objective Atesta reads, asking only for the framework and the share", async () => {
  const requests = stubApi({ ...lists(), ...around, [`POST ${base}/objectives`]: [201, objective()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Fijar un objetivo" }));
  type("Cómo se mide", "implemented");
  expect(screen.queryByLabelText("Indicador")).toBeNull();
  await screen.findByRole("option", { name: "Marco Alfa" });
  type("Qué quieres conseguir", "Llegar"); type("Marco", "alpha"); type("Meta (%)", "90"); type("Fecha", "2027-06-30");
  fireEvent.click(screen.getByRole("button", { name: "Guardar objetivo" }));
  expect(await (await posted(requests)).json()).toEqual({ title: "Llegar", indicator: "Medidas implantadas, Marco Alfa", unit: "%", source: "implemented", framework_key: "alpha", direction: "at_least", target: 90, due_on: "2027-06-30", owner_user_id: null, check_months: null });
});

it("draws the values of an objective, takes a new one and says how it changed", async () => {
  const values = [{ value: 12, measured_on: "2026-09-01" }, { value: 11, measured_on: "2026-12-01" }];
  const versions = [{ ...plan, outcome: null, outcome_note: "", recorded_at: "2026-02-01T00:00:00Z" }, { ...plan, target: 10, outcome: null, outcome_note: "", recorded_at: "2026-01-01T00:00:00Z" }];
  const requests = stubApi({ ...around, [`GET ${base}/objectives/o1`]: [200, objective({ values, versions, measurements: [{ ...values[1]!, note: "Dos incidentes", recorded_at: "2026-12-01T00:00:00Z" }] })], [`POST ${base}/objectives/o1/measurements`]: [201, objective()] });
  renderWithProviders(<ObjectiveView org={org("member")} objectiveId="o1" />);
  expect(await screen.findByRole("img", { name: /^Horas hasta contener \(horas\)\. 1 sept 2026 – 1 dic 2026: 11$/ })).toBeTruthy();
  expect(screen.getByText("Dos incidentes")).toBeTruthy();
  expect(screen.getByText("Cambió: Meta")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Cerrar|Cambiar/ })).toBeNull(); // an admin's
  fireEvent.click(screen.getByRole("button", { name: "Anotar valor" }));
  type("Valor (horas)", "6");
  const form = screen.getByRole("form", { name: "Anotar valor" });
  fireEvent.submit(form); fireEvent.submit(form); // a double click
  expect(await (await posted(requests)).json()).toEqual({ value: 6, measured_on: "2026-12-24", note: "" });
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("closes an objective with what happened, in English too", async () => {
  const requests = stubApi({ ...around, [`GET ${base}/objectives/o1`]: [200, objective()], [`POST ${base}/objectives/o1/close`]: [201, objective()] });
  renderWithProviders(<ObjectiveView org={org("owner")} objectiveId="o1" />, "en");
  fireEvent.click(await screen.findByRole("button", { name: "Close the objective" }));
  type("Outcome", "not_achieved"); type("What happened", "Late.");
  fireEvent.click(screen.getByRole("button", { name: "Close the objective" }));
  expect(await (await posted(requests)).json()).toEqual({ outcome: "not_achieved", note: "Late." });
});

it("prepares a review with its title, its date and the committee's people", async () => {
  const requests = stubApi({ ...lists([], [], [committee]), [`POST ${base}/meetings`]: [201, meeting()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Preparar revisión por la dirección" }));
  type("Fecha", "2027-01-15");
  await screen.findByRole("option", { name: "Comité de seguridad" });
  type("Comité", "c1");
  fireEvent.click(screen.getByRole("button", { name: "Crear" }));
  expect(await (await posted(requests)).json()).toMatchObject({ kind: "management_review", title: "Revisión por la dirección 2026", held_on: "2027-01-15", committee_id: "c1", attendees: "Marta\nLuis" });
});

it("keeps what was typed when someone else saved first, and never saves over them", async () => {
  const requests = stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [[200, meeting()], [200, meeting({ version_id: "v2", minutes: "Lo de Ana." })]], [`PUT ${base}/meetings/m1`]: [409, { detail: { code: "compliance.meeting_changed" } }] });
  renderWithProviders(<MeetingView org={org("member")} meetingId="m1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Editar el acta" }));
  for (const field of ["Motivo de la cancelación", "Título", "Fecha"]) expect(screen.queryByLabelText(field)).toBeNull(); // an admin's
  type("Qué se trató", "Lo mío.");
  await waitFor(() => expect((screen.getByRole("button", { name: "Guardar acta" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Guardar acta" }));
  expect(await screen.findByText(/Otra persona guardó cambios mientras escribías/)).toBeTruthy();
  expect((screen.getByLabelText("Qué se trató") as HTMLTextAreaElement).value).toBe("Lo mío.");
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ version_id: "v1", title: "Comité de diciembre", held_on: "2026-12-20", attendees: "Marta\nLuis", minutes: "Lo mío." });
  await waitFor(() => expect(requests.filter((r) => r.url.endsWith("/meetings/m1") && r.method === "GET").length).toBe(2));
  fireEvent.click(screen.getByRole("button", { name: "Guardar acta" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "PUT").length).toBe(2));
  expect(await requests.filter((r) => r.method === "PUT")[1]!.json()).toMatchObject({ version_id: "v1" }); // still the one that was read
});

it("records decisions, turns one into work and approves the minutes", async () => {
  const row = { id: "d1", title: "Comprar copias", detail: "", recorded_at: "2026-12-20T10:00:00Z", withdrawn_at: null, action: null };
  const requests = stubApi({ ...lists(), ...around, [`GET ${base}/frameworks/alpha/register`]: [200, { items: [] }], [`GET ${base}/meetings/m1`]: [200, meeting({ decision_rows: [row] })],
    [`POST ${base}/meetings/m1/decisions/d1/action`]: [201, meeting()], [`POST ${base}/meetings/m1/approve`]: [201, meeting({ approval })] });
  renderWithProviders(<MeetingView org={org("owner")} meetingId="m1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Abrir acción correctora «Comprar copias»" }));
  type(await screen.findByLabelText("Marco donde se corrige").then(() => "Marco donde se corrige"), "alpha"); type("Fecha límite", "2027-02-01");
  fireEvent.click(screen.getByRole("button", { name: "Abrir acción correctora" }));
  expect(await (await posted(requests)).json()).toEqual({ framework_key: "alpha", requirement_code: null, owner_user_id: null, starts_on: null, due_on: "2027-02-01" });
  type("Quién la aprueba", "Marta Ejemplo");
  fireEvent.click(screen.getByRole("button", { name: "Aprobar el acta" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/approve"))).toBe(true));
  expect(await requests.find((r) => r.url.endsWith("/approve"))!.json()).toEqual({ version_id: "v1", decision_ids: ["d1"], approver_name: "Marta Ejemplo", approved_on: "2026-12-24", next_on: null });
});

it("does not say twice that a meeting is a management review", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ kind: "management_review", title: "Revisión por la dirección 2026", committee_name: "Comité" })] });
  renderWithProviders(<MeetingView org={org("auditor")} meetingId="m1" />);
  expect(await screen.findByText("Comité · 20 dic 2026")).toBeTruthy();
});

it("says what is missing before an approval instead of offering it", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ minutes: "" })] });
  renderWithProviders(<MeetingView org={org("owner")} meetingId="m1" />);
  expect(await screen.findByText("Antes escribe los asistentes y qué se trató.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Aprobar el acta" })).toBeNull();
});

it("shows an auditor an approved review with the figures it kept", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ kind: "management_review", approval, figures: { ...figures, objectives: [...figures.objectives, goal({ id: "o2", title: "Formar", outcome: "not_achieved" })] }, decision_rows: [{ id: "d1", title: "x", detail: "", recorded_at: "2026-12-20T10:00:00Z", withdrawn_at: "2026-12-20T23:30:00Z", action: null }], improvements: "Avisar antes." })] });
  renderWithProviders(<MeetingView org={org("auditor")} meetingId="m1" />);
  const panel = (await screen.findByRole("heading", { name: "Lo que dicen los registros" })).closest("section")!;
  expect(panel.textContent).toContain("Desde la revisión anterior, el 20 dic 2025. Cifras fijadas al aprobar el acta, el 22 dic 2026");
  for (const text of ["Comprar copias Abierta para el 10 ene 2027", "Seguir igual Sin acción correctora", "3 abiertas (1 vencida) y 2 cerradas en el periodo", "2 registrados y 1 cerrado en el periodo; 1 abierto hoy", "5 en uso, 1 crítico; 2 sin revisar y 0 con la revisión vencida", "No hay riesgos registrados.", "6 de 10"]) expect(panel.textContent).toContain(text);
  expect(within(panel).getByText("Tienda en línea").closest("li")!.textContent).toBe("Tienda en línea: plan sin aprobar · probado el 5 nov 2026: Funcionó con problemas");
  expect(within(panel).getByText("Nóminas").closest("li")!.textContent).toBe("Nóminas: plan aprobado · sin probar");
  expect(within(panel).queryByText("Fuera de la meta")).toBeNull(); // kept figures carry no state of today
  expect(within(panel).getByText("Formar").closest("tr")!.textContent).toContain("No alcanzado"); // but they say how it ended
  expect(screen.getByText("Retirada el 21 dic 2026")).toBeTruthy(); // the day in Spain
  expect(screen.getByText("Avisar antes.")).toBeTruthy();
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Imprimir o guardar en PDF", "Ver las cifras"]); // the second one, on phones only
  expect(document.querySelector(".page-description")!.textContent).toBe("Revisión por la dirección · 20 dic 2026");
});

it("joins the home's records only once it is used", async () => {
  const quiet = { [`GET ${base}/policies`]: [200, []], [`GET ${base}/access-reviews`]: [200, []], [`GET ${base}/training-campaigns`]: [200, []], [`GET ${base}/incidents`]: [200, []], [`GET ${base}/suppliers`]: [200, []], [`GET ${base}/internal-audits`]: [200, []] } as Record<string, [number, unknown]>;
  stubApi({ ...quiet, ...lists() });
  renderWithProviders(<RecordsGlance org={org("owner")} />);
  await screen.findByText("Aún no hay auditorías planificadas.");
  expect(screen.queryByText("Gobierno")).toBeNull();
  cleanup();
  stubApi({ ...quiet, ...lists([], [sitting({ approval })]) }); // meetings alone are enough
  renderWithProviders(<RecordsGlance org={org("owner")} />);
  expect((await screen.findByRole("link", { name: "Gobierno" })).closest("tr")!.textContent).toBe("GobiernoNada pendienteLos objetivos están en plazo y las actas, aprobadas.");
});

it("links what falls due to its page", async () => {
  const item = { item_id: null, due_at: null, clock: null, overdue: true, due_on: "2026-12-01" };
  stubApi({ [`GET ${base}/routines/due`]: [200, [{ ...item, id: "o1", kind: "objective", title: "A" }, { ...item, id: "o1", kind: "objective_check", title: "A" }, { ...item, id: "m1", kind: "meeting", title: "B" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Celebrar «B»/ })).getAttribute("href")).toBe("/app/meeting?org=primary&id=m1");
  expect(screen.getByRole("link", { name: /Anotar el valor del objetivo «A»/ }).getAttribute("href")).toBe("/app/objective?org=primary&id=o1");
  expect(screen.getByRole("link", { name: /Cerrar o ampliar el objetivo «A»/ })).toBeTruthy();
});
