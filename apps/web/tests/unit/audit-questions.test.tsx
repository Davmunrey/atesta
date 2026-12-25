// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AskQuestion, AuditQuestionsView, MeasureQuestions, QuestionsToAnswer } from "@/components/audit-questions";
import type { AuditQuestion } from "@/lib/api/audit-questions";
import type { Membership } from "@/lib/org";
import type { Role } from "@/lib/permissions";
import { renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/audit-questions";
const members = [{ user_id: "u-ana", email: "ana@example.test", display_name: "Ana", role: "member" }];
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const org = (role: Role) => ({ organization_id: "primary", organization_name: "Acme", role }) as Membership;
const question = (id: string, over: Partial<AuditQuestion> = {}): AuditQuestion => ({
  id, framework_key: "alpha", framework_name: "Alpha", requirement_code: "R1", title_es: "Copias", title_en: null,
  status: "waiting_organization", can_reply: true,
  messages: [{ turn: "question", body: `Question ${id}`, written_by: "u-audit", written_at: "2026-11-20T10:00:00Z" }], ...over,
});
const answered = (id: string, over: Partial<AuditQuestion> = {}) => question(id, { status: "waiting_auditor",
  messages: [...question(id).messages, { turn: "answer", body: "Cada noche", written_by: "u-ana", written_at: "2026-11-21T10:00:00Z" }], ...over });
const stub = (list: AuditQuestion[], later = list) => stubApi({ [`GET ${base}`]: [[200, list], [200, later]], "GET /api/v1/orgs/primary/members": [200, members],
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
  expect(await accepted.json()).toEqual({ messages_read: 2 });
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
