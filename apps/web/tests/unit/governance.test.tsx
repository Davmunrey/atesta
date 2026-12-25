// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GovernanceView } from "@/components/governance-view";
import { MeetingView } from "@/components/meeting-view";
import { ObjectiveView } from "@/components/objective-view";
import { AttentionList, useAttention } from "@/components/readiness";
import { RecordsGlance } from "@/components/records-glance";
import type { Meeting, MeetingSummary, Objective, ObjectiveSummary, ReviewFigures } from "@/lib/api/governance";
import { governanceSummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Objectives, committees, meetings and the management review (governance spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
type Role = "owner" | "member" | "auditor";
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";
const plan = { title: "Contener antes", indicator: "Horas hasta contener", unit: "hours", source: "manual" as const, framework_key: null, direction: "at_most" as const, target: 8, due_on: "2027-06-30", owner_user_id: null, check_months: 3 };
const goal = (over: Partial<ObjectiveSummary> = {}): ObjectiveSummary => ({ id: "o1", created_at: "2026-01-01T00:00:00Z", ...plan, outcome: null, outcome_note: "", last: null, on_target: null, next_check_on: "2027-03-24", ...over });
const objective = (over: Partial<Objective> = {}): Objective => ({ ...goal(), version_id: "v1", values: [], measurements: [], versions: [{ ...plan, outcome: null, outcome_note: "", recorded_at: "2026-01-01T00:00:00Z" }], ...over });
const sitting = (over: Partial<MeetingSummary> = {}): MeetingSummary => ({ id: "m1", kind: "meeting", title: "Comité de diciembre", held_on: "2026-12-20", committee_id: null, committee_name: null, cancelled: false, approval: null, decisions: 0, open_actions: 0, ...over });
const meeting = (over: Partial<Meeting> = {}): Meeting => ({ ...sitting(), version_id: "v1", attendees: "Marta\nLuis", agenda: "", minutes: "Se revisa todo.", context_changes: "", feedback: "", improvements: "", cancelled_reason: "", decision_rows: [], figures: null,
  changes: [{ fields: ["minutes"], recorded_at: "2026-12-20T10:00:00Z" }, { fields: [], recorded_at: "2026-12-01T10:00:00Z" }], ...over });
const approval = { approver_name: "Marta Ejemplo", approved_on: "2026-12-22", recorded_at: "2026-12-22T10:00:00Z" };
const figures: ReviewFigures = {
  since: "2025-12-20", first: false, generated_at: "2026-12-22T10:00:00Z", earlier_decisions: [{ title: "Comprar copias", status: "open", due_on: "2027-01-10" }, { title: "Seguir igual", status: null, due_on: null }],
  frameworks: [{ key: "alpha", name: "Marco Alfa", total: 10, assessed: 6, implemented: 4, not_applicable: 0, overdue: 1 }], actions: { open: 3, overdue: 1, closed: 2 },
  audits: [{ title: "Access", finished_on: "2026-05-01", major: 1, minor: 0, observations: 2, without_action: 1 }], incidents: { recorded: 2, closed: 1, open: 1 }, risks: [],
  suppliers: { active: 5, critical: 1, unreviewed: 2, overdue: 0 },
  continuity: [{ name: "Tienda en línea", approved: false, tested_on: "2026-11-05", outcome: "with_problems" }, { name: "Payroll", approved: true, tested_on: null, outcome: null }],
  objectives: [goal({ last: { value: 11, measured_on: "2026-12-01" }, on_target: false })],
};
const lists = (o: ObjectiveSummary[] = [], m: MeetingSummary[] = [], c: unknown[] = []) => ({ [`GET ${base}/objectives`]: [200, o], [`GET ${base}/meetings`]: [200, m], [`GET ${base}/committees`]: [200, c] }) as Record<string, [number, unknown]>;
const committee = { id: "c1", version_id: "v1", name: "Comité de seguridad", purpose: "", members: "Marta\nLuis", active: true, versions: [] };
const framework = { key: "alpha", name: "Marco Alfa", version: "1", status: "released", requirements: 3, snapshot: null };
const around: Record<string, [number, unknown]> = { [`GET ${base}/overview`]: [200, { frameworks: [framework], scans: [], evidence_count: 0, development: false }], [`GET ${base}/members`]: [200, []] };
const posted = async (requests: Request[], method = "POST") => { await waitFor(() => expect(requests.some((r) => r.method === method)).toBe(true)); return requests.find((r) => r.method === method)!; };
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("counts what is late, each objective once, and never a closed or cancelled one", () => {
  expect(governanceSummary([goal({ due_on: "2026-12-01", next_check_on: "2026-11-01" }), goal({ next_check_on: "2026-12-23" }), goal({ due_on: "2026-01-01", outcome: "dropped", on_target: false }), goal({ on_target: false }), goal({ on_target: true })],
    [sitting(), sitting({ held_on: "2026-12-24" }), sitting({ cancelled: true }), sitting({ approval })], "2026-12-24")).toEqual({ late: 1, offTarget: 1, unmeasured: 1, unapproved: 1 });
});

it("asks nothing of an organization that has recorded nothing", async () => {
  stubApi(lists());
  renderWithProviders(<GovernanceView org={org("owner")} />);
  expect(await screen.findByText("No objectives yet.")).toBeTruthy();
  expect(await screen.findByText("No committees yet. You can record meetings without one.")).toBeTruthy();
  expect(document.querySelector(".record-summary")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull(); // no form until it is asked for
});

it("shows a reader the records and nothing to press", async () => {
  stubApi(lists([goal({ last: { value: 6, measured_on: "2026-12-01" }, on_target: true }), goal({ id: "o2", title: "Cobertura", unit: "%", direction: "at_least", target: 90, last: { value: 45.3, measured_on: "2026-12-01" }, on_target: false })], [sitting({ kind: "management_review", committee_name: "Comité de seguridad", decisions: 2, open_actions: 1 })]));
  renderWithProviders(<GovernanceView org={org("auditor")} />);
  await screen.findByText("Cobertura");
  const table = screen.getByRole("heading", { name: "Objectives" }).closest("section")!;
  expect(within(table).getAllByRole("row").slice(1).map((r) => r.textContent!.replaceAll("\u00a0", " "))).toEqual([
    "Contener antesHoras hasta contener6 hours1 Dec 2026At most 8 hours30 Jun 2027On target", "CoberturaHoras hasta contener45.3%1 Dec 2026At least 90%30 Jun 2027Off target"]);
  expect(screen.getByRole("link", { name: "Comité de diciembre" }).getAttribute("href")).toBe("/app/meeting?org=primary&id=m1");
  expect(screen.getByText("Management review · Comité de seguridad")).toBeTruthy();
  expect(screen.getByText("1 open action")).toBeTruthy();
  expect(document.querySelector(".record-summary")!.textContent).toBe("Needs action 1 objective off target and 1 meeting without approved minutes.");
  expect(actions()).toEqual([]);
  expect(screen.queryByText("Committees")).toBeNull();
});

it("sets an objective people measure", async () => {
  const requests = stubApi({ ...lists(), ...around, [`POST ${base}/objectives`]: [201, objective()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Set an objective" }));
  type("What you want to achieve", "Contener antes"); type("Indicator", "Hours"); type("The target is", "at_most"); type("Target", "7.5"); type("Unit", "hours"); type("Date", "2027-06-30"); type("Measured", "3");
  fireEvent.click(screen.getByRole("button", { name: "Save objective" }));
  expect(await (await posted(requests)).json()).toEqual({ title: "Contener antes", indicator: "Hours", unit: "hours", source: "manual", framework_key: null, direction: "at_most", target: 7.5, due_on: "2027-06-30", owner_user_id: null, check_months: 3 });
});

it("sets an objective Atesta reads, asking only for the framework and the share", async () => {
  const requests = stubApi({ ...lists(), ...around, [`POST ${base}/objectives`]: [201, objective()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Set an objective" }));
  type("How it is measured", "implemented");
  expect(screen.queryByLabelText("Indicator")).toBeNull();
  await screen.findByRole("option", { name: "Marco Alfa" });
  type("What you want to achieve", "Llegar"); type("Framework", "alpha"); type("Target (%)", "90"); type("Date", "2027-06-30");
  fireEvent.click(screen.getByRole("button", { name: "Save objective" }));
  expect(await (await posted(requests)).json()).toEqual({ title: "Llegar", indicator: "Measures implemented, Marco Alfa", unit: "%", source: "implemented", framework_key: "alpha", direction: "at_least", target: 90, due_on: "2027-06-30", owner_user_id: null, check_months: null });
});

it("draws the values of an objective, takes a new one and says how it changed", async () => {
  const values = [{ value: 12, measured_on: "2026-09-01" }, { value: 11, measured_on: "2026-12-01" }];
  const versions = [{ ...plan, outcome: null, outcome_note: "", recorded_at: "2026-02-01T00:00:00Z" }, { ...plan, target: 10, outcome: null, outcome_note: "", recorded_at: "2026-01-01T00:00:00Z" }];
  const requests = stubApi({ ...around, [`GET ${base}/objectives/o1`]: [200, objective({ values, versions, measurements: [{ ...values[1]!, note: "Dos incidentes", recorded_at: "2026-12-01T00:00:00Z" }] })], [`POST ${base}/objectives/o1/measurements`]: [201, objective()] });
  renderWithProviders(<ObjectiveView org={org("member")} objectiveId="o1" />);
  expect(await screen.findByRole("img", { name: /^Horas hasta contener \(hours\)\. 1 Sept 2026 – 1 Dec 2026: 11$/ })).toBeTruthy();
  expect(screen.getByText("Dos incidentes")).toBeTruthy();
  expect(screen.getByText("Changed: Target")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Close|Change/ })).toBeNull(); // an admin's
  fireEvent.click(screen.getByRole("button", { name: "Record value" }));
  type("Value (hours)", "6");
  const form = screen.getByRole("form", { name: "Record value" });
  fireEvent.submit(form); fireEvent.submit(form); // a double click
  expect(await (await posted(requests)).json()).toEqual({ value: 6, measured_on: "2026-12-24", note: "" });
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("closes an objective with what happened, in English too", async () => {
  const requests = stubApi({ ...around, [`GET ${base}/objectives/o1`]: [200, objective()], [`POST ${base}/objectives/o1/close`]: [201, objective()] });
  renderWithProviders(<ObjectiveView org={org("owner")} objectiveId="o1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Close the objective" }));
  type("Outcome", "not_achieved"); type("What happened", "Late.");
  fireEvent.click(screen.getByRole("button", { name: "Close the objective" }));
  expect(await (await posted(requests)).json()).toEqual({ outcome: "not_achieved", note: "Late." });
});

it("prepares a review with its title, its date and the committee's people", async () => {
  const requests = stubApi({ ...lists([], [], [committee]), [`POST ${base}/meetings`]: [201, meeting()] });
  renderWithProviders(<GovernanceView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Prepare a management review" }));
  type("Date", "2027-01-15");
  await screen.findByRole("option", { name: "Comité de seguridad" });
  type("Committee", "c1");
  fireEvent.click(screen.getByRole("button", { name: "Create" }));
  expect(await (await posted(requests)).json()).toMatchObject({ kind: "management_review", title: "Management review 2026", held_on: "2027-01-15", committee_id: "c1", attendees: "Marta\nLuis" });
});

it("keeps what was typed when someone else saved first, and never saves over them", async () => {
  const requests = stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [[200, meeting()], [200, meeting({ version_id: "v2", minutes: "Lo de Ana." })]], [`PUT ${base}/meetings/m1`]: [409, { detail: { code: "compliance.meeting_changed" } }] });
  renderWithProviders(<MeetingView org={org("member")} meetingId="m1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit the minutes" }));
  for (const field of ["Reason for cancelling", "Title", "Date"]) expect(screen.queryByLabelText(field)).toBeNull(); // an admin's
  type("What was discussed", "Lo mío.");
  await waitFor(() => expect((screen.getByRole("button", { name: "Save minutes" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Save minutes" }));
  expect(await screen.findByText(/Someone else saved changes while you were writing/)).toBeTruthy();
  expect((screen.getByLabelText("What was discussed") as HTMLTextAreaElement).value).toBe("Lo mío.");
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ version_id: "v1", title: "Comité de diciembre", held_on: "2026-12-20", attendees: "Marta\nLuis", minutes: "Lo mío." });
  await waitFor(() => expect(requests.filter((r) => r.url.endsWith("/meetings/m1") && r.method === "GET").length).toBe(2));
  fireEvent.click(screen.getByRole("button", { name: "Save minutes" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "PUT").length).toBe(2));
  expect(await requests.filter((r) => r.method === "PUT")[1]!.json()).toMatchObject({ version_id: "v1" }); // still the one that was read
});

it("records decisions, turns one into work and approves the minutes", async () => {
  const row = { id: "d1", title: "Comprar copias", detail: "", recorded_at: "2026-12-20T10:00:00Z", withdrawn_at: null, action: null };
  const requests = stubApi({ ...lists(), ...around, [`GET ${base}/frameworks/alpha/register`]: [200, { items: [] }], [`GET ${base}/meetings/m1`]: [200, meeting({ decision_rows: [row] })],
    [`POST ${base}/meetings/m1/decisions/d1/action`]: [201, meeting()], [`POST ${base}/meetings/m1/approve`]: [201, meeting({ approval })] });
  renderWithProviders(<MeetingView org={org("owner")} meetingId="m1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Open corrective action “Comprar copias”" }));
  type(await screen.findByLabelText("Framework where it is corrected").then(() => "Framework where it is corrected"), "alpha"); type("Due date", "2027-02-01");
  fireEvent.click(screen.getByRole("button", { name: "Open corrective action" }));
  expect(await (await posted(requests)).json()).toEqual({ framework_key: "alpha", requirement_code: null, owner_user_id: null, starts_on: null, due_on: "2027-02-01" });
  type("Who approves it", "Marta Ejemplo");
  fireEvent.click(screen.getByRole("button", { name: "Approve the minutes" }));
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/approve"))).toBe(true));
  expect(await requests.find((r) => r.url.endsWith("/approve"))!.json()).toEqual({ version_id: "v1", decision_ids: ["d1"], approver_name: "Marta Ejemplo", approved_on: "2026-12-24", next_on: null });
});

it("does not say twice that a meeting is a management review", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ kind: "management_review", title: "Management review 2026", committee_name: "Committee" })] });
  renderWithProviders(<MeetingView org={org("auditor")} meetingId="m1" />);
  expect(await screen.findByText("Committee · 20 Dec 2026")).toBeTruthy();
});

it("says what is missing before an approval instead of offering it", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ minutes: "" })] });
  renderWithProviders(<MeetingView org={org("owner")} meetingId="m1" />);
  expect(await screen.findByText("First write the attendees and what was discussed.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Approve the minutes" })).toBeNull();
});

it("shows an auditor an approved review with the figures it kept", async () => {
  stubApi({ ...lists(), [`GET ${base}/meetings/m1`]: [200, meeting({ kind: "management_review", approval, figures: { ...figures, objectives: [...figures.objectives, goal({ id: "o2", title: "Formar", outcome: "not_achieved" })] }, decision_rows: [{ id: "d1", title: "x", detail: "", recorded_at: "2026-12-20T10:00:00Z", withdrawn_at: "2026-12-20T23:30:00Z", action: null }], improvements: "Avisar antes." })] });
  renderWithProviders(<MeetingView org={org("auditor")} meetingId="m1" />);
  const panel = (await screen.findByRole("heading", { name: "What the records say" })).closest("section")!;
  expect(panel.textContent).toContain("Since the previous review, on 20 Dec 2025. Figures fixed when the minutes were approved, on 22 Dec 2026");
  for (const text of ["Comprar copias Open by 10 Jan 2027", "Seguir igual No corrective action", "3 open (1 overdue) and 2 closed in the period", "2 recorded and 1 closed in the period; 1 open today", "5 in use, 1 critical; 2 never reviewed and 0 with an overdue review", "No risks are recorded.", "6 of 10"]) expect(panel.textContent).toContain(text);
  expect(within(panel).getByText("Tienda en línea").closest("li")!.textContent).toBe("Tienda en línea: plan not approved · tested on 5 Nov 2026: Worked with problems");
  expect(within(panel).getByText("Payroll").closest("li")!.textContent).toBe("Payroll: plan approved · not tested");
  expect(within(panel).queryByText("Off target")).toBeNull(); // kept figures carry no state of today
  expect(within(panel).getByText("Formar").closest("tr")!.textContent).toContain("Not achieved"); // but they say how it ended
  expect(screen.getByText("Withdrawn on 21 Dec 2026")).toBeTruthy(); // the day in Spain
  expect(screen.getByText("Avisar antes.")).toBeTruthy();
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Print or save as PDF", "Show the figures"]); // the second one, on phones only
  expect(document.querySelector(".page-description")!.textContent).toBe("Management review · 20 Dec 2026");
});

it("joins the home's records only once it is used", async () => {
  const quiet = { [`GET ${base}/policies`]: [200, []], [`GET ${base}/access-reviews`]: [200, []], [`GET ${base}/training-campaigns`]: [200, []], [`GET ${base}/incidents`]: [200, []], [`GET ${base}/suppliers`]: [200, []], [`GET ${base}/internal-audits`]: [200, []] } as Record<string, [number, unknown]>;
  stubApi({ ...quiet, ...lists() });
  renderWithProviders(<RecordsGlance org={org("owner")} />);
  await screen.findByText("No audits planned yet.");
  expect(screen.queryByText("Governance")).toBeNull();
  cleanup();
  stubApi({ ...quiet, ...lists([], [sitting({ approval })]) }); // meetings alone are enough
  renderWithProviders(<RecordsGlance org={org("owner")} />);
  expect((await screen.findByRole("link", { name: "Governance" })).closest("tr")!.textContent).toBe("GovernanceNothing pendingObjectives are on schedule and minutes are approved.");
});

it("links what falls due to its page", async () => {
  const item = { item_id: null, due_at: null, clock: null, overdue: true, due_on: "2026-12-01" };
  stubApi({ [`GET ${base}/routines/due`]: [200, [{ ...item, id: "o1", kind: "objective", title: "A" }, { ...item, id: "o1", kind: "objective_check", title: "A" }, { ...item, id: "m1", kind: "meeting", title: "B" }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Hold “B”/ })).getAttribute("href")).toBe("/app/meeting?org=primary&id=m1");
  expect(screen.getByRole("link", { name: /Record the value of the objective “A”/ }).getAttribute("href")).toBe("/app/objective?org=primary&id=o1");
  expect(screen.getByRole("link", { name: /Close or extend the objective “A”/ })).toBeTruthy();
});
