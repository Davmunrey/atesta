// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkLedger } from "@/components/framework-ledger";
import { OverviewDashboard } from "@/components/overview-dashboard";
import { nextStep } from "@/components/readiness";
import type { Readiness } from "@/lib/api/register-hooks";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const r = (over: Partial<Readiness> = {}): Readiness => ({
  key: "synthetic_alpha", name: "Synthetic Alpha", status: "released", total: 10, assessed: 0, implemented: 0, partial: 0, not_implemented: 0,
  not_applicable: 0, to_confirm: 0, has_axes: true, scope_defined: false, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {},
  last_assessed_at: null, ...over,
});
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const routes = (readiness: Readiness[]) => ({
  "GET /api/v1/orgs/primary/overview": [200, overview] as [number, unknown],
  "GET /api/v1/orgs/primary/readiness": [200, readiness] as [number, unknown],
  "GET /api/v1/orgs/primary/my-work": [200, []] as [number, unknown],
  "GET /api/v1/orgs/primary/members": [200, []] as [number, unknown],
  "GET /api/v1/orgs/primary/activity": [200, { days: 30, daily: [], events: [] }] as [number, unknown],
});

it("walks the self-assessment one step at a time", () => {
  expect(nextStep(r())).toEqual({ kind: "scope", count: 0 });
  expect(nextStep(r({ scope_defined: true, assessed: 4 }))).toEqual({ kind: "assess", count: 6 });
  expect(nextStep(r({ has_axes: false, assessed: 10 }))).toEqual({ kind: "review", count: 0 });
  expect(nextStep(r({ has_axes: false, assessed: 10, review_on: "2026-11-20" }))).toEqual({ kind: "export", count: 0 });
});

it("states progress once, on the lead framework, and lists only what truly needs attention", async () => {
  stubApi(routes([r({ scope_defined: true, assessed: 6, implemented: 4, partial: 1, not_implemented: 1, overdue: 2, unowned_open: 3 })]));
  renderWithProviders(<OverviewDashboard orgId="primary" org={owner} />);
  const line = within(await screen.findByRole("region", { name: "Frameworks" })).getByRole("link", { name: "Synthetic Alpha" }).closest(".lead-framework")!;
  expect(line.querySelector(".lead-figure")!.textContent).toBe("6 of 10 measures assessed");
  expect(document.querySelectorAll(".key-figure")).toHaveLength(1);
  const now = within(screen.getByRole("region", { name: "Now" }));
  expect(now.getByRole("heading", { level: 3, name: "2 measures past their due date in Synthetic Alpha" })).toBeTruthy(); // the first one, on its own
  expect(now.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Measures3 open measures without an owner in Synthetic Alpha"]);
  expect(now.getByRole("link", { name: /past their due date/ }).getAttribute("href")).toBe("/app/framework?org=primary&framework=synthetic_alpha");
});

it("asks for the security officer's review only once the self-assessment is complete", async () => {
  stubApi(routes([r({ has_axes: false, assessed: 10, implemented: 10 })]));
  renderWithProviders(<OverviewDashboard orgId="primary" org={owner} />);
  const now = within(await screen.findByRole("region", { name: "Now" }));
  expect(now.getByText(/Security officer's review of Synthetic Alpha/)).toBeTruthy();
});

it("names the next step when nothing is urgent", async () => {
  stubApi(routes([r({ scope_defined: true, assessed: 3, implemented: 3 })]));
  renderWithProviders(<OverviewDashboard orgId="primary" org={owner} />);
  const now = within(await screen.findByRole("region", { name: "Now" }));
  expect(now.getByText(/Nothing urgent\. Next step:/)).toBeTruthy();
  expect(now.getByRole("link", { name: "Assess 7 pending measures of Synthetic Alpha" })).toBeTruthy();
});

it("writes the bar's numbers as text and never calls a self-assessed framework unassessed", async () => {
  const row = r({ scope_defined: true, assessed: 6, implemented: 4, partial: 1, not_implemented: 0, not_applicable: 1 });
  renderWithProviders(<FrameworkLedger frameworks={overview.frameworks} orgId="primary" readiness={[row]} />);
  expect(await screen.findByText("6 of 10 assessed · 4 implemented · 1 partially · 0 not implemented · 1 not applicable")).toBeTruthy();
  expect(document.querySelector(".readiness-bar")?.getAttribute("aria-hidden")).toBe("true");
});

it("keeps first steps for an organization that has not started", async () => {
  stubApi({ ...routes([r()]), "GET /api/v1/orgs/primary/frameworks/synthetic_alpha/register": [404, {}] });
  renderWithProviders(<OverviewDashboard orgId="primary" org={owner} />);
  await screen.findByText("Synthetic Alpha");
  expect(screen.queryByRole("region", { name: "Now" })).toBeNull();
});
