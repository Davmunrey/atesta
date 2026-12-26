// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { AuditDate, auditPace } from "@/components/audit-date";
import { FrameworkChoice } from "@/components/framework-choice";
import { FrameworkLines, leadOf } from "@/components/framework-lines";
import { MyWorkView } from "@/components/my-work-view";
import type { MyWorkItem, Readiness } from "@/lib/api/register-hooks";
import { addDays, isoToday } from "@/lib/today";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const r = (over: Partial<Readiness> = {}): Readiness => ({
  key: "synthetic_alpha", name: "Synthetic Alpha", status: "released", total: 10, assessed: 6, implemented: 4, partial: 1, not_implemented: 0,
  not_applicable: 1, to_confirm: 0, has_axes: true, scope_defined: true, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {},
  last_assessed_at: null, followed: true, audit_on: null, groups: [], ...over,
});
const inDays = (n: number) => addDays(isoToday(), n);

it.each([
  [5, "2026-12-01", "2026-11-24", { days: 7, perWeek: 5 }],
  [5, "2026-12-08", "2026-11-24", { days: 14, perWeek: 3 }],
  [5, "2026-11-25", "2026-11-24", { days: 1, perWeek: 5 }], // under a week counts as one
  [0, "2026-12-08", "2026-11-24", { days: 14, perWeek: 0 }],
  [5, "2026-11-20", "2026-11-24", { days: -4, perWeek: 5 }],
] as const)("divides %i open measures by the weeks left to %s", (open, on, today, expected) => {
  expect(auditPace(open, on, today)).toEqual(expected);
});

it("shows the days left and the pace, says when the date has passed, and lets only an admin change it", () => {
  stubApi({});
  const { unmount } = renderWithProviders(<AuditDate r={r({ audit_on: inDays(14) })} orgId="primary" canEdit={false} />);
  expect(screen.getByText(/^14 days left until the audit/)).toBeTruthy();
  expect(screen.getByText("5 measures still open: at 3 a week you will finish on time.")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  unmount();
  const held = renderWithProviders(<AuditDate r={r({ audit_on: inDays(14), audit_id: "a1" })} orgId="primary" canEdit />);
  expect(screen.getByRole("link", { name: "Prepare the audit" }).getAttribute("href")).toBe("/app/audit?org=primary&id=a1"); // an external audit sets it
  expect(screen.queryByRole("button")).toBeNull();
  held.unmount();
  renderWithProviders(<AuditDate r={r({ audit_on: inDays(-3) })} orgId="primary" canEdit />);
  expect(screen.getByText(/^The audit date passed on/)).toBeTruthy();
  expect(screen.queryByText(/a week you will finish on time/)).toBeNull();
});

it("records the audit date", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/frameworks/synthetic_alpha/goal": [200, {}] });
  renderWithProviders(<AuditDate r={r()} orgId="primary" canEdit />);
  fireEvent.click(screen.getByRole("button", { name: "Set the audit date" }));
  fireEvent.change(screen.getByLabelText("Audit date"), { target: { value: inDays(30) } });
  fireEvent.click(screen.getByRole("button", { name: "Save date" }));
  await waitFor(() => expect(screen.queryByLabelText("Audit date")).toBeNull());
  expect(await requests.find((q) => q.method === "POST")!.clone().json()).toEqual({ followed: true, audit_on: inDays(30) });
});

it("lists the three groups with most open measures, each with its place in the framework", () => {
  stubApi({});
  const group = (prefix: string, open: number, total = 10) => ({ prefix, title_es: `Grupo ${prefix}`, title_en: null, total, assessed: 0, open });
  renderWithProviders(<FrameworkLines frameworks={overview.frameworks} orgId="primary"
    readiness={[r({ groups: [group("a", 1), group("b", 0), group("c", 7), group("d", 4), group("e", 4, 5)] })]} />);
  const areas = within(screen.getByRole("region", { name: "Where most of the work is left" }));
  expect(areas.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Grupo c7 of 10 open", "Grupo e4 of 5 open", "Grupo d4 of 10 open"]);
  expect(areas.getByRole("link", { name: "Grupo c" }).getAttribute("href")).toBe("/app/framework?org=primary&framework=synthetic_alpha#group-c");
});

it("stops following a framework, keeps its date, and never leaves the organization without one", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/frameworks/synthetic_alpha/goal": [200, {}] });
  const two = overview.frameworks.slice(0, 2).map((f, i) => ({ ...f, key: ["synthetic_alpha", "synthetic_beta"][i]!, name: ["Alpha", "Beta"][i]! }));
  const { unmount } = renderWithProviders(<FrameworkChoice frameworks={two} orgId="primary" readiness={[r({ audit_on: "2027-03-01" }), r({ key: "synthetic_beta" })]} />);
  expect(screen.queryByRole("checkbox")).toBeNull(); // behind the page's button (issue 663)
  fireEvent.click(screen.getByRole("button", { name: "Choose frameworks" }));
  expect(screen.getByText("You follow 2 frameworks of 2.")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Alpha"));
  await waitFor(() => expect(requests.some((q) => q.method === "POST")).toBe(true));
  expect(await requests.find((q) => q.method === "POST")!.clone().json()).toEqual({ followed: false, audit_on: "2027-03-01" });
  unmount();
  renderWithProviders(<FrameworkChoice frameworks={two} orgId="primary" readiness={[r({ followed: false }), r({ key: "synthetic_beta" })]} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose frameworks" }));
  expect((screen.getByLabelText("Beta · Not validated") as HTMLInputElement).disabled).toBe(true);
  expect((screen.getByLabelText("Alpha") as HTMLInputElement).disabled).toBe(false);
});

it("Mi trabajo drops finished measures and shows the organization's routines apart", async () => {
  const work = (code: string, over: Partial<MyWorkItem> = {}): MyWorkItem => ({ framework_key: "synthetic_alpha", framework_name: "Synthetic Alpha", code,
    title_es: `Measure ${code}`, title_en: null, due_on: null, applicability: null, implementation: null, ...over } as MyWorkItem);
  stubApi({
    "GET /api/v1/orgs/primary/my-work": [200, [work("R1"), work("R2", { applicability: "applies", implementation: "implemented" }), work("R3", { applicability: "not_applicable" })]],
    "GET /api/v1/orgs/primary/routines/due": [200, [{ kind: "policy_unapproved", id: "p1", title: "Política sintética", due_on: null, overdue: false, owner_user_id: null },
      { kind: "policy_unapproved", id: "p2", title: "Política de otra person", due_on: null, overdue: false, owner_user_id: "u-leo" }]],
  });
  renderWithProviders(<MyWorkView org={{ organization_id: "primary", organization_name: "Synthetic Team", role: "member", access_expires_on: null, closure_erase_after: null }} />);
  const measures = within(screen.getByRole("region", { name: "Measures assigned to you" }));
  expect(await measures.findByText(/Measure R1/)).toBeTruthy();
  expect(measures.queryByText(/Medida R[23]/)).toBeNull();
  const routines = within(screen.getByRole("region", { name: "Records with something pending" }));
  expect(await routines.findByRole("link", { name: /Política sintética/ })).toBeTruthy();
  expect(routines.queryByText(/someone else”/)).toBeNull(); // somebody else is in charge of it (work-plan spec)
  expect(routines.getByText(/the ones you own, and the ones with no owner, which anyone on the team with permission can deal with/)).toBeTruthy();
});

it("does not say that nothing is pending when the registers' tasks could not be read", async () => {
  stubApi({ "GET /api/v1/orgs/primary/my-work": [200, []], "GET /api/v1/orgs/primary/routines/due": [500, {}] });
  renderWithProviders(<MyWorkView org={{ organization_id: "primary", organization_name: "Synthetic Team", role: "member", access_expires_on: null, closure_erase_after: null }} />);
  const tasks = within((await screen.findByRole("heading", { name: "Records with something pending" })).closest("section")!);
  expect(await tasks.findByRole("button", { name: /Try again|Retry/ })).toBeTruthy();
  expect(tasks.queryByText("Nothing is pending in the records.")).toBeNull();
});

it("leads with the framework audited next, else with the one furthest along", () => {
  const frameworks = ["done", "soon", "later"].map((key) => ({ ...overview.frameworks[0]!, key, name: key, requirements: 10 }));
  const lead = (soon: string | null, later: string | null, assessed = 3) => leadOf(frameworks, [
    r({ key: "done", assessed: 10 }), r({ key: "later", assessed: 5, audit_on: later }), r({ key: "soon", assessed, audit_on: soon }),
  ], "2026-12-25")?.key;
  expect(lead(null, null)).toBe("done");
  expect(lead("2027-02-15", "2027-06-01")).toBe("soon");
  expect(lead("2026-12-25", "2027-06-01")).toBe("soon"); // today still counts
  expect(lead("2026-12-24", "2027-06-01")).toBe("later"); // a past date does not
  expect(lead("2027-02-15", null, 0)).toBe("done"); // nothing recorded yet: no figure to show
});

it("shows the figure of the framework it leads with", () => {
  stubApi({});
  const frameworks = ["done", "soon"].map((key) => ({ ...overview.frameworks[0]!, key, name: key, requirements: 10, snapshot: null }));
  renderWithProviders(<FrameworkLines frameworks={frameworks} orgId="primary" role="owner"
    readiness={[r({ key: "done", name: "done", assessed: 10 }), r({ key: "soon", name: "soon", assessed: 3, audit_on: inDays(52) })]} />);
  expect(document.querySelector(".lead-framework")!.textContent).toContain("soon");
  expect(screen.getByText(/^52 days left until the audit/)).toBeTruthy();
});

it("does not carry a date being typed over to the next lead", () => {
  stubApi({});
  const frameworks = ["done", "soon"].map((key) => ({ ...overview.frameworks[0]!, key, name: key, requirements: 10, snapshot: null }));
  let answer: (soon: string) => void = () => {};
  function Home() {
    const [soon, setSoon] = useState<string | null>(null);
    answer = setSoon;
    return <FrameworkLines frameworks={frameworks} orgId="primary" role="owner"
      readiness={[r({ key: "done", name: "done", assessed: 10 }), r({ key: "soon", name: "soon", assessed: 3, audit_on: soon })]} />;
  }
  renderWithProviders(<Home />);
  fireEvent.click(screen.getByRole("button", { name: /date/i }));
  expect(document.querySelector("input[type=date]")).toBeTruthy();
  act(() => answer(inDays(52)));
  expect(document.querySelector(".lead-framework")!.textContent).toContain("soon");
  expect(document.querySelector("input[type=date]")).toBeNull();
});
