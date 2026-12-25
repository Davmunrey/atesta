// @vitest-environment jsdom
import { focusManager } from "@tanstack/react-query";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AssessmentView } from "@/components/assessment-view";
import { QuestionnaireView } from "@/components/questionnaire-view";
import { AttentionList, useAttention } from "@/components/readiness";
import { SupplierAnswers } from "@/components/supplier-answers";
import { SupplierAssessments } from "@/components/supplier-assessments";
import starter from "@/content/supplier-questionnaire-starter.json";
import type { Supplier } from "@/lib/api/suppliers";
import type { SupplierAssessment, SupplierRisk } from "@/lib/api/supplier-assessments";
import { ASSESSMENT_KEY, DRAFT_KEY } from "@/lib/supplier-link";
import * as navigation from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/components/auth-gate", () => ({ useMe: () => ({ id: "u1", memberships: [] }) }));

// Supplier assessments (supplier-assessment spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); window.sessionStorage.clear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers(); });

const base = "/api/v1/orgs/primary";
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const show = (ui: React.ReactNode, locale: "es" | "en" = "es") => renderWithProviders(ui, locale);
const TOKEN = "t".repeat(43);

const questions = [
  { kind: "control" as const, text: "¿Segundo factor?", help: "", topic: "Accesos", weight: 3 as const },
  { kind: "control" as const, text: "¿Copias de seguridad?", help: "", topic: "Continuidad", weight: 1 as const },
  { kind: "open" as const, text: "¿Dónde están los datos?", help: "", topic: "", weight: 1 as const },
];
const risk: SupplierRisk = { criticality: "critical", personal_data: true, exposure: 4, gap_percent: 75, gap_level: 4, raised_by_essential: false, score: 16, level: "very_high", contributions: [{ question: 1, percent: 75 }] };
const assessment = (over: Partial<SupplierAssessment> = {}): SupplierAssessment => ({
  id: "a1", supplier_id: "s1", supplier_name: "Nube Ejemplo", supplier_active: true, questionnaire_title: "Seguridad del servicio", status: "answered", answer_by: "2027-01-07",
  created_at: "2026-12-01T10:00:00Z", submitted_at: "2026-12-20T10:00:00Z", level: null, intro: "", questions, evaluation: null, followups: [],
  response: { full_name: "Luis Gil", email: "luis@nube.example", submitted_at: "2026-12-20T10:00:00Z", answers: [
    { question: 1, value: "no", comment: "<img src=x onerror=alert(1)> **pronto**", document_url: null },
    { question: 2, value: "yes", comment: "", document_url: "https://docs.nube.example/backup.pdf" },
    { question: 3, value: null, comment: "Madrid", document_url: null }] }, ...over,
});

it("explains the risk and shows the supplier's text and links as untrusted", async () => {
  stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, assessment()], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk] });
  const { container } = show(<AssessmentView org={org("auditor")} assessmentId="a1" />);
  expect(await screen.findByText("Exposición 4 × carencias 4 = 16 de 16")).toBeTruthy();
  expect(screen.getByText("Criticidad «Crítica» (3), más 1 porque trata datos personales.")).toBeTruthy();
  expect(screen.getByText(/^Queda sin cubrir el 75\s% de lo que aplica\.$/)).toBeTruthy();
  expect(screen.getByText("Pregunta 1. ¿Segundo factor?")).toBeTruthy();
  expect(screen.getByText("<img src=x onerror=alert(1)> **pronto**")).toBeTruthy();
  expect(container.querySelector("img")).toBeNull();
  const link = screen.getByRole("link", { name: "Documento en docs.nube.example" });
  expect(link.getAttribute("rel")).toContain("noreferrer");
  expect(link.parentElement!.textContent).toContain("Atesta no ha comprobado este enlace.");
  expect(screen.queryByRole("button")).toBeNull(); // an auditor only reads
});

it("recomputes the risk with a correction and records it with the review", async () => {
  const done = assessment({ status: "evaluated", level: "medium", evaluation: { ...risk, id: "e1", level: "medium", score: 4, gap_level: 1, outdated: false, recorded_at: "2026-12-24T12:00:00Z",
    corrections: [{ question: 1, value: "yes", reason: "Visto en la reunión" }], contributions: [] } });
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [[200, assessment()], [200, done]], [`POST ${base}/supplier-assessments/a1/risk`]: [[200, risk], [200, { ...risk, level: "medium", score: 4, gap_level: 1, contributions: [] }]],
    [`POST ${base}/supplier-assessments/a1/evaluations`]: [201, done] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Corregir Pregunta 1" }));
  fireEvent.change(screen.getByLabelText("Valor que aceptas"), { target: { value: "yes" } });
  const reason = screen.getByLabelText("Motivo") as HTMLInputElement;
  expect(reason.required).toBe(true);
  expect(reason.form).toBe(screen.getByRole("form", { name: "Evaluar" })); // the reason is checked with the review
  fireEvent.change(reason, { target: { value: "Visto en la reunión" } });
  expect(await screen.findByText("Riesgo con 1 corrección")).toBeTruthy();
  await waitFor(() => expect(screen.getByText("Exposición 4 × carencias 1 = 4 de 16")).toBeTruthy());
  fireEvent.change(screen.getByLabelText("Resultado"), { target: { value: "acceptable" } });
  fireEvent.change(screen.getByLabelText(/^Qué pasa si/), { target: { value: "Sin correo" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar la evaluación" }));
  expect(await screen.findByText("Evaluación registrada como revisión del proveedor y como evidencia.")).toBeTruthy();
  expect(await requests.find((r) => r.url.endsWith("/evaluations"))!.json()).toEqual({ reviewed_on: "2026-12-24", outcome: "acceptable", impact: "Sin correo", measures: "",
    corrections: [{ question: 1, value: "yes", reason: "Visto en la reunión" }] });
  expect(screen.getByText("Aceptado: Sí. Visto en la reunión")).toBeTruthy();
  expect(screen.queryByRole("form", { name: "Evaluar" })).toBeNull();
});

it("drops unsaved corrections when evaluating again is cancelled", async () => {
  const done = assessment({ status: "evaluated", level: "very_high", evaluation: { ...risk, id: "e1", outdated: true, recorded_at: "2026-12-22T12:00:00Z", corrections: [] } });
  stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, done], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  expect(await screen.findByText(/han cambiado desde la última evaluación/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Evaluar de nuevo" }));
  fireEvent.click(screen.getByRole("button", { name: "Corregir Pregunta 1" }));
  fireEvent.change(screen.getByLabelText("Motivo"), { target: { value: "borrador" } });
  fireEvent.click(within(screen.getByRole("form", { name: "Evaluar" })).getByRole("button", { name: "Cancelar" }));
  expect(screen.queryByText(/borrador/)).toBeNull();
});

it("adds what is pending from an answer, with its question", async () => {
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, assessment()], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk], [`GET ${base}/members`]: [200, []], [`POST ${base}/suppliers/s1/followups`]: [201, []] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Añadir pendiente Pregunta 1" }));
  fireEvent.change(screen.getByLabelText("Qué falta"), { target: { value: "Activar el segundo factor" } });
  fireEvent.change(screen.getByLabelText("Fecha límite"), { target: { value: "2027-02-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/followups"))).toBe(true));
  expect(await requests.find((r) => r.url.endsWith("/followups"))!.json()).toEqual({ title: "Activar el segundo factor", detail: "", assessment_id: "a1", question: 1, owner_user_id: null, due_on: "2027-02-01" });
});

it("shows a new link once and asks before cancelling", async () => {
  const waiting = assessment({ status: "late", response: null, submitted_at: null });
  const link = `https://app.example.com/supplier-questionnaire#token=${TOKEN}`;
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, waiting], [`POST ${base}/supplier-assessments/a1/link`]: [201, { ...waiting, status: "waiting", link }],
    [`POST ${base}/supplier-assessments/a1/cancel`]: [200, { ...waiting, status: "cancelled" }] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  const by = await screen.findByLabelText("Fecha límite para responder") as HTMLInputElement;
  expect([by.min, by.max, by.value]).toEqual(["2026-12-25", "2027-03-24", "2027-01-07"]);
  fireEvent.click(screen.getByRole("button", { name: "Crear enlace nuevo" }));
  expect((await screen.findByLabelText("Enlace para el proveedor") as HTMLInputElement).value).toBe(link);
  fireEvent.click(screen.getByRole("button", { name: "Cancelar el cuestionario" }));
  expect(requests.some((r) => r.url.endsWith("/cancel"))).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Cancelar el cuestionario" })).getByRole("button", { name: "Cancelar el cuestionario" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/cancel"))).toBe(true));
});

it("asks for a questionnaire first, and offers only the ones in use", async () => {
  const supplier = { id: "s1", ended_on: null, risk: "high", risk_outdated: false } as Supplier;
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, []] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  expect((await screen.findByRole("link", { name: "Crear cuestionario" })).getAttribute("href")).toBe("/app/supplier-questionnaire?org=primary");
  expect(screen.getByText("Riesgo alto")).toBeTruthy();
  cleanup();
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q, { ...q, id: "q2", title: "Viejo", retired: true }]] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Enviar un cuestionario" }));
  expect(within(screen.getByLabelText("Cuestionario")).getAllByRole("option").map((o) => o.textContent)).toEqual(["En uso"]);
});

it("keeps the link in the panel until its own button closes it, and then starts again", async () => {
  const supplier = { id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier;
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  const link = `https://app.example.test/supplier-questionnaire#token=${TOKEN}`;
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]],
    [`POST ${base}/suppliers/s1/assessments`]: [201, { ...assessment(), link }] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  const send = await screen.findByRole("button", { name: "Enviar un cuestionario" });
  fireEvent.click(send);
  fireEvent.click(screen.getByRole("button", { name: "Crear enlace" }));
  expect((await screen.findByLabelText("Enlace para el proveedor") as HTMLInputElement).value).toBe(link);
  expect(screen.queryByLabelText("Cuestionario")).toBeNull();
  const panel = screen.getByRole("dialog", { name: "Enviar un cuestionario" });
  fireEvent(panel, new Event("cancel", { cancelable: true })); // Escape
  fireEvent.click(panel); // the backdrop
  expect(screen.getByLabelText("Enlace para el proveedor")).toBeTruthy();
  fireEvent.click(within(panel).getByRole("button", { name: "Cerrar" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(send);
  expect(screen.queryByLabelText("Enlace para el proveedor")).toBeNull();
  expect(screen.getByLabelText("Cuestionario")).toBeTruthy();
});

it("opens again with a link that arrives after the panel was closed, and asks nothing about it", async () => {
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]] });
  const stubbed = globalThis.fetch;
  let answer = () => {};
  vi.stubGlobal("fetch", vi.fn((request: Request) => request.method !== "POST" ? stubbed(request) : new Promise<Response>((resolve) => {
    answer = () => resolve(Response.json({ ...assessment(), link: `https://app.example.test/#token=${TOKEN}` }, { status: 201 }));
  })));
  show(<SupplierAssessments supplier={{ id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Enviar un cuestionario" }));
  fireEvent.input(screen.getByLabelText("Fecha límite para responder"), { target: { value: "2027-01-10" } });
  fireEvent.click(screen.getByRole("button", { name: "Crear enlace" }));
  await waitFor(() => expect((screen.getByRole("button", { name: "Crear enlace" }) as HTMLButtonElement).disabled).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Cerrar" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  answer();
  expect(await screen.findByLabelText("Enlace para el proveedor")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Descartar" })).toBeNull();
});

it("keeps the link while the questionnaires behind it change", async () => {
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  const requests = stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [[200, [q]], [200, []]],
    [`POST ${base}/suppliers/s1/assessments`]: [201, { ...assessment(), link: `https://app.example.test/#token=${TOKEN}` }] });
  show(<SupplierAssessments supplier={{ id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Enviar un cuestionario" }));
  fireEvent.click(screen.getByRole("button", { name: "Crear enlace" }));
  expect(await screen.findByLabelText("Enlace para el proveedor")).toBeTruthy();
  focusManager.setFocused(false);
  focusManager.setFocused(true); // back from the mail: a colleague retired the last one in use
  expect(await screen.findByRole("link", { name: "Crear cuestionario", hidden: true })).toBeTruthy();
  expect(requests.filter((r) => r.url.endsWith("/supplier-questionnaires"))).toHaveLength(2);
  expect(screen.getByLabelText("Enlace para el proveedor")).toBeTruthy();
  focusManager.setFocused(undefined);
});

it("offers to send nothing to who may not, or once the relationship ended", async () => {
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  for (const [role, ended_on] of [["member", null], ["auditor", null], ["owner", "2026-12-01"]] as const) {
    const requests = stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]] });
    show(<SupplierAssessments supplier={{ id: "s1", ended_on, risk: null, risk_outdated: false } as Supplier} org={org(role)} />);
    expect(await screen.findByText("Aún no se le ha enviado ningún cuestionario.")).toBeTruthy();
    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Enviar un cuestionario" })).toBeNull();
    cleanup();
  }
});

it("writes a questionnaire from the template, reorders it and saves it", async () => {
  const go = vi.spyOn(navigation, "goTo").mockImplementation(() => {});
  const requests = stubApi({ [`POST ${base}/supplier-questionnaires`]: [201, { id: "q9" }] });
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Plantilla en español" }));
  const rows = () => screen.getAllByRole("button", { name: /^Pregunta \d+/ });
  expect(rows()).toHaveLength(16);
  expect(screen.queryByLabelText("Texto de la pregunta")).toBeNull(); // one line each until one is opened
  fireEvent.click(rows()[0]!);
  fireEvent.click(rows()[1]!);
  expect(screen.getAllByLabelText("Texto de la pregunta")).toHaveLength(1); // only the one being edited
  expect(rows().map((r) => r.getAttribute("aria-expanded")).slice(0, 3)).toEqual(["false", "true", "false"]);
  fireEvent.click(rows()[0]!);
  fireEvent.click(screen.getByRole("button", { name: "Bajar la pregunta 1" }));
  fireEvent.click(rows()[2]!);
  fireEvent.click(screen.getByRole("button", { name: "Quitar la pregunta 3" }));
  expect(document.activeElement).toBe(rows()[2]);
  fireEvent.click(screen.getByRole("button", { name: "Guardar cuestionario" }));
  await waitFor(() => expect(go).toHaveBeenCalledWith("/app/supplier-questionnaire?org=primary&id=q9"));
  const body = await requests[0]!.json();
  const s = starter.es.questions;
  expect(body.questions).toEqual([s[1], s[0], ...s.slice(3)]);
  expect(body.retired).toBe(false);
});

it("keeps both languages of the template equal in structure", () => {
  const shape = (l: "es" | "en") => starter[l].questions.map((q) => [q.kind, q.weight, q.help !== "", q.topic !== ""]);
  expect(shape("en")).toEqual(shape("es"));
  expect(starter.es.questions).toHaveLength(16); // the number the interface states
  expect(JSON.stringify(starter.es)).not.toMatch(/vuestr|\p{L}(áis|éis|ís)\b/u); // "tú", as everywhere (DESIGN.md, Voice)
});

it("opens the question with no text instead of saving", () => {
  const requests = stubApi({});
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Plantilla en español" }));
  fireEvent.click(screen.getByRole("button", { name: /^Pregunta 2/ }));
  fireEvent.change(screen.getByLabelText("Texto de la pregunta"), { target: { value: " " } });
  fireEvent.click(screen.getByRole("button", { name: /^Pregunta 2.*Sin texto/ }));
  fireEvent.click(screen.getByRole("button", { name: "Guardar cuestionario" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Texto de la pregunta"));
  expect(screen.getByRole("alert").textContent).toBe("La pregunta 2 no tiene texto.");
  expect(requests).toHaveLength(0);
});

it("needs a question that can be scored", async () => {
  stubApi({});
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />, "en");
  fireEvent.change(screen.getByLabelText("Type of answer"), { target: { value: "open" } });
  expect(screen.getByRole("alert").textContent).toContain("At least one question");
  expect((screen.getByRole("button", { name: "Save questionnaire" }) as HTMLButtonElement).disabled).toBe(true);
});

const publicLink = { organization_name: "Synthetic Team", title: "Seguridad del servicio", intro: "", answer_by: "2027-01-07", questions: questions.map(({ kind, text, help, topic }) => ({ kind, text, help, topic })) };

it("lets a supplier answer without an account, keeps the draft in the tab and erases it once sent", async () => {
  window.history.replaceState(null, "", `/supplier-questionnaire#token=${TOKEN}`);
  const requests = stubApi({ "POST /api/v1/supplier-assessment/link": [200, publicLink], "POST /api/v1/supplier-assessment/answers": [201, { submitted: true }] });
  renderWithProviders(<SupplierAnswers />);
  const first = await screen.findByRole("group", { name: "1. ¿Segundo factor?" });
  expect(window.location.hash).toBe("");
  fireEvent.click(within(first).getByLabelText("En parte"));
  const why = screen.getByLabelText("Explica qué falta de la pregunta 1") as HTMLTextAreaElement;
  expect(why.required).toBe(true);
  fireEvent.change(why, { target: { value: "Falta el acceso remoto" } });
  cleanup(); // a reload of the same tab
  renderWithProviders(<SupplierAnswers />);
  expect((await screen.findByLabelText("Explica qué falta de la pregunta 1") as HTMLTextAreaElement).value).toBe("Falta el acceso remoto");
  fireEvent.click(within(screen.getByRole("group", { name: "2. ¿Copias de seguridad?" })).getByLabelText("Sí"));
  fireEvent.change(screen.getByLabelText("3. ¿Dónde están los datos?"), { target: { value: "Madrid" } });
  expect(screen.getByText("3 respondidas de 3")).toBeTruthy();
  const extra = screen.getByText("Añadir un comentario o un documento").closest("details")!; // folded: it is optional
  expect(extra.open).toBe(false);
  expect(within(extra).getByLabelText("Comentario (opcional) de la pregunta 2")).toBeTruthy();
  fireEvent.change(within(extra).getByLabelText("Enlace (https)"), { target: { value: "http://sin-cifrar.example" } });
  fireEvent.invalid(within(extra).getByLabelText("Enlace (https)"));
  expect(extra.open).toBe(true); // the browser can only point at a field that shows
  fireEvent.change(within(extra).getByLabelText("Enlace (https)"), { target: { value: "" } });
  expect(extra.open).toBe(true);
  fireEvent.change(screen.getByLabelText("Nombre y apellidos"), { target: { value: "Luis Gil" } });
  fireEvent.change(screen.getByLabelText("Correo electrónico"), { target: { value: "luis@nube.example" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar respuestas" }));
  expect(await screen.findByText(/Synthetic Team ya tiene tus respuestas/)).toBeTruthy();
  expect(await requests.at(-1)!.json()).toEqual({ token: TOKEN, full_name: "Luis Gil", email: "luis@nube.example", answers: [
    { question: 1, value: "partial", comment: "Falta el acceso remoto", document_url: null }, { question: 2, value: "yes", comment: "", document_url: null }, { question: 3, value: null, comment: "Madrid", document_url: null }] });
  expect(window.sessionStorage.getItem(DRAFT_KEY)).toBeNull();
  expect(requests.every((r) => !r.url.includes(TOKEN))).toBe(true);
});

it("never offers another link's draft", async () => {
  window.sessionStorage.setItem(ASSESSMENT_KEY, TOKEN);
  window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ token: "other", full_name: "Otra persona", email: "", answers: questions.map(() => ({ value: "no", comment: "x", document_url: "" })) }));
  window.history.replaceState(null, "", "/supplier-questionnaire");
  stubApi({ "POST /api/v1/supplier-assessment/link": [200, publicLink] });
  renderWithProviders(<SupplierAnswers />);
  expect((await screen.findByLabelText("Nombre y apellidos") as HTMLInputElement).value).toBe("");
});

it.each([[404, "compliance.assessment_link_invalid", /no es válido o se ha sustituido/], [410, "compliance.assessment_closed", /ya no admite respuestas/],
  [410, "compliance.assessment_answered", /ya se respondió/], [422, "request.invalid", /no es válido o se ha sustituido/]])("says why a link cannot be used (%d %s)", async (status, code, text) => {
  window.history.replaceState(null, "", `/supplier-questionnaire#token=${TOKEN}`);
  stubApi({ "POST /api/v1/supplier-assessment/link": [status, { detail: { code } }] });
  renderWithProviders(<SupplierAnswers />);
  expect((await screen.findByRole("alert")).textContent).toMatch(text);
});

it("links what falls due to the assessment, and a follow-up to its supplier", async () => {
  const item = { id: "s1", overdue: false, due_on: "2026-12-30", due_at: null, clock: null, owner_user_id: null };
  stubApi({ [`GET ${base}/routines/due`]: [200, [{ ...item, kind: "supplier_assessment", item_id: "a1", title: "Seguridad (Nube)" }, { ...item, kind: "supplier_evaluation", item_id: "a2", title: "Datos (Nube)", due_on: null },
    { ...item, kind: "supplier_followup", item_id: "f1", title: "Informe (Nube)" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  show(<Tasks />);
  expect((await screen.findByRole("link", { name: /Conseguir la respuesta del cuestionario «Seguridad \(Nube\)»/ })).getAttribute("href")).toBe("/app/supplier-assessment?org=primary&id=a1");
  expect(screen.getByRole("link", { name: /Evaluar las respuestas/ }).getAttribute("href")).toBe("/app/supplier-assessment?org=primary&id=a2");
  expect(screen.getByRole("link", { name: /Conseguir del proveedor/ }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1#followups");
});

it("saves over the version it was opened with, and says when somebody else changed it", async () => {
  const url = `${base}/supplier-questionnaires/q1`;
  const q = { id: "q1", title: "En uso", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 2 };
  const requests = stubApi({ [`GET ${url}`]: [200, q], [`PUT ${url}`]: [[200, { ...q, versions: 3 }], [409, { detail: { code: "compliance.questionnaire_changed" } }]] });
  show(<QuestionnaireView org={org("owner")} questionnaireId="q1" />);
  const save = await screen.findByRole("button", { name: "Guardar cuestionario" });
  fireEvent.click(save);
  expect(await screen.findByText("Guardado.")).toBeTruthy();
  fireEvent.click(save);
  expect(await screen.findByText(/^Otra persona ha cambiado este cuestionario/)).toBeTruthy();
  const sent = await Promise.all(requests.filter((r) => r.method === "PUT").map((r) => r.json()));
  expect(sent.map((b) => b.version)).toEqual([2, 3]);
});
