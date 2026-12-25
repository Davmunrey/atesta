// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlanPanel } from "@/components/plan-panel";
import { PlanView } from "@/components/plan-view";
import type { TaskProposal } from "@/lib/api/corrective-actions";
import type { Role } from "@/lib/permissions";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/components/auth-gate", () => ({ useMe: () => ({ id: "u-ana", email: "ana@example.test", memberships: [] }) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const api = "/api/v1/orgs/primary";
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const control: TaskProposal = { kind: "control", control_key: "ctl.mfa", continuity_test_id: null, title_es: "Doble factor", title_en: "Two factors", since: "2026-12-03", worsened: true, again: false,
  framework_key: "alpha", requirement_code: "op.acc.6", service_id: null, outcome: null, improvements: "" };
const test: TaskProposal = { ...control, kind: "continuity_test", control_key: null, continuity_test_id: "ct1", title_es: "Tienda", title_en: null, worsened: false, framework_key: null, requirement_code: null,
  service_id: "s1", outcome: "failed", improvements: "Automatizar el arranque." };

function show(found: TaskProposal[], role: Role = "member") {
  const requests = stubApi({ [`GET ${api}/plan`]: [200, { today: "2026-12-15", items: [], milestones: [] }], [`GET ${api}/task-proposals`]: [200, found],
    [`GET ${api}/members`]: [200, []], [`POST ${api}/task-proposals`]: [201, {}], [`POST ${api}/task-proposals/dismissals`]: [201, {}] });
  renderWithProviders(<PlanView org={org(role)} task={null} />, "en");
  return requests;
}
const sent = async (requests: Request[]) => { await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true)); return requests.find((r) => r.method === "POST")!; };

it("turns a failing control into a task with the title the person leaves", async () => {
  const requests = show([control]);
  expect(await screen.findByText("Got worse")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Measure op.acc.6" }).getAttribute("href")).toBe("/app/framework?org=primary&framework=alpha&measure=op.acc.6");
  fireEvent.click(screen.getByRole("button", { name: "Create task: Two factors" }));
  const form = within(screen.getByRole("dialog"));
  const title = form.getByLabelText<HTMLInputElement>("What has to be done");
  expect(title.value).toBe("Fix: Two factors");
  fireEvent.change(title, { target: { value: "Turn on two factors" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  const request = await sent(requests);
  expect(new URL(request.url).pathname).toBe(`${api}/task-proposals`);
  expect(await request.json()).toEqual({ control_key: "ctl.mfa", title: "Turn on two factors", detail: "", owner_user_id: null, starts_on: null, due_on: null });
});

it("starts a test's task from what the tester wrote", async () => {
  show([test]);
  expect(await screen.findByText("The test of Dec 3, 2026 failed.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Create task: Tienda" }));
  expect(within(screen.getByRole("dialog")).getByLabelText<HTMLTextAreaElement>("Detail (optional)").value).toBe("Automatizar el arranque.");
});

it("dismisses one with a reason", async () => {
  const requests = show([test]);
  fireEvent.click(await screen.findByRole("button", { name: "Dismiss: Tienda" }));
  const form = within(screen.getByRole("dialog"));
  fireEvent.change(form.getByLabelText("Why there is nothing to do"), { target: { value: "It was a drill" } });
  fireEvent.click(form.getByRole("button", { name: "Dismiss" }));
  const request = await sent(requests);
  expect(new URL(request.url).pathname).toBe(`${api}/task-proposals/dismissals`);
  expect(await request.json()).toEqual({ continuity_test_id: "ct1", title: "Improve the continuity of Tienda", note: "It was a drill" });
});

it("keeps in view the first five", async () => {
  show(Array.from({ length: 7 }, (_, n) => ({ ...control, control_key: `c${n}` })));
  expect(await screen.findByText("Show 2 more")).toBeTruthy();
});

it("shows no panel without failures, and asks nothing for an auditor", async () => {
  show([]);
  expect(await screen.findByText("Nothing is planned yet.")).toBeTruthy();
  expect(screen.queryByText("Failures without a task")).toBeNull();
  cleanup();
  const requests = show([control], "auditor");
  await screen.findByText("Nothing is planned yet.");
  expect(requests.some((r) => r.url.includes("task-proposals"))).toBe(false);
});

it("says in the task whether the control still fails", async () => {
  const task = { id: "t1", title: "Turn it on", detail: "", requirement_code: null, framework_key: null, framework_name: null, risk_id: null, risk_title: null, created_by: "u-leo", created_at: "2026-12-01T10:00:00Z",
    control_key: "ctl.mfa", control_title_es: "Doble factor", control_title_en: "Two factors", control_now: "passes", control_framework_key: "alpha", control_requirement_code: "op.acc.6", service_id: null, service_name: null,
    status: "open", owner_user_id: "u-ana", starts_on: null, due_on: null, history: [{ status: "open", owner_user_id: "u-ana", starts_on: null, due_on: null, note: "", recorded_by: "u-leo", recorded_at: "2026-12-01T10:00:00Z" }] };
  stubApi({ [`GET ${api}/tasks/t1`]: [200, task], [`GET ${api}/members`]: [200, []] });
  renderWithProviders(<PlanPanel org={org("member")} opened={{ task: "t1" }} close={() => {}} />, "en");
  expect(await screen.findByText("Passes in the last scan")).toBeTruthy();
  expect(screen.getByRole("dialog", { name: "Corrective action" })).toBeTruthy();
  // Whoever has it finishes it or hands it on; whoever gave it, or an administrator, changes it.
  expect(screen.getByRole("button", { name: "Finish: Turn it on" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Change owner or dates: Turn it on" })).toBeNull();
});
