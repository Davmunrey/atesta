// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlanView } from "@/components/plan-view";
import { FromQueueProvider } from "@/components/queue-place";
import { type PlanItem, at, byMonth, byPerson, fits, isFor, join, markOf, placeOf, spanOf, titleOf } from "@/lib/plan";
import type { Role } from "@/lib/permissions";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/components/auth-gate", () => ({ useMe: () => ({ id: "u-ana", email: "ana@example.test", memberships: [] }) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const TODAY = "2026-12-15";
const api = "/api/v1/orgs/primary";
const item = (over: Partial<PlanItem> = {}): PlanItem => ({ kind: "task", title_es: "Pedir el informe", owner_user_id: "u-leo", given_by: "u-ana", due_on: "2027-01-10", may: "set", overdue: false, action_id: "t1", ...over });
const measure = (code: string, over: Partial<PlanItem> = {}) => item({ kind: "measure", action_id: null, title_es: `Measure ${code}`, code, framework_key: "alpha", framework_name: "Alpha", ...over });
const policy = item({ kind: "policy_unapproved", title_es: "Uso aceptable", action_id: null, owner_user_id: null, given_by: null, due_on: null, record: { kind: "policy", id: "p1" } });

it("joins the measures alike from four on, and leaves fewer apart", () => {
  const four = ["a", "b", "c", "d"].map((c) => measure(c));
  expect(join(four.slice(0, 3)).map((l) => l.items.length)).toEqual([1, 1, 1]);
  expect(join([...four, item(), measure("e", { due_on: "2027-02-01" }), measure("f", { owner_user_id: null })]).map((l) => l.items.length)).toEqual([4, 1, 1, 1]);
  const twins = join([item({ action_id: null }), item({ action_id: null })]);
  expect(new Set(twins.map((l) => l.key)).size).toBe(2);
});

it("groups by month with what is late first and what has no date last", () => {
  const groups = byMonth([item({ due_on: "2027-02-01" }), policy, item({ due_on: "2026-12-14" }), item({ due_on: TODAY }), item({ due_on: "2026-12-31" })], TODAY);
  expect(groups.map((g) => [g.key, g.count])).toEqual([["late", 1], ["2026-12-01", 2], ["2027-02-01", 1], ["undated", 1]]);
});

it("groups by person: whoever looks first, the others by name, nobody last", () => {
  const names: Record<string, string> = { "u-leo": "Leo", "u-eva": "Eva" };
  const groups = byPerson([policy, item(), item({ owner_user_id: "u-ana" }), item({ owner_user_id: "u-eva" })], "u-ana", (id) => names[id]!);
  expect(groups.map((g) => g.key)).toEqual(["u-ana", "u-eva", "u-leo", "none"]);
});

it("counts the last day as on time, and the week as the next seven days", () => {
  const due = (due_on: string | null) => item({ due_on });
  expect([fits(due("2026-12-14"), "late", TODAY), fits(due(TODAY), "late", TODAY), fits(due(null), "late", TODAY)]).toEqual([true, false, false]);
  expect([TODAY, "2026-12-22", "2026-12-23", "2026-12-14"].map((d) => fits(due(d), "week", TODAY))).toEqual([true, true, false, false]);
});

it("finds what I gave to somebody else, not what I kept", () => {
  expect([item(), item({ owner_user_id: "u-ana" }), item({ given_by: "u-leo" }), item({ owner_user_id: null })].map((i) => isFor(i, "given", "u-ana"))).toEqual([true, false, false, false]);
  expect([isFor(policy, "none", "u-ana"), isFor(item(), "none", "u-ana"), isFor(item(), "u-leo", "u-ana"), isFor(item(), "all", "u-ana")]).toEqual([true, false, true, true]);
});

it("places dates on the months drawn, and keeps at the edge what falls outside", () => {
  const span = spanOf([], "2027-01-31", 3); // January to March: 90 days
  expect(span).toEqual({ start: "2027-01-01", end: "2027-04-01", months: ["2027-01-01", "2027-02-01", "2027-03-01"] });
  expect([at("2027-01-01", span), at("2027-02-15", span), at("2028-01-01", span), at("2026-01-01", span)]).toEqual([0, 50, 100, 0]);
  expect(markOf(item({ starts_on: "2027-01-10", due_on: "2027-01-18" }), span)).toEqual({ left: 10, width: 10, beyond: false });
  expect(markOf(item({ since: "2026-11-01", due_on: "2027-06-01" }), span)).toEqual({ left: 0, width: 100, beyond: true });
  expect(markOf(item({ due_on: "2027-02-15" }), span)).toEqual({ left: 50, width: 0, beyond: false }); // only its date is known
  expect(markOf(item({ since: "2026-11-01", due_on: "2026-12-01" }), span)).toEqual({ left: 0, width: 0, beyond: false });
  expect(markOf(item({ starts_on: "2027-05-01", due_on: "2027-06-01" }), span)).toEqual({ left: 100, width: 0, beyond: true });
  expect(markOf(item({ due_on: null }), span)).toBeNull();
  // One month back when something from it is late, never more.
  expect(spanOf([item({ due_on: "2026-03-01" })], "2027-01-31", 3).months).toHaveLength(4);
});

it("leads each kind of work to where it is done", () => {
  const place = (over: Partial<PlanItem>) => placeOf("o", item({ action_id: null, ...over }));
  expect(placeOf("o", policy)).toBe("/app/policy?org=o&id=p1");
  expect(place({ kind: "measure", framework_key: "f", code: "op.1" })).toBe("/app/framework?org=o&framework=f&measure=op.1");
  expect(place({ kind: "corrective_action", framework_key: "f" })).toBe("/app/framework?org=o&framework=f#corrective-actions");
  expect(place({ kind: "risk_task", risk_id: "r" })).toBe("/app/risk?org=o&id=r#tasks");
  expect(place({ kind: "register_risk_review", owned_in: { kind: "risk", id: "r" } })).toBe("/app/risk?org=o&id=r");
  expect([place({ kind: "control_review" }), place({})]).toEqual(["/app/frameworks?org=o", null]);
});

it("marks as Spanish only the official titles without an English one", () => {
  expect(titleOf(measure("a"))).toEqual({ text: "Measure a", lang: "es" });
  expect(titleOf(measure("a", { title_en: "Measure a" }))).toEqual({ text: "Measure a" });
  expect(titleOf(item())).toEqual({ text: "Pedir el informe", lang: undefined }); // the customer's own words
});

const people = [{ user_id: "u-ana", email: "ana@example.test", display_name: "Ana", role: "admin" }, { user_id: "u-leo", email: "leo@example.test", display_name: "Leo", role: "member" }];
const detail = { id: "t1", title: "Pedir el informe", detail: "El de noviembre", requirement_code: null, framework_key: null, framework_name: null, risk_id: null, risk_title: null, created_by: "u-ana",
  created_at: "2026-12-01T10:00:00Z", status: "open", owner_user_id: "u-leo", starts_on: null, due_on: "2027-01-10",
  history: [{ status: "open", owner_user_id: "u-leo", starts_on: null, due_on: "2027-01-10", note: "", recorded_by: "u-ana", recorded_at: "2026-12-01T10:00:00Z" }] };
function show(items: PlanItem[], role: Role = "admin", task: string | null = null) {
  const requests = stubApi({ [`GET ${api}/plan`]: [200, { today: TODAY, items, milestones: [{ framework_key: "alpha", framework_name: "Alpha", audit_on: "2027-03-01" }] }],
    [`GET ${api}/members`]: [200, people], [`GET ${api}/tasks/t1`]: [200, detail], [`POST ${api}/tasks`]: [201, detail],
    [`POST ${api}/record-owners`]: [201, {}], [`POST ${api}/frameworks/alpha/assignments`]: [201, { assigned: 4 }] });
  renderWithProviders(<PlanView org={{ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null }} task={task} />);
  return requests;
}
const sent = async (requests: Request[]) => { await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true)); return requests.find((r) => r.method === "POST")!; };

it("says in words who has each piece and by when, and filters by what asks for attention", async () => {
  show([item(), item({ action_id: "t2", title_es: "Renovar el antivirus", owner_user_id: "u-ana", due_on: "2026-12-01", starts_on: "2026-11-01" }), policy]);
  const mine = within(await screen.findByRole("region", { name: "Me" }));
  expect(mine.getByRole("button", { name: /Renovar el antivirus.*Overdue.*Task · 1 Nov.* Dec 2026/ })).toBeTruthy();
  expect(await screen.findByRole("region", { name: "Leo" })).toBeTruthy();
  expect(screen.getByText(/Alpha on 1 Mar 2027/)).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "No owner" })).getByRole("button", { name: /Uso aceptable.*Unapproved policy · no date/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "1 overdue" }));
  expect(screen.queryByText("Pedir el informe")).toBeNull();
  expect(screen.getByRole("status").textContent).toBe("1 item");
  fireEvent.click(screen.getByRole("button", { name: "1 overdue" }));
  fireEvent.change(screen.getByLabelText("Person"), { target: { value: "given" } });
  expect(screen.getByText("Pedir el informe")).toBeTruthy();
  expect(screen.queryByText("Renovar el antivirus")).toBeNull();
  fireEvent.change(screen.getByLabelText("Group by"), { target: { value: "month" } });
  expect(within(screen.getByRole("region", { name: "January 2027" })).getByRole("button", { name: /Pedir el informe.*Leo/ })).toBeTruthy();
});

it("adds a task for a person with its start and its date", async () => {
  const requests = show([]);
  expect(await screen.findByText("Nothing is planned yet.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "New task" }));
  const form = within(screen.getByRole("form", { name: "New task" }));
  fireEvent.change(form.getByLabelText("What has to be done"), { target: { value: "Pedir el informe" } });
  await form.findByRole("option", { name: "Leo" });
  fireEvent.change(form.getByLabelText("Owner"), { target: { value: "u-leo" } });
  fireEvent.change(form.getByLabelText("Start"), { target: { value: "2027-01-02" } });
  fireEvent.change(form.getByLabelText("Due date"), { target: { value: "2027-01-10" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(await (await sent(requests)).json()).toEqual({ title: "Pedir el informe", detail: "", owner_user_id: "u-leo", starts_on: "2027-01-02", due_on: "2027-01-10" });
  await waitFor(() => expect(screen.queryByRole("form", { name: "New task" })).toBeNull());
});

it("opens a task with its history and what this person may do", async () => {
  show([item()]);
  fireEvent.click(await screen.findByRole("button", { name: /Pedir el informe/ }));
  const panel = within(await screen.findByRole("dialog", { name: "Task" }));
  expect(await panel.findByText("El de noviembre")).toBeTruthy();
  expect(panel.getAllByRole("button").map((b) => b.textContent).filter(Boolean)).toEqual(["Finish", "Change owner or dates"]);
});

it("opens the task a link names, even once it has left the plan", async () => {
  show([], "member", "t1");
  expect(await within(await screen.findByRole("dialog", { name: "Task" })).findByText("El de noviembre")).toBeTruthy();
});

it("puts somebody in charge of a record", async () => {
  const requests = show([policy]);
  fireEvent.click(await screen.findByRole("button", { name: /Uso aceptable/ }));
  const panel = within(screen.getByRole("dialog", { name: "Unapproved policy" }));
  expect(panel.getByRole("link", { name: "Open the record" }).getAttribute("href")).toBe("/app/policy?org=primary&id=p1");
  await panel.findByRole("option", { name: "Leo" });
  fireEvent.change(panel.getByLabelText("Owner"), { target: { value: "u-leo" } });
  expect(panel.queryByLabelText("Due date")).toBeNull();
  fireEvent.click(panel.getByRole("button", { name: "Save" }));
  expect(await (await sent(requests)).json()).toEqual({ kind: "policy", record_id: "p1", owner_user_id: "u-leo" });
});

it("hands on several measures at once, and never their date", async () => {
  const requests = show(["a", "b", "c", "d"].map((c) => measure(c, { owner_user_id: "u-ana", may: "hand_on" })), "member");
  fireEvent.click(await screen.findByRole("button", { name: /Alpha: 4 measures/ }));
  const panel = within(screen.getByRole("dialog", { name: "Alpha: 4 measures" }));
  expect(panel.getAllByRole("link")).toHaveLength(4);
  await panel.findByRole("option", { name: "Leo" });
  expect(panel.queryByRole("option", { name: "Ana" })).toBeNull();
  expect(panel.queryByLabelText("Due date")).toBeNull();
  fireEvent.change(panel.getByLabelText("Owner"), { target: { value: "u-leo" } });
  fireEvent.click(panel.getByRole("button", { name: "Hand over" }));
  expect(await (await sent(requests)).json()).toEqual({ requirement_codes: ["a", "b", "c", "d"], owner_user_id: "u-leo" });
});

it("only explains who can change what this person cannot", async () => {
  show([item({ ...policy, may: null }), item({ kind: "register_risk_review", action_id: null, title_es: "Impago", may: null, owned_in: { kind: "risk", id: "r1" } })], "member");
  fireEvent.click(await screen.findByRole("button", { name: /Uso aceptable/ }));
  expect(screen.getByText(/An administrator or the current owner can change/)).toBeTruthy();
  expect(screen.queryByRole("form")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: /Impago/ }));
  expect(screen.getByText("The owner is changed in the record.")).toBeTruthy();
});

it("tells an incident's deadlines apart, and a passed hour is late the same day", async () => {
  const clock = (es: string, over: Partial<PlanItem>) => item({ kind: "incident_clock", title_es: "Intrusión", action_id: null, due_on: TODAY, record: { kind: "incident", id: "i1" }, clock: { es, en: es, framework: "NIS2" }, ...over });
  show([clock("Alerta temprana", { due_at: "2026-12-15T09:00:00Z", overdue: true }), clock("Notificación", { due_at: "2026-12-15T21:00:00Z", overdue: false })]);
  expect(await screen.findByRole("button", { name: /Intrusión.*Overdue.*Alerta temprana \(NIS2\) · until 15 Dec 2026, 0?9:00/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /^Intrusión ?Notificación \(NIS2\)/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: "1 overdue" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "1 due this week" })).toBeTruthy();
});

it("goes back to everyone when the chosen person has nothing left", async () => {
  const requests = stubApi({ [`GET ${api}/plan`]: [[200, { today: TODAY, items: [policy, item({ kind: "supplier_review", action_id: null, title_es: "Nube", record: { kind: "supplier", id: "s1" } })], milestones: [] }], [200, { today: TODAY, items: [policy], milestones: [] }]],
    [`GET ${api}/members`]: [200, people], [`POST ${api}/record-owners`]: [201, {}] });
  renderWithProviders(<PlanView org={{ organization_id: "primary", organization_name: "Synthetic Team", role: "admin", access_expires_on: null, closure_erase_after: null }} task={null} />);
  await screen.findByRole("option", { name: "Leo" });
  fireEvent.change(screen.getByLabelText("Person"), { target: { value: "u-leo" } });
  expect(screen.queryByText("Uso aceptable")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Nube/ }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));
  await sent(requests);
  expect(await screen.findByText("Uso aceptable")).toBeTruthy();
  expect((screen.getByLabelText("Person") as HTMLSelectElement).value).toBe("all");
});

it("lets a member who gave a task finish or drop it, and links its measure to its own page", async () => {
  const requests = stubApi({ [`GET ${api}/plan`]: [200, { today: TODAY, items: [], milestones: [] }], [`GET ${api}/members`]: [200, people],
    [`GET ${api}/tasks/t1`]: [200, detail], [`GET ${api}/tasks/t2`]: [200, { ...detail, id: "t2", framework_key: "alpha", framework_name: "Alpha", requirement_code: "op.1" }], [`POST ${api}/tasks/t1/close`]: [201, detail] });
  const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "member" as const, access_expires_on: null, closure_erase_after: null };
  const { unmount } = renderWithProviders(<PlanView org={org} task="t1" />); // Ana added it, Leo has it
  fireEvent.click(await screen.findByRole("button", { name: "Finish: Pedir el informe" }));
  fireEvent.click(screen.getByLabelText("Dropped"));
  fireEvent.change(screen.getByLabelText("What was done, or why it was dropped"), { target: { value: "Ya no hace falta" } });
  fireEvent.click(within(screen.getByLabelText("Dropped").closest("form")!).getByRole("button", { name: "Finish" }));
  expect(await (await sent(requests)).json()).toEqual({ outcome: "dropped", note: "Ya no hace falta" });
  unmount();
  renderWithProviders(<PlanView org={org} task="t2" />);
  expect((await screen.findByRole("link", { name: "op.1" })).getAttribute("href")).toBe("/app/framework?org=primary&framework=alpha&measure=op.1");
  expect(screen.queryByRole("button", { name: /^Close:/ })).toBeNull(); // an action of a framework is not hers to close
});

it("keeps what somebody is writing when a refresh fails", async () => {
  const requests = stubApi({ [`GET ${api}/plan`]: [[200, { today: TODAY, items: [item()], milestones: [] }], [502, {}]], [`GET ${api}/members`]: [200, people], [`GET ${api}/tasks/t1`]: [[200, detail], [502, {}]] });
  renderWithProviders(<PlanView org={{ organization_id: "primary", organization_name: "Synthetic Team", role: "admin", access_expires_on: null, closure_erase_after: null }} task="t1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Finish: Pedir el informe" }));
  fireEvent.change(screen.getByLabelText("What was done, or why it was dropped"), { target: { value: "Una nota larga" } });
  const before = requests.length;
  fireEvent(window, new Event("visibilitychange")); // back from another tab: both ask again
  await waitFor(() => expect(requests.length).toBeGreaterThan(before + 1));
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect((screen.getByLabelText("What was done, or why it was dropped") as HTMLTextAreaElement).value).toBe("Una nota larga");
  expect(screen.getByRole("region", { name: "Leo" })).toBeTruthy();
});

it("says in the row what it is and that it is overdue", async () => {
  show([item({ due_on: "2026-12-01" })], "admin", null);
  expect(await screen.findByRole("button", { name: /Pedir el informe.*Overdue.*Task · until 1 Dec 2026/ })).toBeTruthy();
});

it("offers the next task of the queue beside a finished one, never beside one still open", async () => {
  stubApi({ [`GET ${api}/plan`]: [200, { today: TODAY, items: [], milestones: [] }], [`GET ${api}/members`]: [200, people],
    [`GET ${api}/tasks/t1`]: [200, detail], [`GET ${api}/tasks/t2`]: [200, { ...detail, id: "t2", status: "closed" }] });
  const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "admin" as const, access_expires_on: null, closure_erase_after: null };
  const plan = (task: string) => <FromQueueProvider value={{ open: () => {}, next: { key: "n", href: "/app/org", text: "Another" }, visit: 0 }}><PlanView org={org} task={task} /></FromQueueProvider>;
  const { unmount } = renderWithProviders(plan("t1"));
  await screen.findByRole("button", { name: "Finish: Pedir el informe" });
  expect(screen.queryByRole("link", { name: "Next task" })).toBeNull();
  unmount();
  renderWithProviders(plan("t2"));
  expect(await screen.findByRole("link", { name: "Next task" })).toBeTruthy();
});
