// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ControlEvidence } from "@/components/control-evidence";
import { EvidenceAnswer } from "@/components/evidence-answer";
import { EvidenceRequestsView } from "@/components/evidence-requests";
import { AttentionList, useAttention } from "@/components/readiness";
import type { EvidenceRequest } from "@/lib/api/evidence-requests";
import { EVIDENCE_DRAFT_KEY, EVIDENCE_LINK_KEY } from "@/lib/evidence-link";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/components/auth-gate", () => ({ useMe: () => ({ id: "u1", memberships: [] }) }));

// Evidence asked for through a link (evidence-requests spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-25T12:00:00Z")); window.sessionStorage.clear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers(); });

const base = "/api/v1/orgs/primary";
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const TOKEN = "t".repeat(43);
const show = (ui: React.ReactNode) => renderWithProviders(ui);
const request = (over: Partial<EvidenceRequest> = {}): EvidenceRequest => ({
  id: "r1", control_key: "ctl.a", control_title_es: "Copias", control_title_en: "Backups", title: "Backup report", detail: "", expires_on: "2027-01-08",
  created_by: "u1", created_at: "2026-12-20T10:00:00Z", answer: null, ...over });
const answer = { full_name: "Luz Vega", email: "luz@provider.example", statement: "<img src=x onerror=alert(1)> **done**", reference_url: "https://docs.provider.example/a.pdf", answered_at: "2026-12-24T10:00:00Z" };
const evidence = { [`GET ${base}/controls/ctl.a/evidence`]: [200, { total: 0, items: [] }] as [number, unknown], [`GET ${base}/members`]: [200, []] as [number, unknown] };

async function openEvidence() {
  show(<ControlEvidence orgId="primary" controlKey="ctl.a" canRecord />);
  fireEvent.click(screen.getByRole("button", { name: "View evidence" }));
  return screen.findByRole("button", { name: "Ask by link" });
}

it("asks for evidence from a control and shows the link once", async () => {
  const link = `https://app.example.test/evidence#token=${TOKEN}`;
  const requests = stubApi({ ...evidence, [`GET ${base}/evidence-requests`]: [[200, []], [200, [request()]]], [`POST ${base}/controls/ctl.a/evidence-requests`]: [201, { ...request(), link }] });
  fireEvent.click(await openEvidence());
  const panel = within(screen.getByRole("dialog"));
  fireEvent.change(panel.getByLabelText("What you need"), { target: { value: "Backup report" } });
  const date = panel.getByLabelText<HTMLInputElement>("Answer date");
  expect([date.min, date.max, date.value]).toEqual(["2026-12-25", "2027-03-25", "2027-01-08"]);
  fireEvent.click(panel.getByRole("button", { name: "Create link" }));
  expect((await panel.findByLabelText<HTMLInputElement>("Link to answer")).value).toBe(link);
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ title: "Backup report", detail: "", expires_on: "2027-01-08" });
  fireEvent.click(panel.getByRole("button", { name: "Close" }));
  expect(await screen.findByText("Waiting until 8 Jan 2027")).toBeTruthy();
  expect(document.body.textContent).not.toContain(TOKEN);
});

it("shows what a stranger wrote as text, and records it as evidence only when a person says so", async () => {
  const requests = stubApi({ [`GET ${base}/evidence-requests`]: [[200, [request({ answer })]], [200, []]], [`POST ${base}/evidence-requests/r1/accept`]: [204, null] });
  const { container } = show(<EvidenceRequestsView org={org("member")} />);
  expect(await screen.findByText(answer.statement)).toBeTruthy();
  expect(container.querySelector("img")).toBeNull();
  const link = screen.getByRole("link", { name: "Document at docs.provider.example" });
  expect(link.getAttribute("rel")).toContain("noreferrer");
  expect(link.parentElement!.textContent).toContain("Grulla has not checked this link.");
  expect(screen.getByText("Control: Backups")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Record as evidence Backup report" }));
  const said = await screen.findByText(/^“Backup report” is now evidence of the control/);
  await waitFor(() => expect(document.activeElement).toBe(said)); // the row that had the focus is gone
  expect(await screen.findByText("Nothing is waiting.")).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("asks before discarding an answer or cancelling a request, and says why it failed", async () => {
  const requests = stubApi({ [`GET ${base}/evidence-requests`]: [200, [request({ answer }), request({ id: "r2", title: "Late one", expires_on: "2026-12-20" })]],
    [`POST ${base}/evidence-requests/r1/discard`]: [409, { detail: { code: "evidence.request_closed" } }], [`POST ${base}/evidence-requests/r2/discard`]: [204, null] });
  show(<EvidenceRequestsView org={org("owner")} />);
  expect(await screen.findByText("No answer by 20 Dec 2026")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Discard answer Backup report" }));
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(0);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Somebody has already decided");
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Keep it" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel request Late one" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel the request" }));
  expect(await screen.findByText("Request “Late one” cancelled.")).toBeTruthy();
  expect(await Promise.all(requests.filter((r) => r.method === "POST").map((r) => r.json()))).toEqual([{ answered: true }, { answered: false }]);
});

it("never turns a cancellation into discarding an answer that arrives meanwhile", async () => {
  const refusal: [number, unknown] = [409, { detail: { code: "evidence.request_already_answered" } }];
  const requests = stubApi({ [`GET ${base}/evidence-requests`]: [[200, [request()]], [200, [request({ answer })]]], [`POST ${base}/evidence-requests/r1/discard`]: refusal });
  show(<EvidenceRequestsView org={org("member")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel request Backup report" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel the request" }));
  expect(await screen.findByText(/Luz Vega/)).toBeTruthy(); // the answer is on the page now
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByRole("alert").textContent).toContain("already been answered");
  expect(dialog.queryByRole("button", { name: "Discard" })).toBeNull();
  await waitFor(() => expect(dialog.getByRole<HTMLButtonElement>("button", { name: "Cancel the request" }).disabled).toBe(false));
  fireEvent.click(dialog.getByRole("button", { name: "Cancel the request" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(2));
  expect(await Promise.all(requests.filter((r) => r.method === "POST").map((r) => r.json()))).toEqual([{ answered: false }, { answered: false }]);
});

it.each(["https://a:b", "https://a:99999", "https://foo%zz/"])("lets a person decide on an answer whose link is broken: %s", async (reference_url) => {
  stubApi({ [`GET ${base}/evidence-requests`]: [200, [request({ answer: { ...answer, reference_url } })]] });
  show(<EvidenceRequestsView org={org("member")} />);
  expect(await screen.findByText(reference_url)).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Document/ })).toBeNull();
  expect(screen.getByRole("button", { name: "Discard answer Backup report" })).toBeTruthy();
});

it("replaces the link of a request nobody has answered", async () => {
  const link = `https://app.example.test/evidence#token=${TOKEN}`;
  const requests = stubApi({ [`GET ${base}/evidence-requests`]: [200, [request()]], [`POST ${base}/evidence-requests/r1/link`]: [201, { ...request(), link }] });
  show(<EvidenceRequestsView org={org("member")} />);
  fireEvent.click(await screen.findByRole("button", { name: "New link Backup report" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Create link" }));
  expect((await screen.findByLabelText<HTMLInputElement>("Link to answer")).value).toBe(link);
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ expires_on: "2027-01-08" });
});

it("asks an auditor for nothing", () => {
  const requests = stubApi({});
  show(<EvidenceRequestsView org={org("auditor")} />);
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(requests).toHaveLength(0);
});

function Tasks() {
  return <AttentionList org={org("owner")} readiness={[]} items={useAttention(org("owner"), [])} />;
}

it("puts an answer to check and an unanswered request among what needs attention", async () => {
  const item = { title: "Backup report", overdue: false, due_on: null, owner_user_id: "u1", item_id: null };
  stubApi({ [`GET ${base}/routines/due`]: [200, [{ ...item, kind: "evidence_answer", id: "r1" }, { ...item, kind: "evidence_unanswered", id: "r2", title: "Late one", overdue: true, due_on: "2026-12-20" }]] });
  show(<Tasks />);
  const check = await screen.findByRole("link", { name: /Check the answer to “Backup report”/ });
  expect(check.getAttribute("href")).toBe("/app/evidence-requests?org=primary");
  expect(screen.getByRole("link", { name: /Ask again for “Late one”: nobody answered by 20 December 2026/ })).toBeTruthy();
});

const page = { organization_name: "Synthetic Team", title: "Backup report", detail: "The one of <b>November</b>", expires_on: "2027-01-08" };

it("lets somebody without an account answer once and forgets what they typed", async () => {
  window.history.replaceState(null, "", `/evidence#token=${TOKEN}`);
  const requests = stubApi({ "POST /api/v1/evidence-request/link": [200, page], "POST /api/v1/evidence-request/answer": [204, null] });
  show(<EvidenceAnswer />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Backup report");
  expect(window.location.hash).toBe("");
  expect(screen.getByText("The one of <b>November</b>")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Your answer"), { target: { value: "Restored" } });
  expect(window.sessionStorage.getItem(EVIDENCE_DRAFT_KEY)).toContain("Restored");
  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Luz Vega" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "luz@provider.example" } });
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(await screen.findByRole("heading", { name: "Answer sent" })).toBeTruthy();
  expect(await requests.at(-1)!.json()).toEqual({ token: TOKEN, full_name: "Luz Vega", email: "luz@provider.example", statement: "Restored", reference_url: null });
  expect(window.sessionStorage.getItem(EVIDENCE_DRAFT_KEY)).toBeNull();
  expect(requests.every((r) => !r.url.includes(TOKEN))).toBe(true);
});

it("recovers what this tab had typed for the same link, and never for another", async () => {
  window.sessionStorage.setItem(EVIDENCE_LINK_KEY, TOKEN);
  const draft = { token: TOKEN, full_name: "Luz", email: "", statement: "Half", reference_url: "" };
  window.sessionStorage.setItem(EVIDENCE_DRAFT_KEY, JSON.stringify(draft));
  window.history.replaceState(null, "", "/evidence");
  stubApi({ "POST /api/v1/evidence-request/link": [200, page] });
  show(<EvidenceAnswer />);
  expect((await screen.findByLabelText<HTMLTextAreaElement>("Your answer")).value).toBe("Half");
  cleanup();
  window.sessionStorage.setItem(EVIDENCE_DRAFT_KEY, JSON.stringify({ ...draft, token: "other" }));
  show(<EvidenceAnswer />);
  expect((await screen.findByLabelText<HTMLTextAreaElement>("Your answer")).value).toBe("");
});

it.each([
  [410, "evidence.request_answered", /already been answered/],
  [410, "evidence.request_link_closed", /no longer takes answers/],
  [404, "evidence.request_link_invalid", /not valid or was replaced/],
  [422, "request.invalid", /not valid or was replaced/],
])("explains a link refused with %i %s", async (status, code, text) => {
  window.history.replaceState(null, "", `/evidence#token=${TOKEN}`);
  stubApi({ "POST /api/v1/evidence-request/link": [status, { detail: { code } }] });
  show(<EvidenceAnswer />);
  expect((await screen.findByRole("alert")).textContent).toMatch(text);
  expect(screen.queryByRole("form")).toBeNull();
});
