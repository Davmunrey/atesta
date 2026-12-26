// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AskQuestion, AuditQuestionsView, MeasureQuestions, QuestionsToAnswer } from "@/components/audit-questions";
import type { AuditQuestion, AuditSample } from "@/lib/api/audit-questions";
import type { Membership } from "@/lib/org";
import type { Role } from "@/lib/permissions";
import { sampleDocument } from "@/lib/sample-document";
import { renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/audit-questions";
const members = [{ user_id: "u-ana", email: "ana@example.test", display_name: "Ana", role: "member" }];
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const org = (role: Role) => ({ organization_id: "primary", organization_name: "Acme", role }) as Membership;
const question = (id: string, over: Partial<AuditQuestion> = {}): AuditQuestion => ({
  id, framework_key: "alpha", framework_name: "Alpha", requirement_code: "R1", title_es: "Copias", title_en: null, sample_id: null,
  status: "waiting_organization", can_reply: true,
  messages: [{ turn: "question", body: `Question ${id}`, conclusion: null, written_by: "u-audit", written_at: "2026-11-20T10:00:00Z" }], ...over,
});
const answered = (id: string, over: Partial<AuditQuestion> = {}) => question(id, { status: "waiting_auditor",
  messages: [...question(id).messages, { turn: "answer", body: "Cada noche", conclusion: null, written_by: "u-ana", written_at: "2026-11-21T10:00:00Z" }], ...over });
const stub = (list: AuditQuestion[], later = list, samples: AuditSample[] = []) => stubApi({ [`GET ${base}`]: [[200, list], [200, later]], [`GET ${base}/samples`]: [200, samples], "GET /api/v1/orgs/primary/members": [200, members],
  [`POST ${base}`]: [201, question("new")], [`POST ${base}/a/messages`]: [201, answered("a")], [`POST ${base}/a/accept`]: [201, answered("a", { status: "resolved" })] });
const posted = (requests: Request[]) => waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });

it("lets an administrator answer from the side panel and names who answered", async () => {
  const requests = stub([question("a")], [answered("a")]);
  renderWithProviders(<AuditQuestionsView org={org("admin")} />);
  fireEvent.click(await screen.findByRole("button", { name: /Question a/ }));
  const panel = screen.getByRole("dialog");
  expect(within(panel).queryByRole("button", { name: "Mark as resolved" })).toBeNull();
  fireEvent.change(within(panel).getByLabelText("Your answer"), { target: { value: "Cada noche" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Send answer" }));
  expect(await (await posted(requests)).json()).toEqual({ body: "Cada noche" });
  expect(await within(panel).findByText(/Organization · Ana/)).toBeTruthy();
});

it("keeps the form away from who cannot answer, and says who can", async () => {
  stub([question("a", { can_reply: false })]);
  renderWithProviders(<AuditQuestionsView org={org("member")} />);
  fireEvent.click(await screen.findByRole("button", { name: /Question a/ }));
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.getByText("An administrator or the measure's owner answers.")).toBeTruthy();
});

it("puts what waits for the auditor first, folds the resolved and asks for no names", async () => {
  const requests = stub([question("b"), answered("a"), answered("c", { status: "resolved" })]);
  renderWithProviders(<AuditQuestionsView org={org("auditor")} />);
  const headings = (await screen.findAllByRole("heading", { level: 2 })).map((h) => h.textContent);
  expect(headings).toEqual(["Answered: review the answer", "Waiting for the organization"]);
  expect(screen.getByText("1 resolved question").closest("details")?.open).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: /Question a/ }));
  fireEvent.click(screen.getByRole("button", { name: "Mark as resolved" }));
  const accepted = await posted(requests);
  expect(accepted.url).toContain(`${base}/a/accept`);
  expect(await accepted.json()).toEqual({ messages_read: 2, conclusion: null, note: "" });
  expect(requests.some((r) => r.url.endsWith("/members"))).toBe(false);
});

it("asks about a measure and says it was sent", async () => {
  const requests = stub([]);
  renderWithProviders(<AskQuestion orgId="primary" frameworkKey="alpha" code="R1" />);
  fireEvent.click(screen.getByRole("button", { name: "Ask about R1" }));
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "¿Dónde?" } });
  fireEvent.click(screen.getByRole("button", { name: "Send question" }));
  expect(await (await posted(requests)).json()).toEqual({ framework_key: "alpha", requirement_code: "R1", body: "¿Dónde?" });
  expect(await screen.findByText("Question sent")).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("shows a measure only its own questions, and nothing to the organization without any", async () => {
  stub([question("a"), question("b", { requirement_code: "R2" }), question("c", { framework_key: "beta" })]);
  renderWithProviders(<><div data-testid="one"><MeasureQuestions orgId="primary" frameworkKey="alpha" code="R1" role="member" /></div>
    <div data-testid="none"><MeasureQuestions orgId="primary" frameworkKey="alpha" code="R9" role="member" /></div></>);
  expect(await screen.findAllByRole("button")).toHaveLength(1);
  expect(screen.getByTestId("none").textContent).toBe("");
});

it("lists in Mi trabajo only what this person can answer now", async () => {
  stub([question("a"), question("b", { can_reply: false }), answered("c")]);
  renderWithProviders(<QuestionsToAnswer org={org("member")} />);
  expect(await screen.findAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText("Question a")).toBeTruthy();
});

it("keeps a half-written answer when the auditor closes the question meanwhile", async () => {
  stub([question("a")], [answered("a", { status: "resolved" })]);
  renderWithProviders(<AuditQuestionsView org={org("admin")} />);
  fireEvent.click(await screen.findByRole("button", { name: /Question a/ }));
  const field = screen.getByLabelText<HTMLTextAreaElement>("Your answer");
  fireEvent.input(field, { target: { value: "A medias" } });
  fireEvent(window, new Event("visibilitychange")); // back from another tab: the list is read again
  await screen.findByText("The auditor marked it as resolved. Only an auditor can reopen it, with another question.");
  expect(screen.getByLabelText<HTMLTextAreaElement>(/answer/).value).toBe("A medias");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Send answer" }).disabled).toBe(true);
});

// --- the auditor's samples (#816)

const sample = (over: Partial<AuditSample> = {}): AuditSample => ({ id: "s1", framework_key: "alpha", framework_name: "Alpha", title: "First sample", reason: "What changed", method: "drawn", seed: "s1",
  population: ["R1", "R2", "R3"], created_at: "2026-11-20T10:00:00Z", question_ids: ["a", "b"], ...over });
const concluded = (id: string, conclusion: "sufficient" | "insufficient", over: Partial<AuditQuestion> = {}) => question(id, { sample_id: "s1", status: "resolved",
  messages: [...question(id).messages, { turn: "accepted", body: "No signature", conclusion, written_by: "u-audit", written_at: "2026-11-22T10:00:00Z" }], ...over });

it("keeps the measures of a sample together, says how far it is, and closes one with a conclusion", async () => {
  const requests = stub([answered("a", { sample_id: "s1" }), concluded("b", "insufficient", { requirement_code: "R2" }), question("loose")], undefined, [sample()]);
  renderWithProviders(<AuditQuestionsView org={org("auditor")} />);
  const panel = within(await screen.findByRole("region", { name: "First sample" }));
  expect(panel.getByText(/2 measures drawn from the 3 that applied/)).toBeTruthy();
  expect(panel.getByText("1 of 2 closed")).toBeTruthy();
  expect(panel.getByText("1 not enough")).toBeTruthy();
  expect(panel.getByRole("button", { name: /R2.*Not enough.*No signature/ })).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "Waiting for the organization" })).getAllByRole("listitem")).toHaveLength(1); // the loose one
  fireEvent.click(panel.getByRole("button", { name: /R1/ }));
  const side = within(screen.getByRole("dialog"));
  expect(side.queryByRole("button", { name: "Mark as resolved" })).toBeNull();
  fireEvent.click(side.getByRole("radio", { name: "Enough" }));
  fireEvent.change(side.getByLabelText("What you checked and why"), { target: { value: "Restored one copy" } });
  fireEvent.click(side.getByRole("button", { name: "Close with this conclusion" }));
  expect(await (await posted(requests)).json()).toEqual({ messages_read: 2, conclusion: "sufficient", note: "Restored one copy" });
});

it("offers the organization the sample to read, and no way to make or close one", async () => {
  stub([question("a", { sample_id: "s1" }), concluded("b", "sufficient")], undefined, [sample()]);
  renderWithProviders(<AuditQuestionsView org={org("admin")} />);
  const panel = within(await screen.findByRole("region", { name: "First sample" }));
  expect(screen.queryByRole("button", { name: "Request a sample" })).toBeNull();
  fireEvent.click(panel.getAllByRole("button", { name: /R1/ })[0]!);
  expect(within(screen.getByRole("dialog")).getByLabelText("Your answer")).toBeTruthy();
  expect(within(screen.getByRole("dialog")).queryByRole("radio")).toBeNull();
});

const inDialog = () => within(screen.getByRole("dialog"));
const pick = async (request: (form: ReturnType<typeof inDialog>) => Promise<void> | void) => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`GET ${base}/samples`]: [200, []], [`POST ${base}/samples`]: [201, sample()],
    "GET /api/v1/orgs/primary/readiness": [200, [{ key: "alpha", name: "Alpha", followed: true }, { key: "beta", name: "Beta", followed: false }]],
    "GET /api/v1/orgs/primary/frameworks/alpha/register": [200, { items: [{ code: "R1", title_es: "Copias", title_en: "Backups", assessment: null }, { code: "R2", title_es: "Personal", title_en: null, assessment: { applicability: "not_applicable" } }] }] });
  renderWithProviders(<AuditQuestionsView org={org("auditor")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Request a sample" }));
  const form = inDialog();
  fireEvent.change(await form.findByLabelText("Name of the sample"), { target: { value: "First" } });
  fireEvent.change(form.getByLabelText("Why this sample"), { target: { value: "New this year" } });
  fireEvent.change(form.getByLabelText("What you ask for"), { target: { value: "The last record" } });
  await request(form);
  fireEvent.click(form.getByRole("button", { name: "Send the request" }));
  const sent = await (await posted(requests)).json() as Record<string, unknown>;
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  return sent;
};
const common = { framework_key: "alpha", title: "First", reason: "New this year", body: "The last record" };

it("draws a sample unless the auditor says otherwise", async () => {
  expect(await pick((form) => { fireEvent.change(form.getByLabelText("How many"), { target: { value: "4" } }); })).toEqual({ ...common, size: 4 });
});

it("lets the auditor choose any measure, also one said not to apply", async () => {
  expect(await pick(async (form) => {
    fireEvent.click(form.getByRole("radio", { name: "I choose them" }));
    expect(form.getByRole<HTMLButtonElement>("button", { name: "Send the request" }).disabled).toBe(true);
    fireEvent.change(await form.findByLabelText("Search by code or title"), { target: { value: "personal" } });
    expect(form.getAllByRole("checkbox")).toHaveLength(1);
    fireEvent.click(form.getByRole("checkbox", { name: /R2.*Personal.*does not apply, they say/ }));
  })).toEqual({ ...common, requirement_codes: ["R2"] });
});

it("writes the working paper in either language, with the draw and the conclusions", () => {
  const questions = [answered("a", { sample_id: "s1" }), concluded("b", "insufficient", { requirement_code: "R2" })];
  const es = sampleDocument(sample(), questions, "Acme", "es", "UTC");
  expect(es.flat.rows).toEqual([["R1", "Copias", "Respondida", "", "", null], ["R2", "Copias", "Cerrada", "No suficiente", "No signature", { date: "2026-11-22" }]]);
  const late = questions.map((q) => ({ ...q, messages: q.messages.map((m) => m.turn === "accepted" ? { ...m, written_at: "2026-11-22T23:30:00Z" } : m) }));
  expect(sampleDocument(sample(), late, "Acme", "en", "Europe/Madrid").flat.rows[1]!.at(-1)).toEqual({ date: "2026-11-23" }); // the reader's day
  const en = sampleDocument(sample(), questions, "Acme", "en", "UTC");
  const facts = en.blocks[0] as { items: [string, string][] };
  expect(facts.items.map(([, value]) => value)).toContain("2 measures drawn at random from the 3 that applied that day, one from each group first");
  expect(facts.items).toContainEqual(["Seed of the draw", "s1"]);
  expect(facts.items).toContainEqual(["Closed", "1 of 2; 1 not enough"]);
  expect(JSON.stringify([en, es])).not.toContain("auditSample.");
});
