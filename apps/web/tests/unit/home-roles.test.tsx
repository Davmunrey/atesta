// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthGate } from "@/components/auth-gate";
import { FrameworkDetailView } from "@/components/framework-detail";
import { OverviewDashboard } from "@/components/overview-dashboard";
import type { Readiness } from "@/lib/api/register-hooks";
import { EVIDENCE_HASH } from "@/lib/org";
import type { Role } from "@/lib/permissions";
import { framework } from "../fixtures/framework";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

// The home by role, one measure on its own and missing evidence (home-roles spec).
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; });

const base = "/api/v1/orgs/primary";
const alpha: Readiness = {
  key: "synthetic_alpha", name: "Synthetic Alpha", status: "released", total: 10, assessed: 6, implemented: 4, partial: 1, not_implemented: 1,
  not_applicable: 0, to_confirm: 0, has_axes: true, scope_defined: true, review_on: null, overdue: 2, unowned_open: 3, open_by_owner: {},
  last_assessed_at: null, followed: true, audit_on: null, groups: [], unevidenced: 2,
};
const clock = { kind: "incident_clock", id: "i1", title: "Phishing", due_on: "2030-11-25", due_at: "2030-11-25T17:00:00Z", overdue: false,
  clock: { es: "Notificación", en: "Notification", framework: "GDPR" } };
const policy = { kind: "policy_unapproved", id: "p1", title: "Uso aceptable", due_on: null, overdue: false, due_at: null, clock: null };
const mine = { framework_key: "synthetic_alpha", framework_name: "Synthetic Alpha", code: "op.1", title_es: "Measure op.1", title_en: null,
  due_on: "2026-01-01", applicability: null, implementation: null };

const measure = { kind: "measure", title_es: "Measure op.1", title_en: null, owner_user_id: "me", given_by: null, due_on: "2027-02-01", may: "hand_on", overdue: false,
  framework_key: "synthetic_alpha", framework_name: "Synthetic Alpha", code: "op.1" };
const task = { kind: "task", title_es: "Pedir el certificado", title_en: null, owner_user_id: "me", given_by: "boss", starts_on: null, due_on: "2026-12-30", may: "hand_on", overdue: false, action_id: "t1" };

function home(role: Role, readiness: Readiness[] = [alpha], items: unknown[] = [task, { ...measure, code: "op.2", owner_user_id: "boss" }, measure]) {
  const requests = stubApi({
    "GET /api/v1/me": [200, { id: "me", email: "me@example.test", display_name: null, memberships: [] }],
    [`GET ${base}/plan`]: [200, { today: "2026-12-25", milestones: [], items }],
    [`POST ${base}/tasks/t1/plan`]: [200, {}],
    [`GET ${base}/overview`]: [200, overview], [`GET ${base}/readiness`]: [200, readiness], [`GET ${base}/members`]: [200, [{ user_id: "boss", email: "boss@example.test", display_name: "Marta", role: "admin", access_expires_on: null }]],
    [`GET ${base}/my-work`]: [200, [mine]], [`GET ${base}/routines/due`]: [200, [clock, policy]],
  });
  renderWithProviders(<AuthGate><OverviewDashboard orgId="primary" org={{ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null }} /></AuthGate>);
  return requests;
}
const main = (name: string) => screen.findByRole("link", { name });

it("leads an auditor to the dossier and asks for nothing they cannot read", async () => {
  const requests = home("auditor");
  expect((await main("Open the dossier")).getAttribute("href")).toBe("/app/dossier?org=primary&framework=synthetic_alpha");
  const access = within(screen.getByRole("region", { name: "Your auditor access" }));
  expect(access.getByRole("link", { name: "Dossier for Synthetic Alpha" })).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Now" })).toBeNull();
  expect(screen.queryByRole("link", { name: /Evaluate/ })).toBeNull();
  expect(JSON.stringify(requests)).not.toContain("my-work");
});

it("starts a member's home with their next task, and leaves the clock nobody has outside it", async () => {
  home("member");
  const mineFirst = within(await screen.findByRole("region", { name: "Next for you" }));
  expect((await mineFirst.findByRole("link", { name: "Open" })).getAttribute("href")).toContain("t1");
  expect(mineFirst.getByRole("heading", { level: 3, name: "Pedir el certificado" })).toBeTruthy();
  expect(mineFirst.getByText(/Assigned to you by Marta/)).toBeTruthy();
  const rest = mineFirst.getAllByRole("listitem");
  expect(rest).toHaveLength(1);
  expect(within(rest[0]!).getByRole("link").getAttribute("href")).toBe("/app/framework?org=primary&framework=synthetic_alpha&measure=op.1");
  expect(mineFirst.queryByText(/Phishing/)).toBeNull();
  expect(within(await screen.findByRole("region", { name: "The organization's legal deadlines" })).getByText(/Phishing/)).toBeTruthy();
});

it("gives a task back to whoever gave it, with its date", async () => {
  const requests = home("member");
  fireEvent.click(await screen.findByRole("button", { name: "Hand back" }));
  const panel = within(screen.getByRole("dialog", { name: "Hand back to Marta" }));
  fireEvent.change(panel.getByLabelText("What they should know (optional)"), { target: { value: "No tengo acceso" } });
  fireEvent.click(panel.getByRole("button", { name: "Hand back" }));
  await vi.waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ owner_user_id: "boss", starts_on: null, due_on: "2026-12-30", note: "No tengo acceso" });
});

it("says that a member has no tasks and who can give them some", async () => {
  home("member", [alpha], []);
  expect(await screen.findByText("You have no tasks. Marta can assign you some.")).toBeTruthy();
});

it("tells an admin how many implemented measures have no evidence", async () => {
  home("admin");
  expect(await main("Assess the 4 pending measures")).toBeTruthy();
  const gap = await main("2 implemented measures without any evidence in Synthetic Alpha");
  expect(gap.getAttribute("href")).toBe(`/app/framework?org=primary&framework=synthetic_alpha${EVIDENCE_HASH}`);
});

it.each(["member", "auditor"] as const)("offers no first steps to a %s of an organization that has not started", async (role) => {
  home(role, [{ ...alpha, assessed: 0, scope_defined: false, unevidenced: 0 }]);
  expect(await screen.findByRole("region", { name: role === "auditor" ? "Your auditor access" : "Next for you" })).toBeTruthy();
  expect(screen.queryByText("First steps")).toBeNull();
});

const assessed = { applicability: "applies", implementation: "implemented", regularly_reviewed: true, justification: "", performed_by: "", performed_on: null,
  evidence_statement_ids: [], notes: "", maturity: null, recorded_by: "u1", recorded_at: "2026-11-20T10:00:00Z" };
const [one, two] = framework.requirements;
const entry = (code: string, has_evidence: boolean) => ({ code, title_es: code, title_en: null, selection_basis: null,
  proposal: { decision: "undecided", rule: null, level: null }, assessment: assessed, assignment: null, has_evidence });
function register(measure?: string) {
  stubApi({
    [`GET ${base}/frameworks/synthetic_alpha`]: [200, framework],
    [`GET ${base}/frameworks/synthetic_alpha/register`]: [200, { framework_key: "synthetic_alpha", framework_version: "1", catalog_version: null, axes: [], profiles: [],
      scope_guide: null, maturity_scale: null, groups_es: [], term_labels: [], scope: null, review: null, items: [entry(one!.code, false), entry(two!.code, true)] }],
  });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="owner" measure={measure} />);
}

it("opens one measure on its own, with the way back to all of them", async () => {
  register(one!.code);
  expect(await screen.findByRole("heading", { level: 1, name: one!.title_en! })).toBeTruthy();
  expect(document.querySelector(".page-description .requirement-code")?.textContent).toBe(one!.code);
  expect([...document.querySelectorAll(".measure-sheet")].map((sheet) => [sheet.id, sheet.tagName])).toEqual([[`req-${one!.code}`, "ARTICLE"]]); // nothing to collapse
  expect(document.querySelector("details.requirement-row")).toBeNull();
  expect(screen.getByRole("link", { name: /^See all \d+ measures$/ }).getAttribute("href")).toBe("/app/framework?org=primary&framework=synthetic_alpha");
});

it("shows the whole register for a code the framework does not have", async () => {
  register("does.not.exist");
  expect(await screen.findByRole("heading", { level: 1, name: framework.name })).toBeTruthy();
  expect(document.querySelectorAll("details.requirement-row").length).toBeGreaterThan(1);
});

it("filters the implemented measures without evidence, by hand and from the home's link", async () => {
  window.location.hash = EVIDENCE_HASH;
  register();
  const chip = await screen.findByRole("button", { name: "Implemented without evidence 1" });
  expect(chip.getAttribute("aria-pressed")).toBe("true");
  const ids = () => [...document.querySelectorAll("details.requirement-row")].map((r) => r.id);
  expect(ids()).toEqual([`req-${one!.code}`]);
  fireEvent.click(screen.getByRole("button", { name: /^Implemented 2/ }));
  expect(ids()).toHaveLength(2);
});
