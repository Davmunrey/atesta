// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { GettingStarted } from "@/components/getting-started";
import { MyWorkView } from "@/components/my-work-view";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });
const admin = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary";
const ens = { key: "ens", name: "ENS", status: "released", total: 73, assessed: 12, implemented: 0, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 0, has_axes: true,
  scope_defined: true, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {}, last_assessed_at: null };
const policy = { id: "p", title: "P", location_url: "https://x.test", review_months: 12, created_at: "2026-11-01T00:00:00Z",
  latest: { version: "1", approver_name: "C", approved_on: "2026-11-01", sha256: null, recorded_at: "2026-11-01T00:00:00Z" }, next_review_on: "2027-11-01" };

it("marks each step from the organization's own records and links to where it is done", async () => {
  stubApi({
    [`GET ${base}/members`]: [200, [{ user_id: "a" }]],
    [`GET ${base}/policies`]: [200, [policy]],
    [`GET ${base}/access-reviews`]: [200, []],
    [`GET ${base}/training-campaigns`]: [200, []],
    [`GET ${base}/api-tokens`]: [200, []],
  });
  renderWithProviders(<GettingStarted org={admin} readiness={[ens]} />);
  expect(await screen.findByText("3 of 6 steps done. Each step is ticked off automatically when you record it.")).toBeTruthy();
  const scope = screen.getByRole("link", { name: "Define the scope of ENS" });
  expect(scope.closest("li")?.getAttribute("data-done")).toBe("true");
  expect(screen.getByRole("link", { name: "Assess your first measures (10 of 10)" }).closest("li")?.getAttribute("data-done")).toBe("true");
  const team = screen.getByRole("link", { name: "Invite your team" });
  expect(team.closest("li")?.getAttribute("data-done")).toBe("false");
  expect(team.getAttribute("href")).toBe("/app/invitations?org=primary");
  // The technical step is optional: it does not count, and somebody else can be invited to do it.
  const tool = screen.getByRole("link", { name: /Connect a tool that records evidence for you/ }).closest("li")!;
  expect(tool.textContent).toContain("Who usually does it: Technical person.");
  expect(tool.textContent).toContain("Optional");
  expect(within(tool).getByRole("link", { name: "Invite that person" }).getAttribute("href")).toBe("/app/invitations?org=primary");
  expect(screen.getByRole("link", { name: "Record the review and open the ENS dossier" }).getAttribute("href")).toBe("/app/dossier?org=primary&framework=ens");
});

it("can be hidden, and is never shown to auditors", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []], [`GET ${base}/access-reviews`]: [200, []], [`GET ${base}/training-campaigns`]: [200, []], [`GET ${base}/members`]: [200, []], [`GET ${base}/api-tokens`]: [200, []] });
  renderWithProviders(<GettingStarted org={admin} readiness={[ens]} />);
  fireEvent.click(await screen.findByRole("button", { name: "Hide" }));
  expect(screen.queryByText("Getting started")).toBeNull();
  cleanup(); window.localStorage.clear();
  renderWithProviders(<GettingStarted org={{ ...admin, role: "auditor", access_expires_on: "2027-01-01" }} readiness={[ens]} />);
  expect(screen.queryByText("Getting started")).toBeNull();
});

it("gives Mi trabajo the same next step as the home, in one line", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []], [`GET ${base}/access-reviews`]: [200, []], [`GET ${base}/training-campaigns`]: [200, []], [`GET ${base}/members`]: [200, []], [`GET ${base}/api-tokens`]: [200, []],
    [`GET ${base}/my-work`]: [200, []], [`GET ${base}/readiness`]: [200, [{ ...ens, scope_defined: false, assessed: 0 }]] });
  renderWithProviders(<MyWorkView org={admin} />);
  const next = await screen.findByRole("link", { name: "Define the scope of ENS" });
  expect(next.getAttribute("href")).toBe("/app/framework?org=primary&framework=ens");
  expect(next.closest("p")!.textContent).toContain("0 of 6");
  expect(screen.queryByText("Invite your team")).toBeNull();
});
