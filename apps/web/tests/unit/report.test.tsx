// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportView } from "@/components/report-view";
import { downloaded, renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const zero = { measures_assessed: 0, assessments_reviewed: 0, evidence_by_people: 0, evidence_by_tools: 0, policies_approved: 0, access_reviews_closed: 0,
  trainings_closed: 0, incidents_recorded: 0, incidents_closed: 0, deadlines_met: 0, suppliers_reviewed: 0, audits_concluded: 0, continuity_tests: 0, minutes_approved: 0, privacy_requests_received: 0, privacy_requests_answered: 0, processing_registers_confirmed: 0, people_joined: 0 };
const EARLIER = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"];
const at = (implemented: number[]) => [...EARLIER, "2026-11"].map((month, i) => ({ month, assessed: implemented[i]! * 2, implemented: implemented[i]!, unevidenced: Math.min(3, implemented[i]!) }));
const report = (done: Partial<typeof zero>, before: Partial<typeof zero> = {}) => ({
  month: "2026-11", joined_month: "2024-03", not_started: [], starts: "2026-10-31T23:00:00Z", ends: "2026-11-30T23:00:00Z", generated_at: "2026-11-23T12:00:00Z",
  statement: "Not a certification", status_is_current: true, done: { ...zero, ...done },
  history: EARLIER.map((month) => ({ month, done: { ...zero, ...(month === "2026-10" ? before : {}) } })),
  frameworks: [{ key: "ens", name: "ENS", status: "released", total: 73, assessed: 60, implemented: 50, partial: 6, not_implemented: 6, not_applicable: 4, to_confirm: 0,
    has_axes: true, scope_defined: true, review_on: "2026-11-20", overdue: 2, unowned_open: 0, open_by_owner: {}, last_assessed_at: null, months: at([0, 0, 5, 9, 26, 24]) }],
  actions: null, register_risks: null, risks: [], objectives: [],
  work_overdue: 0,
  due: [{ kind: "policy_unapproved", id: "p", title: "Política de uso aceptable", due_on: null, overdue: false, due_at: null, clock: null }],
});

it("shows what was done beside the month before, where measures stood and what falls due", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 40, policies_approved: 2 }, { measures_assessed: 12, incidents_closed: 1 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  const done = await screen.findByRole("region", { name: "Done in November 2026" });
  expect(within(done).getByText("Measures assessed").parentElement!.textContent).toBe("Measures assessed4012 the month before");
  expect(within(done).getByText("Incidents closed").parentElement!.textContent).toBe("Incidents closed01 the month before"); // it moved: down to none
  expect(within(done).queryByText("Closed training courses")).toBeNull(); // nothing in either month
  expect(screen.getByText("48 of 73")).toBeTruthy(); // the month's own figures, not today's 60
  expect(screen.getByText("2 fewer than the month before")).toBeTruthy();
  const trend = within(screen.getByRole("heading", { name: "Six-month trend" }).closest("section")!);
  expect(trend.getAllByRole("row").map((r) => r.textContent)).toEqual(["MonthRecorded activityImplemented, ENS", "Jun 2600", "Jul 2600", "Aug 2605", "Sept 2609", "Oct 261326", "Nov 264224"]);
  expect(screen.getByText("Record the approval of the policy “Política de uso aceptable”")).toBeTruthy();
});

const said = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling!;

it("opens with where we stand, what got worse and what needs a decision, each with its page", async () => {
  const item = (kind: string, over: object = {}) => ({ kind, id: kind, title: "t", due_on: null, overdue: false, due_at: null, clock: null, ...over });
  const risk = (over: object) => ({ id: "r", title: "ERP", method_name: "Método", accepted_on: null, review_on: null, overdue: false, incomplete: 0, levels: [], ...over });
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ incidents_recorded: 3 }, { incidents_recorded: 1 }), work_overdue: 2, risks: [risk({}), risk({ id: "r2", incomplete: 2 })],
    due: [item("policy_unapproved"), item("policy_review", { due_on: "2026-11-10", overdue: true }), item("supplier_review", { due_on: "2026-10-31", overdue: true }), item("supplier_document", { due_on: "2026-11-30" }),
      item("incident_clock", { due_at: "2026-10-31T23:30:00Z", overdue: true, clock: { es: "a", en: "b", framework: "c" } }), // in Spain it is already November
      item("meeting", { due_on: "2026-11-02", overdue: true }), item("meeting", { id: "m2", due_on: "2026-12-02" })] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "The essentials" });
  expect(said("Where we stand").textContent).toBe("ENS: 24 of 73 measures implemented, 2 fewer than the month before. 3 of them have no evidence.");
  expect([...said("What got worse").querySelectorAll("li")].map((li) => li.textContent)).toEqual(["2 measures fewer implemented in ENS", "More incidents: 3, against 1", "5 items fell overdue in the month, still open"]);
  expect(said("What needs a decision").textContent).toBe("Still to do today: approve 1 policy, approve the minutes of 1 meeting and accept 1 risk analysis.");
  expect(within(said("What needs a decision") as HTMLElement).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/app/policies?org=primary", "/app/governance?org=primary", "/app/risk-analyses?org=primary"]);
});

it("says there is nothing to decide, or no framework, instead of leaving a gap", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), frameworks: [], due: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "The essentials" });
  expect(said("Where we stand").textContent).toBe("No framework in progress. Choose one to start with.");
  expect(said("What got worse").textContent).toMatch(/^Nothing:/);
  expect(said("What needs a decision").textContent).toBe("Nothing is waiting to be approved or accepted.");
});

it("tells a company that has just started what it chose, and offers no month before it joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), joined_month: "2026-10", frameworks: [], due: [], not_started: [{ key: "ens", name: "ENS" }, { key: "nis2", name: "NIS2" }] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "The essentials" });
  expect(said("Where we stand").textContent).toBe("Chosen, with no scope or assessed measures: ENS and NIS2. Start with ENS.");
  expect(said("Where we stand").querySelector("a")!.getAttribute("href")).toBe("/app/framework?org=primary&framework=ens");
  expect(screen.getByText("Chosen, with no scope or assessed measures: ENS and NIS2.")).toBeTruthy();
  expect(said("What got worse").textContent).toMatch(/^Nothing:/); // October is there to compare with
  expect(within(screen.getByLabelText("Month")).getAllByRole("option").map((o) => o.textContent)).toEqual(["November 2026", "October 2026"]);
});

it("offers every month while it is not known when the organization joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [500, { detail: "down" }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" asked="2026-10" />);
  await screen.findByRole("alert");
  expect(within(screen.getByLabelText("Month")).getAllByRole("option")).toHaveLength(24);
});

it("compares with no earlier month in the one it joined", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ incidents_recorded: 1 }), joined_month: "2026-11", frameworks: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "The essentials" });
  expect(said("What got worse").textContent).toBe("More incidents: 1, against 0"); // what did get worse is still said
  cleanup();
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), joined_month: "2026-11", frameworks: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "The essentials" });
  expect(said("What got worse").textContent).toBe("There is no earlier month to compare with yet.");
});

it("offers one page to forward, with no title a person wrote", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ measures_assessed: 1 }), actions: { open: 2, overdue: 1, closed: 0 } }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  fireEvent.change(await screen.findByLabelText("Version"), { target: { value: "short" } });
  await screen.findByRole("heading", { name: "The essentials" });
  expect(screen.getAllByRole("heading", { level: 2 }).slice(1).map((h) => h.textContent)).toEqual(["The essentials", "Framework status", "Done in November 2026", "Risks, actions and objectives", "Signature"]);
  expect(screen.queryByText(/Política de uso aceptable/)).toBeNull();
  expect(said("Corrective actions").textContent).toBe("2 open, 1 overdue; 0 closed in the month");
  expect(said("What is due").textContent).toBe("0 coming up, 0 overdue, 1 with no date");
});

const REGISTER = { categories: [{ category: "financial", open: 2, above: 1, unevaluated: 0, review_overdue: 1 }, { category: "legal", open: 1, above: null, unevaluated: 1, review_overdue: 0 },
  { category: "operational", open: 1, above: 0, unevaluated: 0, review_overdue: 0 }, { category: "technology", open: 2, above: 0, unevaluated: 1, review_overdue: 0 }],
  above: [{ title: "Impago de Marta Ruiz", category: "financial", es: "High", en: "High", treatment: "mitigate" }], undecided: 2 };

it("shows the open risks by category, those above the limit and what awaits a decision", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), due: [], register_risks: REGISTER }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  const line = async (category: string) => (await screen.findByText(category, { selector: "strong" })).closest("li")!.textContent;
  expect(await line("Financial")).toBe("Financial: 2 open · 1 above the limit · 1 with an overdue review");
  expect(await line("Legal")).toBe("Legal: 1 open · no limit set · 1 not evaluated");
  expect(await line("Operational")).toBe("Operational: 1 open · within the limit");
  expect(await line("Technology")).toBe("Technology: 2 open · 1 not evaluated"); // the one nobody evaluated may be above it
  expect(screen.getByText("Impago de Marta Ruiz").closest("li")!.textContent).toBe("Impago de Marta Ruiz: Financial. Residual level: High. Treatment: Mitigate.");
  expect(screen.getByText("2 items above the limit await a decision.")).toBeTruthy();
  expect(said("What needs a decision").textContent).toBe("Still to do today: treat or accept 2 risks above the limit.");
  expect(said("What needs a decision").querySelector("a")!.getAttribute("href")).toBe("/app/risks?org=primary");
  fireEvent.change(screen.getByLabelText("Version"), { target: { value: "short" } });
  expect(said("Risks").textContent).toBe("6 open, 1 above the limit; 2 not evaluated, 1 with an overdue review");
  expect(screen.queryByText(/Marta Ruiz/)).toBeNull();
});

it("leaves out what the organization does not use", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 1 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("heading", { name: "Done in November 2026" });
  expect(screen.getAllByRole("heading", { level: 2 }).slice(1).map((h) => h.textContent)).toEqual(["The essentials", "Framework status", "Done in November 2026", "What is due", "Signature"]);
});

it("shows risk, corrective actions and objectives once there are any", async () => {
  const goal = { id: "o1", title: "Menos hours", indicator: "Hours", unit: "hours", source: "manual", framework_key: null, direction: "at_most", target: 8, due_on: "2099-01-01", owner_user_id: null,
    check_months: null, outcome: null, outcome_note: "", created_at: "2026-01-01T00:00:00Z", last: { value: 6.5, measured_on: "2026-11-01" }, on_target: true, next_check_on: null };
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({ measures_assessed: 1 }), status_is_current: false, actions: { open: 4, overdue: 1, closed: 2 }, objectives: [goal],
    risks: [{ id: "r1", title: "ERP", method_name: "Método", accepted_on: "2026-01-10", review_on: "2027-01-10", overdue: false, incomplete: 0, levels: [{ es: "High", en: "High", threats: 1 }, { es: "Low", en: "Low", threats: 7 }] }] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-12" asked="2026-11" />);
  expect((await screen.findByText("ERP (Método)")).closest("li")!.textContent).toBe("ERP (Método): High: 1 and Low: 7. Residual risk accepted on 10 Jan 2026; next review on 10 Jan 2027.");
  expect(screen.getByText("Closed in the month").parentElement!.textContent).toBe("Closed in the month2");
  expect(screen.getByText("At most 8 hours")).toBeTruthy();
  expect(screen.getByText("On target")).toBeTruthy();
  expect(screen.getByText(/^Assessed and implemented, at the end of the month\./)).toBeTruthy();
});

it("opens the month the email links to, also one the picker no longer offers, and ignores a bad one", async () => {
  for (const [asked, shown] of [["2026-09", "2026-09"], ["2023-01", "2023-01"], ["2027-01", "2026-11"], ["2026-13", "2026-11"]] as const) {
    const requests = stubApi({ "GET /api/v1/orgs/primary/report": [200, report({})] });
    renderWithProviders(<ReportView org={owner} initialMonth="2026-11" asked={asked} />);
    expect((screen.getByLabelText("Month") as HTMLSelectElement).value).toBe(shown);
    await screen.findByText("No activity was recorded this month.");
    expect(new URL(requests.find((r) => r.url.includes("/report"))!.url).searchParams.get("month")).toBe(shown);
    cleanup();
  }
});

it("says so when nothing happened, in English", async () => {
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...report({}), frameworks: [], due: [] }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  expect(await screen.findByText("No activity was recorded this month.")).toBeTruthy();
  expect(screen.getByText("Nothing is due.")).toBeTruthy();
});

it("downloads what the page shows (#635)", async () => {
  stubApi({ "GET /api/v1/orgs/primary/brand": [200, { name: "Consultora Norte", contact: "910 000 000", logo: null, set_at: "2026-11-01T10:00:00Z" }],
    "GET /api/v1/orgs/primary/report": [200, report({ measures_assessed: 40, policies_approved: 2 })] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  await screen.findByRole("region", { name: "Done in November 2026" });
  const md = await downloaded("md");
  expect(md.name).toBe("monthly-report-synthetic-team-2026-11.md");
  for (const text of ["# Monthly report · November 2026", "- **Measures assessed:** 40 (0 the month before)", "| ENS | 48 of 73 | 24 (2 fewer than the month before)", "“Política de uso aceptable”", "It is not a certification"]) expect(md.text).toContain(text);
  const { text } = await downloaded("csv");
  expect(text).toContain("# Synthetic Team · Generated on 23 November 2026 · Prepared with Consultora Norte · 910 000 000");
  expect(text).toContain("# Framework status: This is today's status; the change is against the end of the month before.");
  expect(text).toContain("Framework status,ENS,Measures that apply,73\r\n");
  expect(text).toContain("Framework status,ENS,Last review,2026-11-20\r\n");
  expect(text).not.toContain("has not validated");
});

it("says which frameworks are not validated, on the page and in the files", async () => {
  const month = report({});
  stubApi({ "GET /api/v1/orgs/primary/report": [200, { ...month, frameworks: month.frameworks.map((f) => ({ ...f, status: "draft" })) }] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  const said = "Grulla has not validated ENS yet: a qualified person still has to review how its requirements relate to the controls.";
  expect(await screen.findByText(said)).toBeTruthy();
  for (const kind of ["md", "csv"] as const) expect((await downloaded(kind)).text).toContain(said);
});
