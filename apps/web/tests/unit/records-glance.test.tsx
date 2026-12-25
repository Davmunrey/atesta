// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RecordsGlance } from "@/components/records-glance";
import { overdueTrainings } from "@/lib/summaries";
import { renderWithProviders, stubApi } from "./render";

// Records at a glance on the overview (ui-polish spec, issue 287).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary";
const campaign = (id: string, closes: string, closed: boolean) => ({ id, title: id, material_url: "https://example.com", closes_on: closes, created_at: "2026-11-01T00:00:00Z", closed_at: closed ? "2026-11-02T00:00:00Z" : null, acknowledged: 1 });

it("counts open trainings past their closing date", () => {
  expect(overdueTrainings([campaign("a", "2026-11-01", false), campaign("b", "2026-11-01", true), campaign("c", "2026-12-01", false)], "2026-11-23")).toBe(1);
});

it("says when the last one closed when nothing is open, and claims no more than that (#669)", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, []], [`GET ${base}/incidents`]: [200, []], [`GET ${base}/suppliers`]: [200, []],
    [`GET ${base}/access-reviews`]: [200, [{ id: "a", title: "a", system: "M365", due_on: null, created_at: "2024-03-01T00:00:00Z", closed_at: "2024-03-02T12:00:00Z", total: 1, keep: 1, revoke: 0, pending: 0 }]],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2026-11-02", true)]],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  const row = (name: string) => screen.getByRole("link", { name }).closest("tr")!.textContent;
  await screen.findByText("No open reviews. The last one closed on 2 Mar 2024.");
  expect(row("Access reviews")).toContain("Nothing pending");
  expect(row("Training")).toContain("Nothing pendingNo open training courses. The last one closed on 2 Nov 2026.");
});

it("lists policies, access reviews, training, incidents, suppliers, audits, continuity, risks and privacy in order, each with a written state and its summary", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, [{ id: "p", title: "p", location_url: "https://example.com/p", review_months: 12, created_at: "2026-01-01T00:00:00Z", latest: null, next_review_on: null }]],
    [`GET ${base}/access-reviews`]: [200, []],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2999-01-01", false)]],
    [`GET ${base}/incidents`]: [500, { error: { code: "internal" } }],
    [`GET ${base}/suppliers`]: [200, []],
    [`GET ${base}/internal-audits`]: [200, []],
    [`GET ${base}/continuity`]: [200, []],
    [`GET ${base}/risks`]: [200, { risks: [], analyses: [], appetite: null }],
    [`GET ${base}/privacy/register`]: [200, { profile: null, activities: [], reviews: [], next_review_on: null, processors: [] }],
    [`GET ${base}/privacy/requests`]: [200, []],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  const table = await screen.findByRole("table", { name: "Records" });
  await vi.waitFor(() => { if (within(table).queryAllByText("Loading…").length > 0) throw new Error("still loading"); });
  const rows = within(table).getAllByRole("row").slice(1).map((row) => [...row.querySelectorAll("th, td")].map((cell) => cell.textContent));
  expect(rows).toEqual([
    ["Policies", "Needs action", "1 policy not approved."],
    ["Access reviews", "No records", "No access reviews yet."],
    ["Training", "Nothing pending", "The open training courses are within their dates."],
    ["Incidents", "—", "Could not load."],
    ["Suppliers", "No records", "No suppliers recorded yet."],
    ["Internal audits", "No records", "No audits planned yet."],
    ["Business continuity", "No records", "No services recorded yet."],
    ["Risks", "No records", "No risks recorded yet."],
    ["Privacy", "No records", "There are no processing activities or requests yet."],
  ]);
  expect(within(table).getByRole("link", { name: "Policies" }).getAttribute("href")).toBe("/app/policies?org=primary");
  expect(within(table).getByRole("link", { name: "Incidents" }).getAttribute("href")).toBe("/app/incidents?org=primary");
});
