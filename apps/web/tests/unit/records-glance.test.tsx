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
const quiet = (name: string) => within(screen.getByRole("list", { name })).getAllByRole("link").map((a) => a.textContent);
const campaign = (id: string, closes: string, closed: boolean) => ({ id, title: id, material_url: "https://example.com", closes_on: closes, created_at: "2026-11-01T00:00:00Z", closed_at: closed ? "2026-11-02T00:00:00Z" : null, acknowledged: 1 });

it("counts open trainings past their closing date", () => {
  expect(overdueTrainings([campaign("a", "2026-11-01", false), campaign("b", "2026-11-01", true), campaign("c", "2026-12-01", false)], "2026-11-23")).toBe(1);
});

it("names the registers with nothing pending in one line, linked, with no row or badge (#756)", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, []], [`GET ${base}/incidents`]: [200, []], [`GET ${base}/suppliers`]: [200, []],
    [`GET ${base}/access-reviews`]: [200, [{ id: "a", title: "a", system: "M365", due_on: null, created_at: "2024-03-01T00:00:00Z", closed_at: "2024-03-02T12:00:00Z", total: 1, keep: 1, revoke: 0, pending: 0 }]],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2026-11-02", true)]],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  await screen.findByText("Nothing pending");
  // Each register's page says when the last one closed; the home only names what needs nothing (#756).
  expect(quiet("Nothing pending")).toEqual(["Access reviews", "Training"]);
});

it("keeps a row, with no badge, for what is open within its dates (#756)", async () => {
  stubApi({
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2999-01-01", false)]],
    [`GET ${base}/privacy/register`]: [200, { profile: null, activities: [], reviews: [], next_review_on: null, processors: [] }],
    [`GET ${base}/privacy/requests`]: [200, [{ id: "r", reference: "2026-1", right: "access", received_on: "2998-12-01", due_on: "2999-01-01", extended: false, waiting_identity: false, answered_on: null, outcome: null, late: null }]],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  const row = async (text: string) => [...(await screen.findByText(text)).closest("tr")!.children].map((cell) => cell.textContent);
  expect(await row("There is 1 open request, on time.")).toEqual(["Privacy", "There is 1 open request, on time.", ""]);
  expect(await row("The open training courses are within their dates.")).toEqual(["Training", "The open training courses are within their dates.", ""]);
});

it("lists only what needs something, in order, and marks only what is late (#756)", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, [{ id: "p", title: "p", location_url: "https://example.com/p", review_months: 12, created_at: "2026-01-01T00:00:00Z", latest: null, next_review_on: null }]],
    [`GET ${base}/access-reviews`]: [200, []],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2026-01-01", false)]],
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
    ["Policies", "1 policy not approved.", ""],
    ["Training", "1 training course ended but not closed.", "Needs action"],
    ["Incidents", "Could not load.", ""],
  ]);
  expect(quiet("No records")).toEqual(["Access reviews", "Suppliers", "Internal audits", "Business continuity", "Risks", "Privacy"]);
  expect(screen.queryByText("Nothing pending")).toBeNull();
  expect(within(table).getByRole("link", { name: "Policies" }).getAttribute("href")).toBe("/app/policies?org=primary");
  expect(within(table).getByRole("link", { name: "Incidents" }).getAttribute("href")).toBe("/app/incidents?org=primary");
});
