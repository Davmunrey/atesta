// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ActivityRecordView, NewActivityView } from "@/components/activity-record-view";
import { BreachPanel } from "@/components/breach-panel";
import { PrivacyRegisterView } from "@/components/privacy-register-view";
import { PrivacyRequestView } from "@/components/privacy-request-view";
import { PrivacyView } from "@/components/privacy-view";
import { AttentionList, useAttention } from "@/components/readiness";
import { SupplierProcessingPanel } from "@/components/supplier-processing";
import type { Activity, ActivityDetail, Impact, PrivacyRequest, PrivacyRules, ProcessingRegister, Rule } from "@/lib/api/privacy";
import type { Incident } from "@/lib/api/routines";
import type { Supplier } from "@/lib/api/suppliers";
import { NextIntlClientProvider } from "next-intl";
import { localInput } from "@/components/incidents-view";
import { useDay } from "@/components/privacy-rules";
import { privacySummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Privacy registers (privacy-register spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";

const rule = (key: string, over: Partial<Rule> = {}): Rule => ({ key, title_es: `Regla ${key}`, title_en: `Rule ${key}`, cite_es: `art. ${key} RGPD`, cite_en: `Art. ${key} GDPR`, text_es: `Texto oficial ${key}`, text_en: `Official text ${key}`, group: null, ...over });
const rules: PrivacyRules = {
  reviewed_by: null, verified_on: "2026-12-24", sources: [{ name_es: "RGPD", name_en: "GDPR", url: "https://eur-lex.europa.eu/x", sha256: ["0"] }],
  rights: [rule("access"), rule("erasure")], response: { months: 1, extension_months: 2, rule: rule("time"), refusal: rule("refusal") },
  legal_bases: [rule("art6_a"), rule("art6_b")], special_bases: [rule("art9_a")], safeguards: [rule("art45")], processor_terms: [rule("art28_3a"), rule("art28_3b")], breach_exceptions: [rule("art34_3a")],
  impact_criteria: [rule("art35_3a", { group: "required" }), rule("aepd_1", { group: "list" }), rule("aepd_2", { group: "list" })],
  impact_contents: rule("contents"), prior_consultation: rule("consultation"), register_controller: rule("controller"), register_processor: rule("processor"),
  national_notes: ["register", "blocking", "repetitive_access", "greater_risk"].map((k) => rule(k, { text_en: null })),
};
const fields = { name: "Nóminas", role: "controller" as const, others: "", purpose: "Pagar a la plantilla", people: "Empleados", data: "Nombre y cuenta", special_data: false, criminal_data: false, legal_basis: "art6_b", basis_detail: "",
  special_basis: null, recipients: "", transfers: "", safeguard: null, retention: "", security: "", supplier_ids: [], ended_on: null };
const activity = (over: Partial<Activity> = {}): Activity => ({ ...fields, id: "a1", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", missing: ["retention", "screening"], processor_names: [], impact: { state: "not_screened", decided_on: null, next_review_on: null, changed_since: false }, ...over });
const register = (over: Partial<ProcessingRegister> = {}): ProcessingRegister => ({ profile: null, activities: [activity()], reviews: [], next_review_on: null, processors: [], ...over });
const request = (over: Partial<PrivacyRequest> = {}): PrivacyRequest => ({ id: "r1", reference: "2026-014", right: "erasure", received_on: "2026-12-01", due_on: "2027-01-01", extended: false, waiting_identity: false, answered_on: null, outcome: null, late: null,
  channel: "", activity_id: null, activity_name: null, extendable_until: "2027-01-01", entries: [], ...over });
const page = { [`GET ${base}/privacy/rules`]: [200, rules] as [number, unknown], [`GET ${base}/incidents`]: [200, []] as [number, unknown] };

it("counts only what a person still has to do", () => {
  const r = register({ activities: [activity(), activity({ missing: [] }), activity({ ended_on: "2026-05-01", missing: [] })], next_review_on: "2026-12-01" });
  expect(privacySummary(r, [request(), request({ due_on: "2026-12-20" }), request({ answered_on: "2026-12-02" })], "2026-12-24"))
    .toEqual({ current: 2, open: 2, overdue: 1, incomplete: 1, unconfirmed: false, confirmationOverdue: true, held: 0, reviewOverdue: 0 });
});

it("never reads as up to date while an assessment said to stop, or its review is late", async () => {
  const decided = (state: "stop" | "consult" | "proceed", next_review_on: string | null = null) => activity({ id: state, missing: [], impact: { state, decided_on: "2026-06-01", next_review_on, changed_since: false } });
  const r = register({ activities: [decided("stop"), decided("consult"), decided("proceed", "2026-12-01"), { ...decided("stop"), id: "ended", ended_on: "2026-07-01" }], next_review_on: "2027-06-01" });
  expect(privacySummary(r, [], "2026-12-24")).toMatchObject({ incomplete: 0, held: 2, reviewOverdue: 1 });
  stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, r], [`GET ${base}/privacy/requests`]: [200, []] });
  renderWithProviders(<PrivacyView org={org("auditor")} />);
  await screen.findByText("2 actividades que su evaluación de impacto no deja seguir y 1 evaluación de impacto por revisar.");
  expect(screen.getAllByText("Sin datos por completar")).toHaveLength(1);
});

it("has one primary action and gives every landmark its own name", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, register()], [`GET ${base}/privacy/requests`]: [200, [request()]] });
  const { container } = renderWithProviders(<PrivacyView org={org("owner")} />);
  await screen.findByRole("button", { name: "Registrar una solicitud" });
  await screen.findByRole("link", { name: "2026-014" });
  expect([...container.querySelectorAll(".button-primary")].map((b) => b.textContent)).toEqual(["Nueva actividad de tratamiento"]);
  const names = screen.getAllByRole("region").map((r) => r.getAttribute("aria-label") ?? document.getElementById(r.getAttribute("aria-labelledby")!)!.textContent);
  expect(new Set(names).size).toBe(names.length);
});

it("starts the sentence with a capital even when the first phrase has no figure", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, register({ activities: [activity({ missing: [] })] })], [`GET ${base}/privacy/requests`]: [200, []] });
  renderWithProviders(<PrivacyView org={org("auditor")} />);
  expect(await screen.findByText("El registro sin confirmar por nadie.")).toBeTruthy();
});

it("leads with what needs action and says that the explanation awaits legal review", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, register({ processors: [{ supplier_id: "s1", name: "Nube Ejemplo", service: "Correo", ended_on: null, role: "processor", covered: false, missing_terms: ["art28_3a"] }] })], [`GET ${base}/privacy/requests`]: [200, [request({ due_on: "2026-12-20" })]] });
  renderWithProviders(<PrivacyView org={org("auditor")} />);
  const lead = (await screen.findByText(/fuera de plazo,/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Requiere acción 1 solicitud fuera de plazo, el registro sin confirmar por nadie y 1 actividad con datos por completar.");
  expect(await screen.findByText(/pendientes de revisión jurídica y no son asesoramiento legal/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Nóminas" }).getAttribute("href")).toBe("/app/processing-activity?org=primary&id=a1");
  expect(screen.getByText("Faltan 2 datos").closest(".badge")?.getAttribute("data-severity")).toBe("missing");
  expect(screen.getByText("El plazo venció el 20 dic 2026").closest(".badge")?.getAttribute("data-severity")).toBe("overdue");
  expect(screen.getByRole("link", { name: "Nube Ejemplo" }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  expect(screen.getByText("Sin contrato registrado")).toBeTruthy();
  expect(actions()).toEqual([]); // an auditor only reads
  expect(screen.queryByRole("link", { name: "Nueva actividad de tratamiento" })).toBeNull();
});

it("records a request without asking who the person is, once even on a double click", async () => {
  const requests = stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, register()], [`GET ${base}/privacy/requests`]: [200, []], [`POST ${base}/privacy/requests`]: [201, request()] });
  renderWithProviders(<PrivacyView org={org("member")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Registrar una solicitud" }));
  fireEvent.change(await screen.findByLabelText("Referencia interna"), { target: { value: "2026-014" } });
  fireEvent.change(screen.getByLabelText("Derecho"), { target: { value: "erasure" } });
  const form = screen.getByRole("button", { name: "Registrar la solicitud" }).closest("form")!;
  expect(within(form).queryByLabelText(/nombre|correo|DNI/i)).toBeNull();
  fireEvent.submit(form);
  fireEvent.submit(form);
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  const posts = requests.filter((r) => r.method === "POST");
  expect(posts).toHaveLength(1);
  expect(await posts[0]!.json()).toEqual({ reference: "2026-014", right: "erasure", received_on: "2026-12-24", channel: "", activity_id: null });
  expect(screen.queryByRole("button", { name: "Confirmar el registro" })).toBeNull(); // only admins confirm
});

it("asks each role only for what it needs and quotes the text of the chosen basis", async () => {
  const requests = stubApi({ ...page, [`GET ${base}/suppliers`]: [200, []], [`POST ${base}/privacy/activities`]: [201, activity()] });
  renderWithProviders(<NewActivityView org={org("member")} />);
  fireEvent.change(await screen.findByLabelText("Nombre"), { target: { value: "Soporte" } });
  fireEvent.change(screen.getByLabelText("Finalidad"), { target: { value: "Atender avisos" } });
  const basis = screen.getByLabelText("Base jurídica") as HTMLSelectElement;
  expect(basis.required).toBe(true);
  fireEvent.change(basis, { target: { value: "art6_a" } });
  expect(screen.getByText("Texto oficial art6_a")).toBeTruthy();
  expect(screen.queryByLabelText("Garantía de la transferencia")).toBeNull();
  fireEvent.change(screen.getByLabelText("Papel de tu organización"), { target: { value: "processor" } });
  fireEvent.change(screen.getByLabelText("Por cuenta de quién"), { target: { value: "Cliente SL" } });
  fireEvent.change(screen.getByLabelText(/^Transferencias fuera/), { target: { value: "Estados Unidos" } });
  fireEvent.change(screen.getByLabelText("Garantía de la transferencia"), { target: { value: "art45" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar la actividad" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toMatchObject({ name: "Soporte", role: "processor", others: "Cliente SL", legal_basis: null, transfers: "Estados Unidos", safeguard: "art45", special_basis: null, supplier_ids: [] });
});

const detail = (over: Partial<ActivityDetail> = {}): ActivityDetail => ({ ...activity(), versions: [{ ...fields, retention: "Un año", recorded_at: "2026-02-01T00:00:00Z" }, { ...fields, recorded_at: "2026-01-01T00:00:00Z" }], ...over });
const assessed: Impact = {
  screenings: [{ criteria: ["aepd_1"], needed: true, reasoning: "Perfilado", recorded_at: "2026-03-01T00:00:00Z" }],
  assessments: [{ id: "i2", description: "D", necessity: "N", risks: [{ risk: "Acceso", likelihood: "low", severity: "high", measures: "", remaining: "high" }], officer_advice: "", people_views: "", recorded_at: "2026-04-01T00:00:00Z" }],
  decisions: [{ assessment_id: "i1", outcome: "proceed", reasoning: "Vale", decided_on: "2026-03-10", next_review_on: null, recorded_at: "2026-03-10T00:00:00Z" }],
};
const one = (a: ActivityDetail, impact: Impact) => ({ ...page, [`GET ${base}/privacy/activities/a1`]: [200, a] as [number, unknown], [`GET ${base}/privacy/activities/a1/impact`]: [200, impact] as [number, unknown], [`GET ${base}/suppliers`]: [200, []] as [number, unknown] });

it("lists what is missing and what changed, and counts the criteria without concluding", async () => {
  const requests = stubApi({ ...one(detail(), { screenings: [], assessments: [], decisions: [] }), [`POST ${base}/privacy/activities/a1/impact/screenings`]: [201, assessed] });
  renderWithProviders(<ActivityRecordView org={org("member")} activityId="a1" />);
  expect(await screen.findByText("Falta por registrar: el plazo de conservación y la comprobación de si hace falta una evaluación de impacto.")).toBeTruthy();
  expect(screen.getByText("Cambió: Plazo de conservación")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Comprobar" }));
  fireEvent.click(screen.getByLabelText("Regla aepd_1"));
  fireEvent.click(screen.getByLabelText("Regla aepd_2"));
  expect(screen.getByText("Marcados: ninguno del RGPD y 2 criterios de la lista de la AEPD.")).toBeTruthy();
  expect((screen.getByLabelText("Tu decisión") as HTMLSelectElement).value).toBe(""); // the person decides
  fireEvent.change(screen.getByLabelText("Tu decisión"), { target: { value: "true" } });
  fireEvent.change(screen.getByLabelText("Por qué"), { target: { value: "Dos criterios" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar la comprobación" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ criteria: ["aepd_1", "aepd_2"], needed: true, reasoning: "Dos criterios" });
});

it("quotes the prior consultation when a high risk remains and asks for a decision on the new text", async () => {
  const requests = stubApi({ ...one(detail({ impact: { state: "drafted", decided_on: "2026-03-10", next_review_on: null, changed_since: false } }), assessed), [`POST ${base}/privacy/activities/a1/impact/decisions`]: [201, assessed] });
  renderWithProviders(<ActivityRecordView org={org("owner")} activityId="a1" />);
  expect(await screen.findByText("Queda algún riesgo alto después de las medidas.")).toBeTruthy();
  expect(screen.getByText("Texto oficial consultation")).toBeTruthy();
  expect(screen.getByText(/hace falta decidir sobre el texto nuevo/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Decisión"), { target: { value: "consult" } });
  fireEvent.change(screen.getByLabelText("Motivos"), { target: { value: "Riesgo alto" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar la decisión" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toMatchObject({ assessment_id: "i2", outcome: "consult", decided_on: "2026-12-24", next_review_on: null });
});

it("keeps the deadline while identity is pending and quotes the Spanish duty to block, marked as Spanish", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/requests/r1`]: [200, request({ waiting_identity: true })] });
  renderWithProviders(<PrivacyRequestView org={org("member")} requestId="r1" />, "en");
  expect(await screen.findByText(/a person must judge that: Atesta keeps the date/)).toBeTruthy();
  expect((await screen.findByText("Texto oficial blocking")).closest("[lang]")?.getAttribute("lang")).toBe("es");
  expect(screen.getByText("Official text erasure").closest("[lang]")).toBeNull();
  expect(screen.queryByText("Texto oficial repetitive_access")).toBeNull();
  const kind = screen.getByLabelText("What you did");
  expect(within(kind).getAllByRole("option").map((o) => o.textContent)).toEqual(["Answer to the person", "Two-month extension", "Identity confirmed", "Another note"]);
});

it("needs a detail for any answer but a granted one, and none once answered", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/requests/r1`]: [200, request()] });
  const { unmount } = renderWithProviders(<PrivacyRequestView org={org("member")} requestId="r1" />);
  fireEvent.change(await screen.findByLabelText("Resultado"), { target: { value: "granted" } });
  expect((screen.getByLabelText("Detalle (opcional)") as HTMLTextAreaElement).required).toBe(false);
  fireEvent.change(screen.getByLabelText("Resultado"), { target: { value: "refused" } });
  expect((screen.getByLabelText("Detalle") as HTMLTextAreaElement).required).toBe(true);
  unmount();
  stubApi({ ...page, [`GET ${base}/privacy/requests/r1`]: [200, request({ answered_on: "2026-12-10", outcome: "granted", late: false, extendable_until: null })] });
  renderWithProviders(<PrivacyRequestView org={org("member")} requestId="r1" />);
  expect(await screen.findByText("Respondida el 10 dic 2026")).toBeTruthy();
  expect(actions()).toEqual([]);
});

const incident = (over: Partial<Incident> = {}) => ({ id: "n1", title: "Fuga", aware_at: "2026-12-23T10:00:00Z", significant: false, personal_data: true, breach_recorded: false, closed_at: null, classified_at: null, overdue: 0, next_due_at: null, clocks: [], updates: [], ...over }) as unknown as Incident;

it("documents a breach on its incident: the risk needs its reasons and a processor tells the controller", async () => {
  const requests = stubApi({ ...page, [`GET ${base}/incidents/n1/breach`]: [200, { versions: [] }], [`PUT ${base}/incidents/n1/breach`]: [200, { versions: [] }] });
  renderWithProviders(<BreachPanel org={org("member")} incident={incident()} />);
  expect((await screen.findByText("Sin documentar")).closest(".badge")?.getAttribute("data-severity")).toBe("missing");
  fireEvent.click(screen.getByRole("button", { name: "Documentar la brecha" }));
  fireEvent.click(screen.getByLabelText(/^Confidencialidad/));
  fireEvent.change(screen.getByLabelText("Qué pasó"), { target: { value: "Correo a quien no era" } });
  fireEvent.change(screen.getByLabelText("Riesgo para las personas"), { target: { value: "unlikely" } });
  expect((screen.getByLabelText("Motivos de la valoración") as HTMLTextAreaElement).required).toBe(true);
  fireEvent.change(screen.getByLabelText("Motivos de la valoración"), { target: { value: "Cifrado" } });
  fireEvent.change(screen.getByLabelText("Papel de tu organización"), { target: { value: "processor" } });
  expect(screen.queryByLabelText("Fecha en que se avisó a las personas")).toBeNull();
  fireEvent.change(screen.getByLabelText("Fecha en que avisaste al responsable"), { target: { value: "2026-12-24" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(requests.some((r) => r.method === "PUT")).toBe(true));
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ aware_at: null, role: "processor", nature: ["confidentiality"], facts: "Correo a quien no era", people: "", people_count: null, data: "", records_count: null, consequences: "", measures: "",
    risk: "unlikely", risk_reasoning: "Cifrado", controller_told_on: "2026-12-24", people_told_on: null, not_told_reason: null });
});

it("sends when the breach was known, and never before the incident", async () => {
  const requests = stubApi({ ...page, [`GET ${base}/incidents/n1/breach`]: [200, { versions: [] }], [`PUT ${base}/incidents/n1/breach`]: [200, { versions: [] }] });
  renderWithProviders(<BreachPanel org={org("member")} incident={incident()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Documentar la brecha" }));
  fireEvent.click(screen.getByLabelText(/^Confidencialidad/));
  fireEvent.change(screen.getByLabelText("Qué pasó"), { target: { value: "x" } });
  const known = screen.getByLabelText("Cuándo supiste que afectaba a datos personales (opcional)") as HTMLInputElement;
  expect(known.min).toBe(localInput(new Date("2026-12-23T10:00:00Z")));
  fireEvent.change(known, { target: { value: localInput(new Date("2026-12-24T09:00:00Z")) } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(requests.some((r) => r.method === "PUT")).toBe(true));
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ aware_at: "2026-12-24T09:00:00.000Z" });
});

it("offers the supplier's role as soon as an activity names it, whatever its own flag says", async () => {
  const supplier = { id: "s1", name: "Nube", personal_data: false, documents: [] } as unknown as Supplier;
  const named = register({ processors: [{ supplier_id: "s1", name: "Nube", service: "", ended_on: null, role: null, covered: false, missing_terms: [] }] });
  stubApi({ ...page, [`GET ${base}/suppliers/s1/processing`]: [200, null], [`GET ${base}/privacy/register`]: [200, named] });
  renderWithProviders(<SupplierProcessingPanel org={org("member")} supplier={supplier} />);
  await screen.findByRole("button", { name: "Registrar" });
});

it("keeps the processors' names and a way back when the supplier list fails", async () => {
  stubApi({ ...one(detail({ supplier_ids: ["s1"], processor_names: ["Nube"] }), { screenings: [], assessments: [], decisions: [] }), [`GET ${base}/suppliers`]: [500, {}] });
  renderWithProviders(<ActivityRecordView org={org("member")} activityId="a1" />);
  await screen.findByRole("link", { name: "Nube" });
  fireEvent.click(screen.getByRole("button", { name: "Editar la ficha" }));
  fireEvent.click(await screen.findByRole("button", { name: "Cancelar" }));
  await screen.findByRole("link", { name: "Nube" });
});

it("shows the reader's own day for a moment, not the day in UTC", () => {
  let day = (iso: string) => iso;
  function Probe() { day = useDay(); return null; }
  render(<NextIntlClientProvider locale="es" messages={{}} timeZone="Europe/Madrid"><Probe /></NextIntlClientProvider>);
  expect(day("2026-07-09T22:30:00Z")).toBe("10 jul 2026"); // half past midnight in Madrid
  expect(day("2026-07-10")).toBe("10 jul 2026");
});

it("shows an auditor no breach panel on an incident without personal data", () => {
  stubApi({ ...page, [`GET ${base}/incidents/n1/breach`]: [200, { versions: [] }] });
  const { container } = renderWithProviders(<BreachPanel org={org("auditor")} incident={incident({ personal_data: false })} />);
  expect(container.textContent).toBe("");
});

it("records what a supplier is on the supplier's own page", async () => {
  const supplier = { id: "s1", name: "Nube", personal_data: true, documents: [{ id: "d1", kind: "contract", title: "Contrato marco", withdrawn_at: null }] } as unknown as Supplier;
  const requests = stubApi({ ...page, [`GET ${base}/suppliers/s1/processing`]: [200, null], [`PUT ${base}/suppliers/s1/processing`]: [200, {}] });
  renderWithProviders(<SupplierProcessingPanel org={org("member")} supplier={supplier} />);
  fireEvent.click(await screen.findByRole("button", { name: "Registrar" }));
  fireEvent.change(screen.getByLabelText("Contrato que lo cubre"), { target: { value: "d1" } });
  fireEvent.click(screen.getByLabelText("Regla art28_3b"));
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(requests.some((r) => r.method === "PUT")).toBe(true));
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ role: "processor", document_id: "d1", terms: ["art28_3b"], subcontracting: null });
});

it("prints the record with who answers for it and says what is not recorded, in English too", async () => {
  stubApi({ ...page, [`GET ${base}/privacy/register`]: [200, register({ profile: { controller: "Ejemplo SL", contact: "x@example.test", representative: "", officer: "", officer_contact: "", review_months: 12, recorded_at: "2026-01-01T00:00:00Z" } })] });
  renderWithProviders(<PrivacyRegisterView org={org("auditor")} />, "en");
  expect(await screen.findByRole("heading", { name: "Ejemplo SL" })).toBeTruthy();
  const paper = screen.getByRole("region", { name: "Nóminas" });
  expect(within(paper).getByText("Rule art6_b (Art. art6_b GDPR)")).toBeTruthy();
  expect(within(paper).getByText("How long it is kept").nextElementSibling?.textContent).toBe("Not recorded");
  expect(screen.getByRole("link", { name: "Download CSV" }).getAttribute("href")).toBe(`${base}/privacy/register.csv?lang=en`);
});

it("puts privacy in the one task list, with its own words when there is no date yet", async () => {
  const item = { item_id: null, due_at: null, clock: null, overdue: false, due_on: null };
  stubApi({ [`GET ${base}/routines/due`]: [200, [{ ...item, kind: "privacy_request", id: "r1", title: "2026-014", due_on: "2026-12-20", overdue: true }, { ...item, kind: "privacy_register_review", id: "primary", title: "" },
    { ...item, kind: "impact_assessment", id: "a1", title: "Nóminas" }, { ...item, kind: "incident_breach", id: "n1", title: "Fuga" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Responder la solicitud de derechos «2026-014»/ })).getAttribute("href")).toBe("/app/privacy-request?org=primary&id=r1");
  expect(screen.getByRole("link", { name: "Confirmar por primera vez el registro de actividades de tratamiento" }).getAttribute("href")).toBe("/app/privacy?org=primary");
  expect(screen.getByRole("link", { name: "Terminar la evaluación de impacto de «Nóminas»" }).getAttribute("href")).toBe("/app/processing-activity?org=primary&id=a1");
  expect(screen.getByRole("link", { name: /Documentar la brecha/ }).getAttribute("href")).toBe("/app/incident?org=primary&id=n1");
});
