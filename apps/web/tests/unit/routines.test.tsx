// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { RecordRemovals } from "@/components/access-removals";
import { AccessReviewView } from "@/components/access-review-view";
import { PoliciesView } from "@/components/policies-view";
import { parseAccounts } from "@/lib/api/routines";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary";

it("reads accounts from pasted lines or a CSV, skipping a header, blanks and duplicates", () => {
  expect(parseAccounts("cuenta,detalle\nana@example.com, Global admin\n\nluis@example.com\nANA@example.com\n\"marta@example.com\";Lectora"))
    .toEqual([
      { account: "ana@example.com", detail: "Global admin" },
      { account: "luis@example.com", detail: "" },
      { account: "marta@example.com", detail: "Lectora" },
    ]);
});

const review = (decisions: (null | "keep" | "revoke")[], closed = false) => ({
  id: "r1", title: "Q4", system: "Microsoft 365", due_on: null, created_at: "2026-11-23T10:00:00Z", closed_at: closed ? "2026-11-23T12:00:00Z" : null,
  total: decisions.length, keep: decisions.filter((d) => d === "keep").length, revoke: decisions.filter((d) => d === "revoke").length,
  pending: decisions.filter((d) => d === null).length, removed: 0, kept_after_all: 0, removals_pending: closed ? decisions.filter((d) => d === "revoke").length : 0,
  removals_read: 0, removals_contradicted: 0, from_reading: false,
  entries: decisions.map((d, i) => ({ id: `e${i}`, account: `user${i}@example.com`, detail: "", decision: d, note: "", decided_at: null, removal: null, check: null, fate: closed && d === "revoke" ? "pending" as const : null })),
});

it("decides account by account and closes only when every account is decided", async () => {
  const requests = stubApi({
    [`GET ${base}/access-reviews/r1`]: [[200, review([null, "keep"])], [200, review(["revoke", "keep"])]],
    [`POST ${base}/access-reviews/r1/decisions`]: [201, { id: "e0", account: "user0@example.com", detail: "", decision: "revoke", note: "", decided_at: null }],
    [`POST ${base}/access-reviews/r1/close`]: [200, review(["revoke", "keep"], true)],
  });
  renderWithProviders(<AccessReviewView org={owner} reviewId="r1" />);
  const close = await screen.findByRole("button", { name: "Close and record" }) as HTMLButtonElement;
  expect(close.disabled).toBe(true);
  expect(screen.getAllByText("1 account still needs a decision").length).toBeGreaterThan(0);
  fireEvent.click(within(screen.getByRole("group", { name: "Decision for user0@example.com" })).getByRole("button", { name: "Revoke" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST" && r.url.endsWith("/decisions"))) throw new Error("no decision"); });
  const post = requests.find((r) => r.method === "POST" && r.url.endsWith("/decisions"))!;
  expect(await post.json()).toEqual({ entry_id: "e0", decision: "revoke", note: "" });
});

it("shows a policy's approval state and computes no hash unless a file is chosen", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, [
    { id: "p1", title: "Security policy", location_url: "https://example.com/p.pdf", review_months: 12, created_at: "2026-01-01T00:00:00Z",
      latest: { version: "1.0", approver_name: "Committee", approved_on: "2025-01-10", sha256: "a".repeat(64), recorded_at: "2025-01-10T00:00:00Z" }, next_review_on: "2026-01-10" },
    { id: "p2", title: "Política de copias", location_url: "https://example.com/c.pdf", review_months: 12, created_at: "2026-01-01T00:00:00Z", latest: null, next_review_on: null },
  ]] });
  renderWithProviders(<PoliciesView org={owner} />);
  expect(await screen.findByText(/Review overdue since 10 Jan 2026/)).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "Policy register" })).getByText("Not approved")).toBeTruthy();
  expect(screen.getByText(/Version 1\.0, approved by Committee/)).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: "Record approval" })[0]!);
  expect(screen.getByText("Its SHA-256 is computed in your browser; the document is not uploaded.")).toBeTruthy();
});

it("asks what became of each account to remove, and records several at once (issue 815)", async () => {
  const closed = review(["revoke", "keep", "revoke"], true);
  const removal = { outcome: "removed", done_on: "2026-11-24", note: "Not in today's export.", reference_url: "https://files.example.test/users", recorded_by: "u1", recorded_at: "2026-11-24T10:00:00Z" };
  const done = { ...closed, removed: 2, removals_pending: 0, entries: closed.entries.map((e) => e.decision === "revoke" ? { ...e, removal, fate: "recorded" } : e) };
  const requests = stubApi({ [`GET ${base}/access-reviews/r1`]: [[200, closed], [200, done]], [`POST ${base}/access-reviews/r1/removals`]: [201, done] });
  renderWithProviders(<AccessReviewView org={owner} reviewId="r1" />);
  expect(await screen.findByText(/^2 accounts were to be removed and nothing says that they were\./)).toBeTruthy();
  expect(screen.getAllByText("No record")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Record removals" }));
  const panel = within(screen.getByRole("dialog"));
  const save = panel.getByRole<HTMLButtonElement>("button", { name: "Save" });
  expect(panel.getAllByRole("checkbox")).toHaveLength(2); // never the account that stays
  expect(save.disabled).toBe(true); // nobody has said which
  fireEvent.click(panel.getByRole("button", { name: "Select all" }));
  fireEvent.change(panel.getByLabelText("Removed on"), { target: { value: "2026-11-24" } });
  fireEvent.change(panel.getByLabelText("How it was checked"), { target: { value: "Not in today's export." } });
  fireEvent.click(save);
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST")) throw new Error("not sent"); });
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ entry_ids: ["e0", "e2"], outcome: "removed", done_on: "2026-11-24", note: "Not in today's export.", reference_url: null });
  expect(await screen.findAllByText("Removed on 24 Nov 2026")).toHaveLength(2);
  expect(screen.queryByRole("button", { name: "Record removals" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Correct the record of user2@example.com" }));
  expect(within(screen.getByRole("dialog")).getByRole<HTMLInputElement>("checkbox").checked).toBe(true);
});

it("sends no account that somebody else recorded while the panel was open (issue 815)", () => {
  stubApi({});
  const entries = review(["revoke", "revoke"], true).entries;
  const Host = () => {
    const [left, setLeft] = useState(entries);
    return <><button type="button" onClick={() => setLeft(entries.slice(1))}>Refetch</button><RecordRemovals orgId="primary" reviewId="r1" onClose={() => {}} entries={left} /></>;
  };
  renderWithProviders(<Host />);
  const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "Save" });
  fireEvent.click(screen.getAllByRole("checkbox")[0]!);
  expect(save().disabled).toBe(false);
  fireEvent.click(screen.getByText("Refetch"));
  expect(save().disabled).toBe(true);
});

it("says what a later reading of the system found, and asks again about what is still listed (issue 858)", async () => {
  const closed = review(["revoke", "revoke", "revoke", "revoke", "revoke", "revoke"], true);
  const removal = { outcome: "removed", done_on: "2026-11-24", note: "Done in the console.", reference_url: null, recorded_by: "u1", recorded_at: "2026-11-24T10:00:00Z" };
  const read_at = "2026-11-28T10:00:00Z";
  const said = [{ check: { state: "gone", read_at }, fate: "read" }, { removal, check: { state: "gone", read_at }, fate: "read" }, { removal, check: { state: "listed", read_at }, fate: "contradicted" },
    { check: { state: "disabled", read_at }, fate: "pending" }, { removal: { ...removal, outcome: "kept" }, check: { state: "listed", read_at }, fate: "kept" },
    { removal, check: { state: "listed", read_at, gone_at: "2026-11-26T10:00:00Z" }, fate: "contradicted" }];
  stubApi({ [`GET ${base}/access-reviews/r1`]: [200, { ...closed, from_reading: true, removed: 3, kept_after_all: 1, removals_pending: 1, removals_read: 2, removals_contradicted: 1, entries: closed.entries.map((e, i) => ({ ...e, ...said[i] })) }] });
  renderWithProviders(<AccessReviewView org={owner} reviewId="r1" />);
  const cell = async (n: number) => (await screen.findByText(`user${n}@example.com`)).closest("tr")!.lastElementChild!.textContent;
  expect(await cell(0)).toBe("Not in the accounts read on 28 Nov 2026Add a record");
  expect(await cell(1)).toBe("Not in the accounts read on 28 Nov 2026Recorded as removed on 24 Nov 2026Done in the console.Correct");
  expect(await cell(2)).toBe("Still listed on 28 Nov 2026Recorded as removed on 24 Nov 2026Done in the console.Correct");
  expect(await cell(3)).toBe("No recordDisabled when its accounts were read on 28 Nov 2026");
  expect(await cell(5)).toBe("Listed again on 28 Nov 2026It was not in the accounts read on 26 Nov 2026Recorded as removed on 24 Nov 2026Done in the console.Correct");
  expect(await cell(4)).toBe("Kept after all, 24 Nov 2026Done in the console.Correct");
  expect(screen.getByText(/^1 account recorded as removed was still listed/)).toBeTruthy();
  expect(screen.getByText(/^1 account was to be removed and is not known to be gone\./)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Record removals" }));
  expect(within(screen.getByRole("dialog")).getAllByRole("checkbox")).toHaveLength(1);
});

it("shows an auditor the records and no way to change them", async () => {
  stubApi({ [`GET ${base}/access-reviews/r1`]: [200, review(["revoke"], true)] });
  renderWithProviders(<AccessReviewView org={{ ...owner, role: "auditor" as const }} reviewId="r1" />);
  expect(await screen.findByText("No record")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record removals" })).toBeNull();
});
