// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuditView } from "@/components/audit-view";
import { AuditsView } from "@/components/audits-view";
import { AttentionList, useAttention } from "@/components/readiness";
import type { Audit, AuditFinding, AuditSummary } from "@/lib/api/audits";
import { auditSummary } from "@/lib/summaries";
import { actions, renderWithProviders, stubApi } from "./render";

// Internal audits (internal-audits spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/internal-audits";
const plan = { title: "Access", scope: "Altas y bajas", criteria: "Política de accesos", frameworks: ["alpha"], auditor: "Marta", planned_on: "2027-01-10", cancelled_reason: "" };
const report = { finished_on: "2026-12-20", auditor: "Marta Ejemplo", independence: "Es externa.", conclusion: "Las bajas llegan tarde.", report_url: null, answers_due_on: null, certificate_until: null, recorded_at: "2026-12-20T00:00:00Z" };
const summary = (over: Partial<AuditSummary> = {}): AuditSummary => ({ id: "a1", kind: "internal", version_id: "v2", created_at: "2026-01-01T00:00:00Z", ...plan, report: null, major: 0, minor: 0, observations: 0, without_action: 0, to_check: 0, not_closed: 0, ...over });
const finding = (over: Partial<AuditFinding> = {}): AuditFinding => ({ id: "f1", kind: "major", title: "Cuentas sin baja", detail: "Tres cuentas activas.", recorded_at: "2026-12-01T00:00:00Z", withdrawn_at: null, action: null, state: "unanswered", followups: [], ...over });
const detail = (over: Partial<Audit> = {}): Audit => ({
  ...summary({ major: 1, without_action: 1 }), findings: [finding()],
  versions: [{ ...plan, recorded_at: "2026-02-01T00:00:00Z" }, { ...plan, planned_on: "2026-11-01", frameworks: [], recorded_at: "2026-01-01T00:00:00Z" }], ...over,
});
const framework = (key: string, name: string) => ({ key, name, version: "1", status: "released", requirements: 3, snapshot: null });
const overview = { "GET /api/v1/orgs/primary/overview": [200, { frameworks: [framework("alpha", "Marco Alfa"), framework("beta", "Marco Beta")], scans: [], evidence_count: 0, development: false }] as [number, unknown] };

it("counts what is still to be done, and nonconformities only once their audit is concluded", () => {
  expect(auditSummary([summary({ without_action: 2 }), summary({ planned_on: "2026-12-01" }), summary({ planned_on: "2026-01-01", cancelled_reason: "x" }), summary({ report, without_action: 3 })], "2026-12-24"))
    .toEqual({ planned: 2, overdue: 1, unanswered: 3, toCheck: 0 });
});

it("leads the programme with what needs action and lists each audit with its state", async () => {
  stubApi({ ...overview, [`GET ${base}`]: [200, [summary({ auditor: "" }), summary({ id: "a2", title: "Copias", planned_on: "2026-12-01" }), summary({ id: "a3", title: "Red", report, major: 1, observations: 2, without_action: 1 }), summary({ id: "a4", title: "Web", cancelled_reason: "No procede" })]] });
  renderWithProviders(<AuditsView org={org("member")} />);
  const lead = (await screen.findByText(/past its date and/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Needs action 1 audit past its date and 1 nonconformity unanswered.");
  const table = screen.getByRole("region", { name: "Audit programme" });
  expect(within(table).getByRole("link", { name: "Access" }).getAttribute("href")).toBe("/app/audit?org=primary&id=a1");
  for (const text of ["To be decided", "Planned for 10 Jan 2027", "Planned for 1 Dec 2026, not finished", "Finished on 20 Dec 2026", "Cancelled", "1 major, 0 minor and 2 observations"]) expect(within(table).getByText(text)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Plan audit" })).toBeNull(); // only an admin plans
});

it("plans an audit for the frameworks ticked", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}`]: [200, []], [`POST ${base}`]: [201, detail()] });
  renderWithProviders(<AuditsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Plan an audit" }));
  fireEvent.click(await screen.findByLabelText("Marco Beta"));
  fireEvent.change(screen.getByLabelText("Audit name"), { target: { value: "Copias" } });
  fireEvent.change(screen.getByLabelText("Planned date"), { target: { value: "2027-03-01" } });
  fireEvent.change(screen.getByLabelText("What is audited"), { target: { value: "ERP" } });
  fireEvent.change(screen.getByLabelText("What it is audited against"), { target: { value: "Policy" } });
  fireEvent.click(screen.getByRole("button", { name: "Plan audit" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ kind: "internal", title: "Copias", scope: "ERP", criteria: "Policy", auditor: "", planned_on: "2027-03-01", frameworks: ["beta"], cancelled_reason: "" });
});

it("keeps a framework the plan no longer grants when the plan changes", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ frameworks: ["gone", "alpha"] })], [`PUT ${base}/a1`]: [200, detail()] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Change the plan" }));
  await screen.findByLabelText("Marco Alfa");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(requests.some((r) => r.method === "PUT")).toBe(true));
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ frameworks: ["gone", "alpha"], version_id: "v2" });
});

it("shows an auditor a concluded audit, with nothing to press", async () => {
  const action = { id: "x", framework_key: "alpha", status: "open" as const, owner_user_id: null, due_on: "2026-12-01" };
  stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ report, findings: [finding({ action }), finding({ id: "f2", title: "Otro", withdrawn_at: "2026-12-02T00:00:00Z" })] })] });
  renderWithProviders(<AuditView org={org("auditor")} auditId="a1" />);
  expect(await screen.findByText("Las bajas llegan tarde.")).toBeTruthy();
  expect(screen.getByText("Es externa.")).toBeTruthy();
  const link = screen.getByRole("link", { name: "Corrective action" });
  expect(link.getAttribute("href")).toBe("/app/framework?org=primary&framework=alpha#corrective-actions");
  await waitFor(() => expect(link.closest("p")!.textContent).toBe("Corrective action in Marco Alfa Overdue"));
  expect(screen.getByText("Withdrawn on 2 Dec 2026")).toBeTruthy();
  expect(screen.getByText("Changed: Frameworks it covers and Planned date")).toBeTruthy();
  expect(actions()).toEqual([]);
});

it("lets a contributor record and withdraw findings, but not conclude or open actions", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail()], [`POST ${base}/a1/findings/f1/withdraw`]: [200, detail()] });
  renderWithProviders(<AuditView org={org("member")} auditId="a1" />);
  expect(await screen.findByRole("button", { name: "Record a finding" })).toBeTruthy();
  for (const name of [/Open corrective/, "Finish the audit", "Change the plan"]) expect(screen.queryByRole("button", { name })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Withdraw “Cuentas sin baja”" }));
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Withdraw" })).getByRole("button", { name: "Withdraw" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
});

it("opens a corrective action after the conclusion, in the audit's own framework", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail({ report })], "GET /api/v1/orgs/primary/members": [200, []],
    "GET /api/v1/orgs/primary/frameworks/alpha/register": [200, { items: [{ code: "op.acc.1" }] }], [`POST ${base}/a1/findings/f1/action`]: [201, detail({ report })] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Open corrective action “Cuentas sin baja”" }));
  expect((await screen.findByLabelText("Framework where it is corrected") as HTMLSelectElement).value).toBe("alpha");
  await screen.findByRole("option", { name: "op.acc.1" });
  fireEvent.change(screen.getByLabelText("Measure"), { target: { value: "op.acc.1" } });
  fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2027-02-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Open corrective action" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ framework_key: "alpha", requirement_code: "op.acc.1", owner_user_id: null, starts_on: null, due_on: "2027-02-01" });
});

it("concludes an audit, in English too", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, detail()], [`POST ${base}/a1/conclude`]: [201, detail({ report })] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Finish the audit" }));
  const form = within(screen.getByRole("dialog"));
  expect((await screen.findByLabelText("Who audited") as HTMLInputElement).value).toBe("Marta");
  fireEvent.change(screen.getByLabelText("Why they are independent of what they audited"), { target: { value: "External." } });
  fireEvent.change(screen.getByLabelText("Conclusion"), { target: { value: "Late leavers." } });
  fireEvent.click(form.getByRole("button", { name: "Finish the audit" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ finished_on: "2026-12-24", auditor: "Marta", independence: "External.", conclusion: "Late leavers.", report_url: null });
});

it("puts late audits and unanswered findings in the task list, linked to the audit", async () => {
  const item = { id: "a1", due_at: null, clock: null };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, kind: "internal_audit", item_id: null, title: "Access", overdue: true, due_on: "2026-12-01" },
    { ...item, kind: "audit_finding", item_id: "f1", title: "Cuentas sin baja", overdue: false, due_on: null }, { ...item, kind: "audit_finding", item_id: "f2", title: "Otro", overdue: false, due_on: null }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  expect((await screen.findByRole("link", { name: /Finish the internal audit “Access”, planned for 1 December 2026/ })).getAttribute("href")).toBe("/app/audit?org=primary&id=a1");
  expect(screen.getByText("Answer the nonconformity “Cuentas sin baja”")).toBeTruthy();
  expect(screen.getByText("Answer the nonconformity “Otro”")).toBeTruthy();
});

// External audits (external-audits spec).
const external = (over: Partial<Audit> = {}) => detail({ kind: "surveillance", title: "Seguimiento", findings: [], major: 0, without_action: 0, ...over });
const step = (key: string, over: object = {}) => ({ key, by: "2026-12-30", done: false, count: 0, unevidenced: 0, frameworks: [], planned_on: null, ...over });
const preparation = {
  today: "2026-12-24", since: "2026-01-15", previous: { id: "a0", title: "La anterior", kind: "certification", finished_on: "2026-01-15" },
  steps: [step("nonconformities", { count: 2, by: "2026-12-01" }), step("internal_audit", { frameworks: ["alpha"] }), step("risk_analysis", { planned_on: "2027-01-02" }),
    step("measures", { count: 1, unevidenced: 3 }), step("rehearsal", { count: 4 }), step("management_review", { done: true }), step("falls_due", { count: 1 })],
  changed: Array.from({ length: 8 }, (_, n) => ({ framework_key: "alpha", code: `m.${n}`, title_es: "Medida", title_en: n ? "Measure" : null, before: "not_implemented", now: "implemented" })),
  first_assessed: 1, new: [{ key: "suppliers", count: 2 }],
  shown: [{ key: "access_reviews", count: 4, months: 3, last_on: "2026-11-02" }, { key: "training", count: 0, months: 0, last_on: null }],
};

it("says what to have done before an external audit, what changed and what there is to show", async () => {
  stubApi({ ...overview, [`GET ${base}/a1`]: [200, external()], [`GET ${base}/a1/preparation`]: [200, preparation] });
  renderWithProviders(<AuditView org={org("member")} auditId="a1" />);
  expect(await screen.findByText("1 of 7 done")).toBeTruthy();
  await screen.findByText("None finished in this cycle for Marco Alfa.");
  for (const text of ["2 are not closed yet.", "Was due on 1 Dec 2026", "The one in force has to be reviewed by 2 Jan 2027, before the audit.", "1 measure not assessed and 3 implemented measures without evidence.",
    "4 questions left to answer.", "One is approved in this cycle.", "1 thing is late or due before the audit.", "Since “La anterior”, finished on 15 Jan 2026.", "1 measure assessed for the first time.", "New in the registers: 2 suppliers.",
    "See 2 more", "4, in 3 different months. The last on 2 Nov 2026", "Nothing recorded"]) expect(screen.getByText(text), text).toBeTruthy();
  expect(screen.getByRole("link", { name: "Rehearse the audit" }).getAttribute("href")).toBe("/app/rehearsals?org=primary");
  expect(screen.getAllByText("From “Not implemented” to “Implemented”")).toHaveLength(8);
  expect(screen.getByText("Medida").getAttribute("lang")).toBe("es");
  expect(document.body.textContent).not.toMatch(/%|you will pass|compliant/i);
});

it("asks for the preparation only where it is shown", async () => {
  for (const [role, over] of [["auditor", {}], ["owner", { kind: "internal" }], ["owner", { report }], ["owner", { cancelled_reason: "x" }]] as const) {
    const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, external(over)] });
    renderWithProviders(<AuditView org={org(role)} auditId="a1" />);
    await screen.findByText("Plan history");
    expect(requests.some((r) => r.url.endsWith("/preparation"))).toBe(false);
    cleanup();
  }
});

it("plans an external audit, whose date is that of its frameworks", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}`]: [200, []], [`POST ${base}`]: [201, external()] });
  renderWithProviders(<AuditsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Plan an audit" }));
  fireEvent.change(screen.getByLabelText("Type of audit"), { target: { value: "surveillance" } });
  expect(await screen.findByText("Tick at least one. The date of this audit becomes its audit date.")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Marco Alfa"));
  for (const [label, value] of [["Audit name", "S1"], ["Planned date", "2027-03-01"], ["What is audited", "SaaS"], ["What it is audited against", "Alfa"]] as const) fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Plan audit" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toMatchObject({ kind: "surveillance", frameworks: ["alpha"], planned_on: "2027-03-01" });
});

it("finishes an external audit with its dates and the next one, and asks for no independence", async () => {
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, external()], [`GET ${base}/a1/preparation`]: [200, preparation], [`POST ${base}/a1/conclude`]: [201, external({ report })] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Finish the audit" }));
  const form = within(screen.getByRole("dialog"));
  expect(form.queryByLabelText(/independent/)).toBeNull();
  for (const [label, value] of [["Conclusion", "Se mantiene."], ["Answer the findings by", "2027-02-04"], ["Certificate valid until", "2028-01-01"], ["Date of the next audit", "2027-12-01"], ["Type of the next audit", "renewal"]] as const) {
    fireEvent.change(form.getByLabelText(label), { target: { value } });
  }
  fireEvent.click(form.getByRole("button", { name: "Finish the audit" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ finished_on: "2026-12-24", auditor: "Marta", independence: "", conclusion: "Se mantiene.", report_url: null,
    answers_due_on: "2027-02-04", certificate_until: "2028-01-01", next_audit: { kind: "renewal", planned_on: "2027-12-01", title: "Recertification audit 2027" } });
});

it("follows a nonconformity: its cause, and a check of the correction", async () => {
  const action = { id: "x", framework_key: "alpha", status: "done" as const, owner_user_id: null, due_on: null };
  const cause = { kind: "cause" as const, note: "Nadie avisa", worked: null, recorded_at: "2026-12-10T10:00:00Z" };
  const findings = [finding(), finding({ id: "f2", title: "Copias", action, state: "to_check", followups: [cause] }),
    finding({ id: "f3", title: "Red", action, state: "closed", followups: [{ kind: "check", note: "Visto", worked: true, recorded_at: "2026-12-11T10:00:00Z" }] })];
  const answer = external({ report, findings });
  const requests = stubApi({ ...overview, [`GET ${base}/a1`]: [200, answer], [`POST ${base}/a1/findings/f1/cause`]: [201, answer], [`POST ${base}/a1/findings/f2/check`]: [201, answer] });
  renderWithProviders(<AuditView org={org("owner")} auditId="a1" />);
  expect(await screen.findByText("Cause, 10 Dec 2026")).toBeTruthy();
  for (const text of ["Unanswered", "Correction to check", "Closed", "Checked on 11 Dec 2026: it worked"]) expect(screen.getByText(text)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /cause “Red”/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Record the cause “Cuentas sin baja”" }));
  fireEvent.change(screen.getByLabelText("Why it happened"), { target: { value: "RR. HH. no avisa" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the cause" }));
  await waitFor(() => expect(screen.queryByLabelText("Why it happened")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Check the correction “Copias”" }));
  fireEvent.click(screen.getByLabelText("No, open the corrective action again"));
  fireEvent.change(screen.getByLabelText("What you looked at"), { target: { value: "Diez cuentas" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the check" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(2));
  const [first, second] = requests.filter((r) => r.method === "POST");
  expect([await first!.json(), await second!.json()]).toEqual([{ cause: "RR. HH. no avisa" }, { worked: false, note: "Diez cuentas" }]);
});

it("words what an external audit leaves due", async () => {
  const item = { id: "a1", item_id: null, due_at: null, clock: null, title: "S1", overdue: false, due_on: "2027-01-10" };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, kind: "external_audit" }, { ...item, id: "a2", kind: "external_audit", overdue: true, due_on: "2026-12-01" }, { ...item, kind: "audit_finding", item_id: "f1" },
    { ...item, kind: "audit_finding_check", item_id: "f2", due_on: null }, { ...item, kind: "audit_next", due_on: null }, { ...item, kind: "audit_certificate" }, { ...item, kind: "audit_step", item_id: "s1", title: "Rehearse the audit (S1)" }]] });
  function Tasks() { return <ul>{useAttention(org("owner"), []).map((i) => <li key={i.key}><a href={i.href}>{i.text}</a></li>)}</ul>; }
  renderWithProviders(<Tasks />);
  for (const [name, href] of [["Be ready for the audit “S1” on 10 January 2027", "/app/audit?org=primary&id=a1"], ["Record the result of the audit “S1”, planned for 1 December 2026", "/app/audit?org=primary&id=a2"],
    ["Answer the nonconformity “S1” by 10 January 2027", "/app/audit?org=primary&id=a1"], ["Check that the correction of “S1” worked", "/app/audit?org=primary&id=a1"], ["Plan the audit that follows “S1”", "/app/audits?org=primary"],
    ["Renew the certificate of “S1”, which ends on 10 January 2027", "/app/audit?org=primary&id=a1"], ["Rehearse the audit (S1), by 10 January 2027", "/app/audit?org=primary&id=a1"]] as const) {
    expect((await screen.findByRole("link", { name })).getAttribute("href")).toBe(href);
  }
});
