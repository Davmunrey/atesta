// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ClientQuestionnaireView } from "@/components/client-questionnaire-view";
import { ClientQuestionnairesView } from "@/components/client-questionnaires-view";
import type { ClientQuestion, ClientQuestionnaire, ReadSheet } from "@/lib/api/client-questionnaires";
import openapi from "@/lib/api/openapi.json";
import { answersDocument } from "@/lib/client-questionnaire-document";
import en from "../../messages/en.json";
import es from "../../messages/es.json";
import { renderWithProviders, stubApi } from "./render";

// Clients' security questionnaires (client-questionnaires spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-25T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary/client-questionnaires";
const members = { "GET /api/v1/orgs/primary/members": [200, []] as [number, unknown], "GET /api/v1/orgs/primary/brand": [200, null] as [number, unknown] };
const names = { id: "c1", client: "Cliente SA", title: "Alta 2027", due_on: "2026-12-20", lang: "es" as const, status: "open" as const, sent_on: null, created_at: "2026-12-01T09:00:00Z", owner_user_id: null };
const question = (over: Partial<ClientQuestion> = {}): ClientQuestion => ({ id: "q1", section: "", reference: "", text: "¿Hacen copias?", topics: [], topic_chosen: false, answer: null, proposal: null, reasons: ["no_topic"], details: [], ...over });
const answered = (over: object = {}) => ({ value: "yes" as const, text: "Cada noche.", answered_by: "ana@example.test", answered_at: "2026-12-22T10:00:00Z", contradicted: false, ...over });
const one = (asked: ClientQuestion[], over: Partial<ClientQuestionnaire> = {}): ClientQuestionnaire => ({
  ...names, questions: asked.length, answered: asked.filter((q) => q.answer).length, contradicted: asked.filter((q) => q.answer?.contradicted).length, file_name: null, can_fill: false, asked, records: [],
  topics: [{ key: "backups", title_es: "Copias de seguridad", title_en: "Backups" }, { key: "mfa", title_es: "Doble factor", title_en: "MFA" }], reusable: { previous: 0, file: 0 }, ...over });
const records = [{ key: "backups", title_es: "Copias de seguridad", title_en: "Backups", policies: [], reviewed_on: null, checked_on: null, measures: [
  { framework_key: "alpha", framework_name: "Marco Alfa", code: "a.1", title_es: "Copias", title_en: null, implementation: "implemented" as const, against: ["check_fails" as const], doubts: ["no_evidence" as const] }] }];
const sent = async (requests: Request[], method = "POST") => requests.filter((r) => r.method === method).at(-1)!.json();
const open = async (name: RegExp) => {
  const row = screen.getByText(name).closest("summary")!;
  fireEvent.click(row);
  await waitFor(() => expect(row.parentElement!.querySelector(".client-body")).toBeTruthy()); // the browser says it opened a moment later
};
const show = (q: ClientQuestionnaire, more: Parameters<typeof stubApi>[0] = {}) => {
  const requests = stubApi({ ...members, [`GET ${base}/c1`]: [200, q], ...more });
  return { requests, ...renderWithProviders(<ClientQuestionnaireView org={org} questionnaireId="c1" />) };
};

it("lists the questionnaires with where each one stands", async () => {
  stubApi({ [`GET ${base}`]: [200, [{ ...names, questions: 80, answered: 12, contradicted: 0 }, { ...names, id: "c2", title: "Enviado", status: "sent", sent_on: "2026-12-21", questions: 5, answered: 5, contradicted: 2 }]] });
  renderWithProviders(<ClientQuestionnairesView org={org} />);
  const table = await screen.findByRole("region", { name: "Cuestionarios de clientes" });
  expect(within(table).getByRole("link", { name: "Alta 2027" }).getAttribute("href")).toBe("/app/client-questionnaire?org=primary&id=c1");
  expect(within(table).getByText("Vencido").closest(".badge")!.getAttribute("data-severity")).toBe("overdue");
  expect(within(table).getByText("12 de 80")).toBeTruthy();
  expect(within(table).getByText("Enviado el 21 dic 2026")).toBeTruthy();
  expect(within(table).getByText("2").closest(".badge")!.getAttribute("data-severity")).toBe("missing");
});

const sheet = (over: Partial<ReadSheet> = {}): ReadSheet => ({ name: "Preguntas", recognised: true, header_row: 1, columns: { question: 1 }, ticks: false, headings: true, sections: [], titles: [{ index: 0, label: "A · Id" }, { index: 1, label: "B · Pregunta" }, { index: 2, label: "C · Respuesta" }],
  questions: 2, answered: 0, shown: [{ reference: "", section: "", text: "¿Hacen copias?", answer: "" }], ...over });

it("brings a file only after showing what it reads, with the sheets and columns a person leaves", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`POST ${base}/read`]: [[200, { sheets: [sheet(), sheet({ name: "Otra", questions: 5 }), sheet({ name: "Portada", questions: 0, columns: {}, shown: [] })] }],
    [200, { sheets: [sheet({ columns: { question: 1, answer: 2 } }), sheet({ name: "Otra", questions: 5 })] }]], [`POST ${base}`]: [422, { detail: { code: "compliance.client_questionnaire_too_many" } }] });
  const form = vi.spyOn(FormData.prototype, "set");
  renderWithProviders(<ClientQuestionnairesView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Traer un cuestionario" }));
  const panel = within(screen.getByRole("dialog"));
  const pick = (file: File) => fireEvent.change(panel.getByLabelText("Archivo del cliente"), { target: { files: [file] } });
  pick(new File(["x"], "preguntas.pdf"));
  expect(await panel.findByText(/Solo se pueden importar ficheros .xlsx o .csv/)).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(0);
  pick(new File(["x"], "preguntas.xlsx"));
  expect(await panel.findByRole("button", { name: "Traer 7 preguntas" })).toBeTruthy();
  expect(panel.getByText("No reconocemos preguntas en esta hoja.")).toBeTruthy();
  fireEvent.click(panel.getByLabelText("Traer la hoja «Otra»"));
  expect(panel.getByRole("button", { name: "Traer 2 preguntas" })).toBeTruthy();
  const first = within(panel.getByRole("region", { name: "Preguntas" }));
  fireEvent.change(first.getByLabelText("Respuesta"), { target: { value: "2" } });
  expect(panel.getByRole<HTMLButtonElement>("button", { name: "Traer 2 preguntas" }).disabled).toBe(true); // not read with those columns yet
  fireEvent.click(first.getByRole("button", { name: "Volver a leer la hoja" }));
  await waitFor(() => expect(panel.getByRole<HTMLButtonElement>("button", { name: "Traer 2 preguntas" }).disabled).toBe(false));
  fireEvent.change(panel.getByLabelText("Cliente"), { target: { value: "Cliente SA" } });
  fireEvent.change(panel.getByLabelText("Nombre del cuestionario"), { target: { value: "Alta" } });
  fireEvent.click(panel.getByRole("button", { name: "Traer 2 preguntas" }));
  expect(await panel.findByText(/Hay más de 1.000 preguntas/)).toBeTruthy();
  const options = JSON.parse(form.mock.calls.filter(([key]) => key === "options").at(-1)![1] as unknown as string);
  expect(options).toEqual({ client: "Cliente SA", title: "Alta", due_on: null, lang: "es", sheets: [{ name: "Preguntas", header_row: 1, columns: { question: 1, answer: 2 }, headings: true }] });
});

it("keeps the preview when a reading fails, and says what may not be a question", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`POST ${base}/read`]: [[200, { sheets: [sheet({ sections: ["Hay doble factor"], ticks: true })] }], [422, { detail: { code: "import.options_invalid" } }], [200, { sheets: [sheet({ headings: false, questions: 3 })] }]] });
  renderWithProviders(<ClientQuestionnairesView org={org} />);
  fireEvent.click(await screen.findByRole("button", { name: "Traer un cuestionario" }));
  const panel = within(screen.getByRole("dialog"));
  fireEvent.change(panel.getByLabelText("Archivo del cliente"), { target: { files: [new File(["x"], "a.xlsx")] } });
  expect(await panel.findByText("1 línea puede ser un título de sección")).toBeTruthy();
  expect(panel.getByText("Hay doble factor")).toBeTruthy();
  expect(panel.getByText(/Atesta no las marca: llévate la tabla/)).toBeTruthy();
  expect(within(panel.getByLabelText("Respuesta")).getByRole<HTMLOptionElement>("option", { name: "B · Pregunta", hidden: true }).disabled).toBe(true);
  fireEvent.click(panel.getByLabelText("Son preguntas"));
  expect(await panel.findByRole("alert")).toBeTruthy();
  expect(panel.getByRole("region", { name: "Preguntas" })).toBeTruthy(); // what was read is still there
  fireEvent.change(panel.getByLabelText("Respuesta"), { target: { value: "2" } });
  fireEvent.click(panel.getByLabelText("Pegar las preguntas"));
  expect(panel.getByRole<HTMLButtonElement>("button", { name: "Traer" }).disabled).toBe(false); // the file is no longer in the way
  fireEvent.click(panel.getByLabelText("Un Excel o CSV"));
  fireEvent.change(panel.getByLabelText("Respuesta"), { target: { value: "2" } });
  const form = vi.spyOn(FormData.prototype, "set");
  fireEvent.click(panel.getByLabelText("Son preguntas"));
  expect(await panel.findByRole("button", { name: "Traer 3 preguntas" })).toBeTruthy();
  expect(JSON.stringify(form.mock.calls)).toContain(String.raw`\"columns\":{\"question\":1,\"answer\":2},\"headings\":false`);
  expect(requests.filter((r) => r.url.endsWith("/read"))).toHaveLength(3);
});

it("takes pasted questions", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`POST ${base}/pasted`]: [422, { detail: { code: "compliance.client_questionnaire_no_questions" } }] });
  renderWithProviders(<ClientQuestionnairesView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Traer un cuestionario" }));
  const panel = within(screen.getByRole("dialog"));
  fireEvent.click(panel.getByLabelText("Pegar las preguntas"));
  fireEvent.change(panel.getByLabelText("Cliente"), { target: { value: "C" } });
  fireEvent.change(panel.getByLabelText("Nombre del cuestionario"), { target: { value: "N" } });
  fireEvent.change(panel.getByLabelText("Preguntas"), { target: { value: "¿A?\n¿B?" } });
  fireEvent.click(panel.getByRole("button", { name: "Traer" }));
  expect(await panel.findByText(/No hay ninguna pregunta que leer/)).toBeTruthy();
  expect(await sent(requests)).toMatchObject({ client: "C", questions: "¿A?\n¿B?" });
});

it("saves the proposal a person accepts and goes on to the next question without an answer", async () => {
  const proposal = { source: "records" as const, value: "yes" as const, text: "Según nuestra autoevaluación.", before: null, contradicted: false, cut: false };
  const q1 = question({ topics: ["backups"], proposal, reasons: [] });
  const q2 = question({ id: "q2", text: "Explique su organización", reasons: ["no_topic", "open_question"] });
  const { requests } = show(one([q1, q2], { records }), { [`POST ${base}/c1/questions/q1/answer`]: [201, one([{ ...q1, proposal: null, answer: answered() }, q2], { records })] });
  expect(await screen.findByText("Propuesta: Sí")).toBeTruthy();
  await open(/¿Hacen copias/);
  expect(screen.getByLabelText<HTMLInputElement>("Sí").checked).toBe(true);
  expect(screen.getByText("Sale de tus registros en Atesta.")).toBeTruthy();
  expect(screen.getByText(/1 medida implantada de este tema no la tiene al día/)).toBeTruthy();
  expect(screen.getByText(/Marco Alfa · Implantada · una comprobación automática no se supera · no tiene evidencia/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Guardar y seguir" }));
  await waitFor(() => expect(document.activeElement?.textContent).toContain("Explique su organización"));
  expect(await sent(requests)).toEqual({ value: "yes", text: "Según nuestra autoevaluación." });
  expect(screen.getByLabelText<HTMLInputElement>("Solo texto").checked).toBe(true); // an explanation needs no yes or no
  expect(screen.getByText("no reconoce de qué trata la pregunta")).toBeTruthy();
});

it("keeps what is typed while the answer is being saved, and stays on that question", async () => {
  const q = question();
  const { requests } = show(one([q, question({ id: "q2", text: "Otra pregunta" })]), { [`POST ${base}/c1/questions/q1/answer`]: [201, one([{ ...q, answer: answered({ value: null, text: "Uno" }) }, question({ id: "q2", text: "Otra pregunta" })])] });
  await screen.findByText("Otra pregunta");
  await open(/¿Hacen copias/);
  fireEvent.click(screen.getByLabelText("Solo texto"));
  fireEvent.change(screen.getByLabelText("Texto para el cliente"), { target: { value: "Uno" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar y seguir" }));
  fireEvent.change(screen.getByLabelText("Texto para el cliente"), { target: { value: "Uno y dos" } });
  expect(await screen.findByRole("button", { name: "Guardar respuesta" })).toBeTruthy();
  expect(await sent(requests)).toEqual({ value: null, text: "Uno" });
  expect(screen.getByLabelText<HTMLTextAreaElement>("Texto para el cliente").value).toBe("Uno y dos");
});

it("follows a proposal that changes while the question is open", async () => {
  const says = (text: string) => one([question({ proposal: { source: "records", value: "yes", text, before: null, contradicted: false, cut: false } })]);
  show(says("Uno"), { [`GET ${base}/c1`]: [[200, says("Uno")], [200, says("Dos")]] });
  await screen.findByText("¿Hacen copias?");
  await open(/¿Hacen copias/);
  expect(screen.getByLabelText<HTMLTextAreaElement>("Texto para el cliente").value).toBe("Uno");
  window.dispatchEvent(new Event("visibilitychange")); // back to this tab: it is asked again
  await waitFor(() => expect(screen.getByLabelText<HTMLTextAreaElement>("Texto para el cliente").value).toBe("Dos"));
});

it("keeps the saved answer when an older reading arrives after it, and says when the file's text is cut", async () => {
  const q1 = question({ proposal: { source: "file", value: "yes", text: "Largo", before: null, contradicted: false, cut: true } });
  const q2 = question({ id: "q2", text: "Otra pregunta" });
  show(one([q1, q2]), { [`POST ${base}/c1/questions/q1/answer`]: [201, one([{ ...q1, proposal: null, answer: answered() }, q2])] });
  await screen.findByText("Otra pregunta");
  await open(/¿Hacen copias/);
  expect(screen.getByText(/only its first 4,000 characters/)).toBeTruthy();
  const real = globalThis.fetch;
  let late = () => {};
  vi.stubGlobal("fetch", async (input: Request) => { const answer = await real(input); if (input.method === "GET" && input.url.endsWith("/c1")) await new Promise<void>((go) => { late = go; }); return answer; });
  window.dispatchEvent(new Event("visibilitychange")); // read again, and it takes its time
  fireEvent.click(screen.getByRole("button", { name: "Guardar y seguir" }));
  expect(await screen.findByText(/Respondidas: 1 de 2/)).toBeTruthy();
  late();
  await new Promise((go) => { setTimeout(go, 50); });
  expect(screen.getByText(/Respondidas: 1 de 2/)).toBeTruthy();
});

it("keeps what was typed when another question is opened", async () => {
  show(one([question(), question({ id: "q2", text: "Otra pregunta" })]));
  await screen.findByText("Otra pregunta");
  await open(/¿Hacen copias/);
  fireEvent.change(screen.getByLabelText("Texto para el cliente"), { target: { value: "A medias" } });
  await open(/Otra pregunta/);
  expect(screen.getByLabelText<HTMLTextAreaElement>("Texto para el cliente").value).toBe("");
  await open(/¿Hacen copias/);
  expect(screen.getByLabelText<HTMLTextAreaElement>("Texto para el cliente").value).toBe("A medias");
});

it("marks an answer the records do not support, also once it is sent, and finds it with a filter", async () => {
  const against = question({ topics: ["backups"], answer: answered({ contradicted: true }) });
  show(one([question({ id: "q0", text: "Sin más", answer: answered({ value: null }) }), against], { records, status: "sent", sent_on: "2026-12-21" }));
  fireEvent.click(await screen.findByRole("button", { name: "1 por revisar" }));
  expect(screen.queryByText("Sin más")).toBeNull();
  await open(/¿Hacen copias/);
  expect(screen.getByText("Tus registros no respaldan esta respuesta.")).toBeTruthy();
  expect(screen.queryByLabelText("Texto para el cliente")).toBeNull(); // sent: read only
  expect(screen.getByText("Cada noche.")).toBeTruthy();
});

it("lets a person say what the question is about", async () => {
  const q = question();
  const { requests } = show(one([q]), { [`POST ${base}/c1/questions/q1/topic`]: [200, one([{ ...q, topics: ["mfa"], topic_chosen: true, reasons: ["no_measures"] }])] });
  await screen.findByText("¿Hacen copias?");
  await open(/¿Hacen copias/);
  const topic = screen.getByLabelText<HTMLSelectElement>("Tema de la pregunta");
  expect(topic.selectedOptions[0]!.textContent).toBe("El que reconoce Atesta: ninguno");
  fireEvent.change(topic, { target: { value: "mfa" } });
  expect(await screen.findByText("ninguna medida de tus marcos trata este tema")).toBeTruthy();
  expect(await sent(requests)).toEqual({ topic: "mfa" });
});

it("accepts at once only what it counts", async () => {
  const { requests } = show(one([question()], { reusable: { previous: 1, file: 3 } }), { [`POST ${base}/c1/answers/reuse`]: [201, { answered: 3 }] });
  fireEvent.click(await screen.findByRole("button", { name: "Aceptar las 3" }));
  await waitFor(async () => expect(await sent(requests)).toEqual({ source: "file" }));
});

it("gives it back: what is missing is said, and a person records that they sent it", async () => {
  const { requests } = show(one([question({ answer: answered({ contradicted: true }) }), question({ id: "q2" })]), { [`POST ${base}/c1/status`]: [200, one([question({ answer: answered() })], { status: "sent", sent_on: "2026-12-24" })] });
  fireEvent.click(await screen.findByRole("button", { name: "Devolver al cliente" }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText("Queda 1 pregunta sin responder. Irá en blanco.")).toBeTruthy();
  expect(panel.getByText("1 respuesta dice más que tus registros.")).toBeTruthy();
  expect(panel.getByText(/no vino de un Excel/)).toBeTruthy();
  fireEvent.change(panel.getByLabelText("Fecha de envío"), { target: { value: "2026-12-24" } });
  fireEvent.click(panel.getByRole("button", { name: "Marcar como enviado" }));
  expect(await screen.findByText(/Enviado el 24 dic 2026/)).toBeTruthy();
  expect(await sent(requests)).toEqual({ status: "sent", sent_on: "2026-12-24" });
});

it("writes the table in the client's language with nothing internal in it", () => {
  const doc = answersDocument(one([question({ answer: answered({ contradicted: true }) }), question({ id: "q2", reference: "7", proposal: { source: "records", value: "no", text: "borrador", before: null, contradicted: false, cut: false } })], { lang: "en", records }), "Synthetic Team");
  expect(doc.flat.columns).toEqual(["No.", "Question", "Answer", "Comment"]);
  expect(doc.flat.rows).toEqual([["", "¿Hacen copias?", "Yes", "Cada noche."], ["7", "¿Hacen copias?", "", ""]]);
  expect(JSON.stringify(doc)).not.toMatch(/ana@example|a\.1|borrador/);
});

it("has words in both languages for everything the API can answer", () => {
  const schemas = openapi.components.schemas;
  const g = (m: typeof es) => m.clientQuestionnaires;
  for (const m of [es, en as unknown as typeof es]) {
    expect(Object.keys(g(m).reasons).sort()).toEqual([...schemas.NoValueReason.enum].sort());
    expect(Object.keys(g(m).source).sort()).toEqual([...schemas.Source.enum].sort());
    expect(Object.keys(g(m).doc.values).sort()).toEqual([...schemas.ClientValue.enum].sort());
    expect(Object.keys(g(m).flags)).toEqual(expect.arrayContaining(schemas.Doubt.enum));
  }
});
