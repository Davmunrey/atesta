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
const approval = { id: "p1", version_id: "v2", approver_name: "Management", approved_on: "2026-06-01", recorded_at: "2026-06-01T00:00:00Z" };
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
  const list = [summary({ last_test: test({ outcome: "failed" }) }), summary({ id: "s2", name: "Email", last_test: test() }), summary({ id: "s3", name: "Fax", last_test: test({ outcome: "failed" }), ended_on: "2026-01-01" })];
  expect(continuitySummary(list, "2026-12-24")).toMatchObject({ active: 2, failed: 1, problems: 1 });
  stubApi({ [`GET ${base}`]: [200, list] });
  renderWithProviders(<ContinuityView org={org("auditor")} />);
  const lead = (await screen.findByText(/service whose last test failed/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Needs action 1 service whose last test failed and 1 service with problems in its last test.");
  const table = screen.getByRole("region", { name: "Services" });
  for (const text of ["The last test failed", "The last test had problems"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(within(table).queryByText("Up to date")).toBeNull();
});

it("leads the list with what needs action and gives each service its state", async () => {
  stubApi({ [`GET ${base}`]: [200, [summary(), summary({ id: "s2", name: "Email", ...unapproved }), summary({ id: "s3", name: "ERP", next_test_on: "2026-12-01" }), summary({ id: "s4", name: "Fax", ended_on: "2026-01-01" })]] });
  renderWithProviders(<ContinuityView org={org("auditor")} />);
  const lead = (await screen.findByText(/not approved and/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Needs action 1 service not approved and 1 overdue test.");
  const table = screen.getByRole("region", { name: "Services" });
  expect(within(table).getByRole("link", { name: "Tienda" }).getAttribute("href")).toBe("/app/continuity-service?org=primary&id=s1");
  for (const text of ["Up to date", "Not approved", "Test overdue since 1 Dec 2026", "Ended on 1 Jan 2026"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(within(table).getAllByText("8 hours")).toHaveLength(4);
  expect(actions()).toEqual([]); // an auditor only reads
});

function fill(values: Record<string, string>) {
  for (const [label, value] of Object.entries(values)) fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
const answers = { Service: "Tienda", "What it is for": "Vender", "After 4 hours": "low", "After 1 day": "low", "After 3 days": "moderate", "After 1 week": "severe",
  "Longest tolerable interruption": "24", "Recovery time objective": "30", "Maximum data loss": "15", "What to do if it stops": "Restaurar", "Who leads the plan": "Marta" };

it("explains an incoherent analysis before sending it, and records it in minutes", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, []], [`POST ${base}`]: [201, detail()] });
  renderWithProviders(<ContinuityView org={org("member")} />);
  await screen.findByText("No services recorded yet.");
  fireEvent.click(screen.getByRole("button", { name: "Record a service" }));
  fill(answers);
  const save = screen.getByRole("button", { name: "Record service" });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toBe("The recovery time objective cannot be longer than the longest tolerable interruption.");
  fill({ "Recovery time objective": "8", "After 3 days": "none" });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toBe("The impact cannot go down as time passes. Check the four values.");
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fill({ "After 3 days": "moderate" });
  fireEvent.change(screen.getByLabelText("Maximum data loss: unit"), { target: { value: "minute" } });
  fireEvent.click(save);
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ name: "Tienda", purpose: "Vender", impact_4h: "low", impact_1d: "low", impact_3d: "moderate", impact_1w: "severe",
    tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 15, depends_on: "", leader: "Marta", plan: "Restaurar", plan_url: null, review_months: 12, test_months: 12, ended_on: null });
});

it("shows an auditor the analysis, the approval and each test against its objectives, with nothing to press", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<ContinuityServiceView org={org("auditor")} serviceId="s1" />);
  expect(await screen.findByText(/^Approved by Management on 1 Jun 2026/)).toBeTruthy();
  expect(screen.getByText("Recovery time: 10 hours (objective: 8 hours)").textContent).toBe("Recovery time: 10 hours (objective: 8 hours) Beyond the objective");
  expect(screen.getByText("Data loss: 60 minutes (objective: 90 minutes)").textContent).toBe("Data loss: 60 minutes (objective: 90 minutes) Within the objective");
  expect(screen.getByText("Changed: Recovery time objective and What to do if it stops")).toBeTruthy();
  expect(actions()).toEqual([]);
});

it("approves the version on screen, and only an admin may", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail({ ...unapproved, tests: [] })], [`POST ${base}/s1/approvals`]: [201, detail()] });
  const { unmount } = renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
  expect(await screen.findByText("The analysis or the plan has changed since the last approval.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record approval" })).toBeNull();
  unmount();
  renderWithProviders(<ContinuityServiceView org={org("owner")} serviceId="s1" />);
  fireEvent.change(await screen.findByLabelText("Who approves it"), { target: { value: "Management" } });
  fireEvent.click(screen.getByRole("button", { name: "Record approval" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ version_id: "v2", approver_name: "Management", approved_on: "2026-12-24" });
});

it("asks for the times measured unless it was a desk exercise, in English too", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`POST ${base}/s1/tests`]: [201, detail()] });
  renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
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
  fireEvent.click(await screen.findByRole("button", { name: "Record a test" }));
  const date = await screen.findByLabelText("Test date") as HTMLInputElement;
  expect([date.value, date.max]).toEqual(["2026-12-25", "2026-12-25"]);
});

it("saves against the version the form was opened on, and says so when someone else changed it", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`PUT ${base}/s1`]: [409, { detail: { code: "compliance.continuity_changed" } }] });
  renderWithProviders(<ContinuityServiceView org={org("member")} serviceId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/Someone changed this service while you had it open/)).toBeTruthy();
  expect((await requests.find((r) => r.method === "PUT")!.json()).version_id).toBe("v2");
});

it("puts what a service needs in the task list, linked to it", async () => {
  const item = { id: "s1", item_id: null, due_at: null, clock: null, title: "Tienda", overdue: false, due_on: null };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, kind: "continuity_untested" }, { ...item, kind: "continuity_review", overdue: true, due_on: "2026-12-01" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Run the first continuity test of “Tienda”/ })).getAttribute("href")).toBe("/app/continuity-service?org=primary&id=s1");
  expect(screen.getByText("Review the continuity of “Tienda” by 1 December 2026")).toBeTruthy();
});
