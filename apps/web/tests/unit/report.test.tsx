// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportView } from "@/components/report-view";
import { downloaded, renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const zero = { measures_assessed: 0, assessments_reviewed: 0, evidence_by_people: 0, evidence_by_tools: 0, policies_approved: 0, access_reviews_closed: 0,
  trainings_closed: 0, incidents_recorded: 0, incidents_closed: 0, deadlines_met: 0, suppliers_reviewed: 0, audits_concluded: 0, continuity_tests: 0, minutes_approved: 0, privacy_requests_received: 0, privacy_requests_answered: 0, processing_registers_confirmed: 0, people_joined: 0 };
const EARLIER = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"];
const at = (implemented: number[]) => [...EARLIER, "2026-11"].map((month, i) => ({ month, assessed: implemented[i]! * 2, implemented: implemented[i]!, unevidenced: Math.min(3, implemented[i]!) }));
const report = (done: Partial<typeof zero>, before: Partial<typeof zero> = {}) => ({
  month: "2026-11", joined_month: "2024-03", not_started: [], starts: "2026-10-31T23:00:00Z", ends: "2026-11-30T23:00:00Z", generated_at: "2026-11-23T12:00:00Z",
  statement: "Not a certification", status_is_current: true, done: { ...zero, ...done },
  history: EARLIER.map((month) => ({ month, done: { ...zero, ...(month === "2026-10" ? before : {}) } })),
  frameworks: [{ key: "ens", name: "ENS", total: 73, assessed: 60, implemented: 50, partial: 6, not_implemented: 6, not_applicable: 4, to_confirm: 0,
    has_axes: true, scope_defined: true, review_on: "2026-11-20", overdue: 2, unowned_open: 0, open_by_owner: {}, last_assessed_at: null, months: at([0, 0, 5, 9, 26, 24]) }],
  actions: null, register_risks: null, risks: [], objectives: [],
  work_overdue: 0,
  due: [{ kind: "policy_unapproved", id: "p", title: "Política de uso aceptable", due_on: null, overdue: false, due_at: null, clock: null }],
});

it("shows what was done beside the month before, where measures stood and what falls due", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 40, policies_approved: 2 }, { measures_assessed: 12, incidents_closed: 1 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  const done = await screen.findByRole("region", { name: "Hecho en noviembre de 2026" });
  expect(within(done).getByText("Medidas evaluadas").parentElement!.textContent).toBe("Medidas evaluadas4012 el mes anterior");
  expect(within(done).getByText("Incidentes cerrados").parentElement!.textContent).toBe("Incidentes cerrados01 el mes anterior"); // it moved: down to none
  expect(within(done).queryByText("Formaciones cerradas")).toBeNull(); // nothing in either month
  expect(screen.getByText("48 de 73")).toBeTruthy(); // the month's own figures, not today's 60
  expect(screen.getByText("2 menos que el mes anterior")).toBeTruthy();
  const trend = within(screen.getByRole("heading", { name: "Evolución en seis meses" }).closest("section")!);
  expect(trend.getAllByRole("row").map((r) => r.textContent)).toEqual(["MesActividad registradaImplantadas, ENS", "jun 2600", "jul 2600", "ago 2605", "sept 2609", "oct 261326", "nov 264224"]);
  expect(screen.getByText("Registrar la aprobación de la política «Política de uso aceptable»")).toBeTruthy();
});

const said = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling!;

it("opens with where we stand, what got worse and what needs a decision, each with its page", async () => {
  const item = (kind: string, over: object = {}) => ({ kind, id: kind, title: "t", due_on: null, overdue: false, due_at: null, clock: null, ...over });
  const risk = (over: object) => ({ id: "r", title: "ERP", method_name: "Método", accepted_on: null, review_on: null, overdue: false, incomplete: 0, levels: [], ...over });
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ incidents_recorded: 3 }, { incidents_recorded: 1 }), work_overdue: 2, risks: [risk({}), risk({ id: "r2", incomplete: 2 })],
    due: [item("policy_unapproved"), item("policy_review", { due_on: "2026-11-10", overdue: true }), item("supplier_review", { due_on: "2026-10-31", overdue: true }), item("supplier_document", { due_on: "2026-11-30" }),
      item("incident_clock", { due_at: "2026-10-31T23:30:00Z", overdue: true, clock: { es: "a", en: "b", framework: "c" } }), // in Spain it is already November
      item("meeting", { due_on: "2026-11-02", overdue: true }), item("meeting", { id: "m2", due_on: "2026-12-02" })] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(said("Dónde estamos").textContent).toBe("ENS: 24 de 73 medidas implantadas, 2 menos que el mes anterior. 3 de ellas no tienen evidencia.");
  expect([...said("Qué ha empeorado").querySelectorAll("li")].map((li) => li.textContent)).toEqual(["2 medidas implantadas menos en ENS", "Más incidentes: 3, frente a 1", "5 asuntos vencieron en el mes, sin resolver"]);
  expect(said("Qué hay que decidir").textContent).toBe("Hoy falta aprobar 1 política, aprobar 1 acta y aceptar 1 análisis de riesgos.");
  expect(within(said("Qué hay que decidir") as HTMLElement).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/app/policies?org=primary", "/app/governance?org=primary", "/app/risk-analyses?org=primary"]);
});

it("says there is nothing to decide, or no framework, instead of leaving a gap", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), frameworks: [], due: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(said("Dónde estamos").textContent).toBe("Ningún marco en curso. Elige con cuál empezar.");
  expect(said("Qué ha empeorado").textContent).toMatch(/^Nada:/);
  expect(said("Qué hay que decidir").textContent).toBe("Nada pendiente de aprobar o aceptar.");
});

it("tells a company that has just started what it chose, and offers no month before it joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), joined_month: "2026-10", frameworks: [], due: [], not_started: [{ key: "ens", name: "ENS" }, { key: "nis2", name: "NIS2" }] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(said("Dónde estamos").textContent).toBe("Elegidos, sin alcance ni medidas evaluadas: ENS y NIS2. Empieza por ENS.");
  expect(said("Dónde estamos").querySelector("a")!.getAttribute("href")).toBe("/app/framework?org=primary&framework=ens");
  expect(screen.getByText("Elegidos, sin alcance ni medidas evaluadas: ENS y NIS2.")).toBeTruthy();
  expect(said("Qué ha empeorado").textContent).toMatch(/^Nada:/); // October is there to compare with
  expect(within(screen.getByLabelText("Mes")).getAllByRole("option").map((o) => o.textContent)).toEqual(["noviembre de 2026", "octubre de 2026"]);
});

it("offers every month while it is not known when the organization joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [500, { detail: "down" }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" asked="2026-10" />);
  await screen.findByRole("alert");
  expect(within(screen.getByLabelText("Mes")).getAllByRole("option")).toHaveLength(24);
});

it("compares with no earlier month in the one it joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ incidents_recorded: 1 }), joined_month: "2026-11", frameworks: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(said("Qué ha empeorado").textContent).toBe("Más incidentes: 1, frente a 0"); // what did get worse is still said
  cleanup();
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), joined_month: "2026-11", frameworks: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(said("Qué ha empeorado").textContent).toBe("Aún no hay un mes anterior con el que comparar.");
});

it("offers one page to forward, with no title a person wrote", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ measures_assessed: 1 }), actions: { open: 2, overdue: 1, closed: 0 } }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  fireEvent.change(await screen.findByLabelText("Versión"), { target: { value: "short" } });
  await screen.findByRole("heading", { name: "Lo esencial" });
  expect(screen.getAllByRole("heading", { level: 2 }).slice(1).map((h) => h.textContent)).toEqual(["Lo esencial", "Estado de los marcos", "Hecho en noviembre de 2026", "Riesgos, acciones y objetivos", "Firma"]);
  expect(screen.queryByText(/Política de uso aceptable/)).toBeNull();
  expect(said("Acciones correctoras").textContent).toBe("2 abiertas, 1 vencida; 0 cerradas en el mes");
  expect(said("Lo que vence").textContent).toBe("0 próximos, 0 vencidos, 1 sin fecha");
});

const REGISTER = { categories: [{ category: "financial", open: 2, above: 1, unevaluated: 0, review_overdue: 1 }, { category: "legal", open: 1, above: null, unevaluated: 1, review_overdue: 0 },
  { category: "operational", open: 1, above: 0, unevaluated: 0, review_overdue: 0 }, { category: "technology", open: 2, above: 0, unevaluated: 1, review_overdue: 0 }],
  above: [{ title: "Impago de Marta Ruiz", category: "financial", es: "Alto", en: "High", treatment: "mitigate" }], undecided: 2 };

it("shows the open risks by category, those above the limit and what awaits a decision", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), due: [], register_risks: REGISTER }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  const line = async (category: string) => (await screen.findByText(category, { selector: "strong" })).closest("li")!.textContent;
  expect(await line("Financiero")).toBe("Financiero: 2 abiertos · 1 supera el límite · 1 con la revisión vencida");
  expect(await line("Legal")).toBe("Legal: 1 abierto · sin límite fijado · 1 sin valorar");
  expect(await line("Operativo")).toBe("Operativo: 1 abierto · dentro del límite");
  expect(await line("Tecnológico")).toBe("Tecnológico: 2 abiertos · 1 sin valorar"); // the one nobody evaluated may be above it
  expect(screen.getByText("Impago de Marta Ruiz").closest("li")!.textContent).toBe("Impago de Marta Ruiz: Financiero. Nivel residual: Alto. Tratamiento: Mitigar.");
  expect(screen.getByText("2 asuntos por encima del límite esperan una decisión.")).toBeTruthy();
  expect(said("Qué hay que decidir").textContent).toBe("Hoy falta tratar o aceptar 2 riesgos por encima del límite.");
  expect(said("Qué hay que decidir").querySelector("a")!.getAttribute("href")).toBe("/app/risks?org=primary");
  fireEvent.change(screen.getByLabelText("Versión"), { target: { value: "short" } });
  expect(said("Riesgos").textContent).toBe("6 abiertos, 1 por encima del límite; 2 sin valorar, 1 con la revisión vencida");
  expect(screen.queryByText(/Marta Ruiz/)).toBeNull();
});

it("leaves out what the organization does not use", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 1 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Hecho en noviembre de 2026" });
  expect(screen.getAllByRole("heading", { level: 2 }).slice(1).map((h) => h.textContent)).toEqual(["Lo esencial", "Estado de los marcos", "Hecho en noviembre de 2026", "Lo que vence", "Firma"]);
});

it("shows risk, corrective actions and objectives once there are any", async () => {
  const goal = { id: "o1", title: "Menos horas", indicator: "Horas", unit: "horas", source: "manual", framework_key: null, direction: "at_most", target: 8, due_on: "2099-01-01", owner_user_id: null,
    check_months: null, outcome: null, outcome_note: "", created_at: "2026-01-01T00:00:00Z", last: { value: 6.5, measured_on: "2026-11-01" }, on_target: true, next_check_on: null };
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ measures_assessed: 1 }), status_is_current: false, actions: { open: 4, overdue: 1, closed: 2 }, objectives: [goal],
    risks: [{ id: "r1", title: "ERP", method_name: "Método", accepted_on: "2026-01-10", review_on: "2027-01-10", overdue: false, incomplete: 0, levels: [{ es: "Alto", en: "High", threats: 1 }, { es: "Bajo", en: "Low", threats: 7 }] }] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-12" asked="2026-11" />);
  expect((await screen.findByText("ERP (Método)")).closest("li")!.textContent).toBe("ERP (Método): Alto: 1 y Bajo: 7. Riesgo residual aceptado el 10 ene 2026; próxima revisión, el 10 ene 2027.");
  expect(screen.getByText("Cerradas en el mes").parentElement!.textContent).toBe("Cerradas en el mes2");
  expect(screen.getByText("Como máximo 8 horas")).toBeTruthy();
  expect(screen.getByText("En la meta")).toBeTruthy();
  expect(screen.getByText(/^Evaluadas e implantadas, al cierre del mes\./)).toBeTruthy();
});

it("opens the month the email links to, also one the picker no longer offers, and ignores a bad one", async () => {
  for (const [asked, shown] of [["2026-09", "2026-09"], ["2023-01", "2023-01"], ["2027-01", "2026-11"], ["2026-13", "2026-11"]] as const) {
    const requests = stubApi({ "GET /api/v1/orgs/primary/report": [200, report({})] });
    renderWithProviders(<ReportView org={owner} initialMonth="2026-11" asked={asked} />);
    expect((screen.getByLabelText("Mes") as HTMLSelectElement).value).toBe(shown);
    await screen.findByText("No se registró actividad en este mes.");
    expect(new URL(requests.find((r) => r.url.includes("/report"))!.url).searchParams.get("month")).toBe(shown);
    cleanup();
  }
});

it("says so when nothing happened, in English", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), frameworks: [], due: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />, "en");
  expect(await screen.findByText("No activity was recorded this month.")).toBeTruthy();
  expect(screen.getByText("Nothing falls due.")).toBeTruthy();
});

it("downloads what the page shows (#635)", async () => {
  stubApi({ "GET /api/v1/orgs/primary/brand": [200, { name: "Consultora Norte", contact: "910 000 000", logo: null, set_at: "2026-11-01T10:00:00Z" }],
    "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 40, policies_approved: 2 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("region", { name: "Hecho en noviembre de 2026" });
  const md = await downloaded("md");
  expect(md.name).toBe("informe-mensual-synthetic-team-2026-11.md");
  for (const text of ["# Informe mensual · noviembre de 2026", "- **Medidas evaluadas:** 40 (0 el mes anterior)", "| ENS | 48 de 73 | 24 (2 menos que el mes anterior)", "«Política de uso aceptable»", "No es una certificación"]) expect(md.text).toContain(text);
  const { text } = await downloaded("csv");
  expect(text).toContain("# Synthetic Team · Generado el 23 de noviembre de 2026 · Preparado con Consultora Norte · 910 000 000");
  expect(text).toContain("# Estado de los marcos: Es el estado de hoy; la variación compara con el cierre del mes anterior.");
  expect(text).toContain("Estado de los marcos,ENS,Medidas que aplican,73\r\n");
  expect(text).toContain("Estado de los marcos,ENS,Última revisión,2026-11-20\r\n");
});
