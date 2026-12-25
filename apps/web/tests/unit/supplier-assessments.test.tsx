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
const show = (ui: React.ReactNode) => renderWithProviders(ui);
const TOKEN = "t".repeat(43);

const questions = [
  { kind: "control" as const, text: "¿Segundo factor?", help: "", topic: "Access", weight: 3 as const },
  { kind: "control" as const, text: "¿Copias de seguridad?", help: "", topic: "Continuity", weight: 1 as const },
  { kind: "open" as const, text: "¿Dónde están los datos?", help: "", topic: "", weight: 1 as const },
];
const risk: SupplierRisk = { criticality: "critical", personal_data: true, exposure: 4, gap_percent: 75, gap_level: 4, raised_by_essential: false, score: 16, level: "very_high", contributions: [{ question: 1, percent: 75 }] };
const assessment = (over: Partial<SupplierAssessment> = {}): SupplierAssessment => ({
  id: "a1", supplier_id: "s1", supplier_name: "Example Cloud", supplier_active: true, questionnaire_title: "Seguridad del servicio", status: "answered", answer_by: "2027-01-07",
  created_at: "2026-12-01T10:00:00Z", submitted_at: "2026-12-20T10:00:00Z", level: null, intro: "", questions, evaluation: null, followups: [],
  response: { full_name: "Luis Gil", email: "luis@nube.example", submitted_at: "2026-12-20T10:00:00Z", answers: [
    { question: 1, value: "no", comment: "<img src=x onerror=alert(1)> **pronto**", document_url: null },
    { question: 2, value: "yes", comment: "", document_url: "https://docs.nube.example/backup.pdf" },
    { question: 3, value: null, comment: "Madrid", document_url: null }] }, ...over,
});

it("explains the risk and shows the supplier's text and links as untrusted", async () => {
  stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, assessment()], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk] });
  const { container } = show(<AssessmentView org={org("auditor")} assessmentId="a1" />);
  expect(await screen.findByText("Exposure 4 × gaps 4 = 16 out of 16")).toBeTruthy();
  expect(screen.getByText("Criticality “Critical” (3), plus 1 because it handles personal data.")).toBeTruthy();
  expect(screen.getByText(/^75% of what applies is not covered\.$/)).toBeTruthy();
  expect(screen.getByText("Question 1. ¿Segundo factor?")).toBeTruthy();
  expect(screen.getByText("<img src=x onerror=alert(1)> **pronto**")).toBeTruthy();
  expect(container.querySelector("img")).toBeNull();
  const link = screen.getByRole("link", { name: "Document at docs.nube.example" });
  expect(link.getAttribute("rel")).toContain("noreferrer");
  expect(link.parentElement!.textContent).toContain("Grulla has not checked this link.");
  expect(screen.queryByRole("button")).toBeNull(); // an auditor only reads
});

it("shows a link the browser cannot read as text, and the rest stays usable", async () => {
  const broken = assessment();
  broken.response!.answers[1]!.document_url = "https://a:99999";
  stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, broken], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk] });
  show(<AssessmentView org={org("auditor")} assessmentId="a1" />);
  expect(await screen.findByText("https://a:99999")).toBeTruthy();
  expect(screen.queryByRole("link", { name: /^Documento en/ })).toBeNull();
  expect(screen.getByText("Madrid")).toBeTruthy();
});

it("recomputes the risk with a correction and records it with the review", async () => {
  const done = assessment({ status: "evaluated", level: "medium", evaluation: { ...risk, id: "e1", level: "medium", score: 4, gap_level: 1, outdated: false, recorded_at: "2026-12-24T12:00:00Z",
    corrections: [{ question: 1, value: "yes", reason: "Visto en la reunión" }], contributions: [] } });
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [[200, assessment()], [200, done]], [`POST ${base}/supplier-assessments/a1/risk`]: [[200, risk], [200, { ...risk, level: "medium", score: 4, gap_level: 1, contributions: [] }]],
    [`POST ${base}/supplier-assessments/a1/evaluations`]: [201, done] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Correct Question 1" }));
  fireEvent.change(screen.getByLabelText("Value you accept"), { target: { value: "yes" } });
  const reason = screen.getByLabelText("Reason") as HTMLInputElement;
  expect(reason.required).toBe(true);
  expect(reason.form).toBe(screen.getByRole("form", { name: "Evaluate" })); // the reason is checked with the review
  fireEvent.change(reason, { target: { value: "Visto en la reunión" } });
  expect(await screen.findByText("Risk with 1 correction")).toBeTruthy();
  await waitFor(() => expect(screen.getByText("Exposure 4 × gaps 1 = 4 out of 16")).toBeTruthy());
  fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "acceptable" } });
  fireEvent.change(screen.getByLabelText(/^What happens if this supplier fails or has an incident/), { target: { value: "Sin correo" } });
  fireEvent.click(screen.getByRole("button", { name: "Record the evaluation" }));
  expect(await screen.findByText("Evaluation recorded as a supplier review and as evidence.")).toBeTruthy();
  expect(await requests.find((r) => r.url.endsWith("/evaluations"))!.json()).toEqual({ reviewed_on: "2026-12-24", outcome: "acceptable", impact: "Sin correo", measures: "",
    corrections: [{ question: 1, value: "yes", reason: "Visto en la reunión" }] });
  expect(screen.getByText("Accepted: Yes. Visto en la reunión")).toBeTruthy();
  expect(screen.queryByRole("form", { name: "Evaluate" })).toBeNull();
});

it("drops unsaved corrections when evaluating again is cancelled", async () => {
  const done = assessment({ status: "evaluated", level: "very_high", evaluation: { ...risk, id: "e1", outdated: true, recorded_at: "2026-12-22T12:00:00Z", corrections: [] } });
  stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, done], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  expect(await screen.findByText(/The criticality or the personal data in the record changed after the last evaluation/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Evaluate again" }));
  fireEvent.click(screen.getByRole("button", { name: "Correct Question 1" }));
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "borrador" } });
  fireEvent.click(within(screen.getByRole("form", { name: "Evaluate" })).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByText(/borrador/)).toBeNull();
});

it("adds what is pending from an answer, with its question", async () => {
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, assessment()], [`POST ${base}/supplier-assessments/a1/risk`]: [200, risk], [`GET ${base}/members`]: [200, []], [`POST ${base}/suppliers/s1/followups`]: [201, []] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Add a follow-up Question 1" }));
  fireEvent.change(screen.getByLabelText("What is missing"), { target: { value: "Activar el segundo factor" } });
  fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2027-02-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/followups"))).toBe(true));
  expect(await requests.find((r) => r.url.endsWith("/followups"))!.json()).toEqual({ title: "Activar el segundo factor", detail: "", assessment_id: "a1", question: 1, owner_user_id: null, due_on: "2027-02-01" });
});

it("shows a new link once and asks before cancelling", async () => {
  const waiting = assessment({ status: "late", response: null, submitted_at: null });
  const link = `https://app.example.com/supplier-questionnaire#token=${TOKEN}`;
  const requests = stubApi({ [`GET ${base}/supplier-assessments/a1`]: [200, waiting], [`POST ${base}/supplier-assessments/a1/link`]: [201, { ...waiting, status: "waiting", link }],
    [`POST ${base}/supplier-assessments/a1/cancel`]: [200, { ...waiting, status: "cancelled" }] });
  show(<AssessmentView org={org("owner")} assessmentId="a1" />);
  const by = await screen.findByLabelText("Answer date") as HTMLInputElement;
  expect([by.min, by.max, by.value]).toEqual(["2026-12-25", "2027-03-24", "2027-01-07"]);
  fireEvent.click(screen.getByRole("button", { name: "Create new link" }));
  expect((await screen.findByLabelText("Link for the supplier") as HTMLInputElement).value).toBe(link);
  fireEvent.click(screen.getByRole("button", { name: "Cancel the questionnaire" }));
  expect(requests.some((r) => r.url.endsWith("/cancel"))).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Cancel the questionnaire" })).getByRole("button", { name: "Cancel the questionnaire" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/cancel"))).toBe(true));
});

it("asks for a questionnaire first, and offers only the ones in use", async () => {
  const supplier = { id: "s1", ended_on: null, risk: "high", risk_outdated: false } as Supplier;
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, []] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  expect((await screen.findByRole("link", { name: "Create a questionnaire" })).getAttribute("href")).toBe("/app/supplier-questionnaire?org=primary");
  expect(screen.getByText("High risk")).toBeTruthy();
  cleanup();
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q, { ...q, id: "q2", title: "Viejo", retired: true }]] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Send a questionnaire" }));
  expect(within(screen.getByLabelText("Questionnaire")).getAllByRole("option").map((o) => o.textContent)).toEqual(["In use"]);
});

it("keeps the link in the panel until its own button closes it, and then starts again", async () => {
  const supplier = { id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier;
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  const link = `https://app.example.test/supplier-questionnaire#token=${TOKEN}`;
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]],
    [`POST ${base}/suppliers/s1/assessments`]: [201, { ...assessment(), link }] });
  show(<SupplierAssessments supplier={supplier} org={org("owner")} />);
  const send = await screen.findByRole("button", { name: "Send a questionnaire" });
  fireEvent.click(send);
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect((await screen.findByLabelText("Link for the supplier") as HTMLInputElement).value).toBe(link);
  expect(screen.queryByLabelText("Questionnaire")).toBeNull();
  const panel = screen.getByRole("dialog", { name: "Send a questionnaire" });
  fireEvent(panel, new Event("cancel", { cancelable: true })); // Escape
  fireEvent.click(panel); // the backdrop
  expect(screen.getByLabelText("Link for the supplier")).toBeTruthy();
  fireEvent.click(within(panel).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(send);
  expect(screen.queryByLabelText("Link for the supplier")).toBeNull();
  expect(screen.getByLabelText("Questionnaire")).toBeTruthy();
});

it("opens again with a link that arrives after the panel was closed, and asks nothing about it", async () => {
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]] });
  const stubbed = globalThis.fetch;
  let answer = () => {};
  vi.stubGlobal("fetch", vi.fn((request: Request) => request.method !== "POST" ? stubbed(request) : new Promise<Response>((resolve) => {
    answer = () => resolve(Response.json({ ...assessment(), link: `https://app.example.test/#token=${TOKEN}` }, { status: 201 }));
  })));
  show(<SupplierAssessments supplier={{ id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Send a questionnaire" }));
  fireEvent.input(screen.getByLabelText("Answer date"), { target: { value: "2027-01-10" } });
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  await waitFor(() => expect((screen.getByRole("button", { name: "Create link" }) as HTMLButtonElement).disabled).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  answer();
  expect(await screen.findByLabelText("Link for the supplier")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Discard" })).toBeNull();
});

it("keeps the link while the questionnaires behind it change", async () => {
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  const requests = stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [[200, [q]], [200, []]],
    [`POST ${base}/suppliers/s1/assessments`]: [201, { ...assessment(), link: `https://app.example.test/#token=${TOKEN}` }] });
  show(<SupplierAssessments supplier={{ id: "s1", ended_on: null, risk: null, risk_outdated: false } as Supplier} org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Send a questionnaire" }));
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByLabelText("Link for the supplier")).toBeTruthy();
  focusManager.setFocused(false);
  focusManager.setFocused(true); // back from the mail: a colleague retired the last one in use
  expect(await screen.findByRole("link", { name: "Create a questionnaire", hidden: true })).toBeTruthy();
  expect(requests.filter((r) => r.url.endsWith("/supplier-questionnaires"))).toHaveLength(2);
  expect(screen.getByLabelText("Link for the supplier")).toBeTruthy();
  focusManager.setFocused(undefined);
});

it("offers to send nothing to who may not, or once the relationship ended", async () => {
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 1 };
  for (const [role, ended_on] of [["member", null], ["auditor", null], ["owner", "2026-12-01"]] as const) {
    const requests = stubApi({ [`GET ${base}/suppliers/s1/assessments`]: [200, []], [`GET ${base}/supplier-questionnaires`]: [200, [q]] });
    show(<SupplierAssessments supplier={{ id: "s1", ended_on, risk: null, risk_outdated: false } as Supplier} org={org(role)} />);
    expect(await screen.findByText("No questionnaires have been sent yet.")).toBeTruthy();
    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Send a questionnaire" })).toBeNull();
    cleanup();
  }
});

it("writes a questionnaire from the template, reorders it and saves it", async () => {
  const go = vi.spyOn(navigation, "goTo").mockImplementation(() => {});
  const requests = stubApi({ [`POST ${base}/supplier-questionnaires`]: [201, { id: "q9" }] });
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Use the template" }));
  const rows = () => screen.getAllByRole("button", { name: /^Question \d+/ });
  expect(rows()).toHaveLength(16);
  expect(screen.queryByLabelText("Question text")).toBeNull(); // one line each until one is opened
  fireEvent.click(rows()[0]!);
  fireEvent.click(rows()[1]!);
  expect(screen.getAllByLabelText("Question text")).toHaveLength(1); // only the one being edited
  expect(rows().map((r) => r.getAttribute("aria-expanded")).slice(0, 3)).toEqual(["false", "true", "false"]);
  fireEvent.click(rows()[0]!);
  fireEvent.click(screen.getByRole("button", { name: "Move down question 1" }));
  fireEvent.click(rows()[2]!);
  fireEvent.click(screen.getByRole("button", { name: "Remove question 3" }));
  expect(document.activeElement).toBe(rows()[2]);
  fireEvent.click(screen.getByRole("button", { name: "Save questionnaire" }));
  await waitFor(() => expect(go).toHaveBeenCalledWith("/app/supplier-questionnaire?org=primary&id=q9"));
  const body = await requests[0]!.json();
  const s = starter.questions;
  expect(body.questions).toEqual([s[1], s[0], ...s.slice(3)]);
  expect(body.retired).toBe(false);
});

it("holds as many questions as the interface states", () => {
  expect(starter.questions).toHaveLength(16);
});

it("opens the question with no text instead of saving", () => {
  const requests = stubApi({});
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Use the template" }));
  fireEvent.click(screen.getByRole("button", { name: /^Question 2/ }));
  fireEvent.change(screen.getByLabelText("Question text"), { target: { value: " " } });
  fireEvent.click(screen.getByRole("button", { name: /^Question 2.*No text/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save questionnaire" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Question text"));
  expect(screen.getByRole("alert").textContent).toBe("Question 2 has no text.");
  expect(requests).toHaveLength(0);
});

it("needs a question that can be scored", async () => {
  stubApi({});
  show(<QuestionnaireView org={org("owner")} questionnaireId={null} />);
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
  fireEvent.click(within(first).getByLabelText("Partly"));
  const why = screen.getByLabelText("Explain what is missing for question 1") as HTMLTextAreaElement;
  expect(why.required).toBe(true);
  fireEvent.change(why, { target: { value: "Falta el acceso remoto" } });
  cleanup(); // a reload of the same tab
  renderWithProviders(<SupplierAnswers />);
  expect((await screen.findByLabelText("Explain what is missing for question 1") as HTMLTextAreaElement).value).toBe("Falta el acceso remoto");
  fireEvent.click(within(screen.getByRole("group", { name: "2. ¿Copias de seguridad?" })).getByLabelText("Yes"));
  fireEvent.change(screen.getByLabelText("3. ¿Dónde están los datos?"), { target: { value: "Madrid" } });
  expect(screen.getByText("3 answered of 3")).toBeTruthy();
  const extra = screen.getByText("Add a comment or a document").closest("details")!; // folded: it is optional
  expect(extra.open).toBe(false);
  expect(within(extra).getByLabelText("Comment (optional) for question 2")).toBeTruthy();
  fireEvent.change(within(extra).getByLabelText("Link (https)"), { target: { value: "http://sin-cifrar.example" } });
  fireEvent.invalid(within(extra).getByLabelText("Link (https)"));
  expect(extra.open).toBe(true); // the browser can only point at a field that shows
  fireEvent.change(within(extra).getByLabelText("Link (https)"), { target: { value: "" } });
  expect(extra.open).toBe(true);
  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Luis Gil" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "luis@nube.example" } });
  fireEvent.click(screen.getByRole("button", { name: "Send answers" }));
  expect(await screen.findByText(/Synthetic Team now has your answers/)).toBeTruthy();
  expect(await requests.at(-1)!.json()).toEqual({ token: TOKEN, full_name: "Luis Gil", email: "luis@nube.example", answers: [
    { question: 1, value: "partial", comment: "Falta el acceso remoto", document_url: null }, { question: 2, value: "yes", comment: "", document_url: null }, { question: 3, value: null, comment: "Madrid", document_url: null }] });
  expect(window.sessionStorage.getItem(DRAFT_KEY)).toBeNull();
  expect(requests.every((r) => !r.url.includes(TOKEN))).toBe(true);
});

it("never offers another link's draft", async () => {
  window.sessionStorage.setItem(ASSESSMENT_KEY, TOKEN);
  window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ token: "other", full_name: "Otra person", email: "", answers: questions.map(() => ({ value: "no", comment: "x", document_url: "" })) }));
  window.history.replaceState(null, "", "/supplier-questionnaire");
  stubApi({ "POST /api/v1/supplier-assessment/link": [200, publicLink] });
  renderWithProviders(<SupplierAnswers />);
  expect((await screen.findByLabelText("Full name") as HTMLInputElement).value).toBe("");
});

it.each([[404, "compliance.assessment_link_invalid", /This link is not valid or was replaced by another/], [410, "compliance.assessment_closed", /no longer takes answers/],
  [410, "compliance.assessment_answered", /This questionnaire has already been answered/], [422, "request.invalid", /This link is not valid or was replaced by another/]])("says why a link cannot be used (%d %s)", async (status, code, text) => {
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
  expect((await screen.findByRole("link", { name: /Get the answer to the questionnaire “Seguridad \(Nube\)”/ })).getAttribute("href")).toBe("/app/supplier-assessment?org=primary&id=a1");
  expect(screen.getByRole("link", { name: /Evaluate the answers/ }).getAttribute("href")).toBe("/app/supplier-assessment?org=primary&id=a2");
  expect(screen.getByRole("link", { name: /from the supplier/ }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1#followups");
});

it("saves over the version it was opened with, and says when somebody else changed it", async () => {
  const url = `${base}/supplier-questionnaires/q1`;
  const q = { id: "q1", title: "In use", intro: "", questions, retired: false, recorded_at: "2026-12-01T00:00:00Z", versions: 2 };
  const requests = stubApi({ [`GET ${url}`]: [200, q], [`PUT ${url}`]: [[200, { ...q, versions: 3 }], [409, { detail: { code: "compliance.questionnaire_changed" } }]] });
  show(<QuestionnaireView org={org("owner")} questionnaireId="q1" />);
  const save = await screen.findByRole("button", { name: "Save questionnaire" });
  fireEvent.click(save);
  expect(await screen.findByText("Saved.")).toBeTruthy();
  fireEvent.click(save);
  expect(await screen.findByText(/^Someone else changed this questionnaire after you opened it/)).toBeTruthy();
  const sent = await Promise.all(requests.filter((r) => r.method === "PUT").map((r) => r.json()));
  expect(sent.map((b) => b.version)).toEqual([2, 3]);
});
