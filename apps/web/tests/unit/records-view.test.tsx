// @vitest-environment jsdom
/** Every register and how it stands (queue spec, part 2, issue 844). */
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RecordsView } from "@/components/records-view";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary";
const KEYS = ["access_reviews", "ai_systems", "assets", "audits", "continuity", "governance", "privacy", "risks", "policies", "training", "incidents", "suppliers"];
const recordUse = (needed: string[], used: string[] = []) => KEYS.map((key) => ({ key, needed: needed.includes(key), used: used.includes(key) }));
const policy = { id: "p", title: "p", location_url: "https://example.com/p", review_months: 12, created_at: "2026-01-01T00:00:00Z", latest: null, next_review_on: null };
const closed = { id: "t", title: "t", material_url: "https://example.com", closes_on: "2026-11-02", created_at: "2026-11-01T00:00:00Z", closed_at: "2026-11-02T00:00:00Z", acknowledged: 1 };

function show(answers: Record<string, [number, unknown]> = {}) {
  stubApi({
    ...Object.fromEntries(["policies", "access-reviews", "training-campaigns", "incidents", "suppliers", "internal-audits", "continuity", "objectives", "meetings", "privacy/requests"].map((p) => [`GET ${base}/${p}`, [200, []]])),
    [`GET ${base}/risks`]: [200, { risks: [], analyses: [], supplier_candidates: [], appetite: null }],
    [`GET ${base}/assets`]: [200, { assets: [], reviews: [], missing: [] }],
    [`GET ${base}/ai-systems`]: [200, []],
    [`GET ${base}/privacy/register`]: [200, { profile: null, activities: [], reviews: [], next_review_on: null, processors: [] }],
    [`GET ${base}/record-use`]: [200, recordUse(KEYS)],
    ...answers,
  } as Parameters<typeof stubApi>[0]);
  renderWithProviders(<RecordsView org={org} />);
}
/** Each heading, and each register as name, sentence and badge. */
const table = async () => {
  const found = await screen.findByRole("table", { name: "Records" });
  await waitFor(() => expect(screen.queryAllByText("Loading…")).toEqual([]));
  return within(found).getAllByRole("row").slice(1).map((row) => [...row.querySelectorAll("th, td")].map((cell) => cell.textContent));
};
const standing = () => document.querySelector(".record-summary")!.textContent;

it("lists every register once in the order of the menu, with what each needs", async () => {
  show({ [`GET ${base}/policies`]: [200, [policy]], [`GET ${base}/training-campaigns`]: [200, [closed]] });
  const asked = "Nothing recorded yet. A framework you follow may ask for it.";
  expect(await table()).toEqual([
    ["Compliance"], ["Policies", "1 policy not approved.", "Needs action"], ["Governance", asked, ""], ["Privacy", asked, ""],
    ["Risks"], ["Risks", asked, ""], ["Assets", asked, ""], ["AI systems", asked, ""], ["Suppliers", asked, ""], ["Business continuity", asked, ""], ["Incidents", asked, ""],
    ["People"], ["Training", "No open training courses. The last one closed on 2 Nov 2026.", "Nothing pending"], ["Access reviews", asked, ""],
    ["Audit"], ["Audits", asked, ""],
  ]);
  expect(standing()).toBe("Needs action 1 record needs action and 10 records are empty though a framework may ask for them.");
  expect(screen.getByRole("link", { name: "Assets" }).getAttribute("href")).toBe("/app/assets?org=primary");
});

it("puts at the end what is empty and nothing asks for, never what holds something", async () => {
  show({ [`GET ${base}/record-use`]: [200, recordUse(["policies"], ["training"])], [`GET ${base}/policies`]: [200, [{ ...policy, latest: { decision: "approved" } }]],
    [`GET ${base}/training-campaigns`]: [200, [closed]], [`GET ${base}/access-reviews`]: [200, [{ id: "a", title: "a", system: "M365", due_on: null, created_at: "2024-03-01T00:00:00Z", closed_at: "2024-03-02T12:00:00Z", total: 1, keep: 1, revoke: 0, pending: 0 }]] });
  const rows = await table();
  expect(rows.map(([name]) => name)).toEqual(["Compliance", "Policies", "People", "Training", "Access reviews", "Not asked for yet",
    "Governance", "Privacy", "Risks", "Assets", "AI systems", "Suppliers", "Business continuity", "Incidents", "Audits"]);
  expect(rows.at(-1)).toEqual(["Audits", "Nothing recorded yet.", ""]);
});

it("does not call empty a register that holds what its row does not count", async () => {
  show({ [`GET ${base}/record-use`]: [200, recordUse(["governance"], ["governance"])] }); // a committee, with no objective or meeting
  expect(await table()).toContainEqual(["Governance", "In use. Open it to see what it holds.", ""]);
  expect(standing()).toBe("Nothing pending No record has anything pending.");
});

it("gives no total when a register does not load, and shows the rest", async () => {
  show({ [`GET ${base}/suppliers`]: [500, {}], [`GET ${base}/policies`]: [200, [policy]] });
  const rows = await table();
  expect(rows).toContainEqual(["Suppliers", "Could not load.", ""]);
  expect(rows).toContainEqual(["Policies", "1 policy not approved.", "Needs action"]);
  expect(standing()).toBe("Some records did not load, so there is no total.");
});

it("puts nothing aside when nobody knows what is asked for", async () => {
  show({ [`GET ${base}/record-use`]: [503, {}] });
  const rows = await table();
  expect(rows).toContainEqual(["Risks", "Nothing recorded yet.", ""]);
  expect(rows).not.toContainEqual(["Not asked for yet"]);
  expect(standing()).toBe("Some records did not load, so there is no total.");
});

it("says that nothing is pending, never that a register is complete", async () => {
  show({ [`GET ${base}/record-use`]: [200, recordUse([], ["training"])], [`GET ${base}/training-campaigns`]: [200, [closed]] });
  await table();
  expect(standing()).toBe("Nothing pending No record has anything pending.");
});
