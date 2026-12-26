// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccessReviewsView } from "@/components/access-reviews-view";
import { AccountsView } from "@/components/accounts-view";
import type { AccountChange, AccountSystem, SystemAccount } from "@/lib/api/accounts";
import { goTo } from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.mocked(goTo).mockReset(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";

const change = (id: string, over: Partial<AccountChange> = {}): AccountChange => ({
  id, connection_id: "c1", system: "Microsoft 365", kind: "joined", name: `Person ${id}`, email: `${id}@fixture.example`, external_id: id, roles: [], opened_on: null,
  detected_at: "2026-12-20T08:00:00Z", still_active_in: [], outcome: null, happened_on: null, reviewed_by: null, reviewed_at: null, ...over,
});
const system = (over: Partial<AccountSystem> = {}): AccountSystem => ({
  connection_id: "c1", provider: "m365", name: "Microsoft 365", account: "Acme", state: "read", read_at: "2026-12-20T08:00:00Z", unread_at: null, unread_reason: null,
  total: 12, disabled: 2, with_roles: 3, still_active: 0, pending: 2, ...over,
});
const account = (id: string, over: Partial<SystemAccount> = {}): SystemAccount => ({
  id, name: `Person ${id}`, email: `${id}@fixture.example`, external_id: id, state: "active", state_known: true, opened_on: "2024-03-01", roles: [],
  first_seen_at: "2026-12-01T08:00:00Z", last_seen_at: "2026-12-20T08:00:00Z", gone_at: null, still_active: false, ...over,
});
const nothing = { [`GET ${base}/access-reviews`]: [200, []] as [number, unknown], [`GET ${base}/members`]: [200, []] as [number, unknown] };
const sent = async (requests: Request[], path: string) => {
  const found = await waitFor(() => { const r = requests.find((x) => x.method === "POST" && x.url.endsWith(path)); if (!r) throw new Error("not sent"); return r; });
  return found.clone().json() as Promise<unknown>;
};

it("confirms several changes at once, and the ones left stay", async () => {
  const requests = stubApi({ ...nothing, [`GET ${base}/account-systems`]: [200, [system()]],
    [`GET ${base}/account-changes`]: [[200, { total: 3, changes: [change("a"), change("b", { kind: "left", still_active_in: ["Sentry"] }), change("c", { kind: "role_gained", roles: ["Global Administrator"] })] }], [200, { total: 1, changes: [change("c")] }]],
    [`POST ${base}/account-changes/confirm`]: [200, { reviewed: 2, pending: 1 }] });
  renderWithProviders(<AccessReviewsView org={org("member")} />);
  const table = await screen.findByRole("group", { name: "Changes to confirm" });
  expect(within(table).getByText("Still active in Sentry")).toBeTruthy();
  expect(within(table).getByText("Global Administrator")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Confirm selected" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all on this page" }));
  fireEvent.click(within(table).getByRole("checkbox", { name: "Select Person c: New role" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirm 2 changes" }));
  expect(await sent(requests, "/account-changes/confirm")).toEqual({ ids: ["a", "b"], happened_on: null });
  await waitFor(() => expect(within(screen.getByRole("group", { name: "Changes to confirm" })).queryByText("Person a")).toBeNull());
  expect(screen.queryByRole("button", { name: /Review the access to/ })).toBeNull(); // a member starts no review
});

it("offers the day the system gives and takes the one a person corrects", async () => {
  const requests = stubApi({ ...nothing, [`GET ${base}/account-systems`]: [200, [system()]], [`GET ${base}/account-changes`]: [200, { total: 1, changes: [change("a", { opened_on: "2026-12-15" })] }],
    [`POST ${base}/account-changes/confirm`]: [200, { reviewed: 1, pending: 0 }] });
  renderWithProviders(<AccessReviewsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review Person a: Joined" }));
  const date = screen.getByLabelText("Date it happened") as HTMLInputElement;
  expect(date.value).toBe("2026-12-15");
  fireEvent.change(date, { target: { value: "2026-12-14" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  expect(await sent(requests, "/account-changes/confirm")).toEqual({ ids: ["a"], happened_on: "2026-12-14" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("turns a change that should not have happened into a task", async () => {
  const requests = stubApi({ ...nothing, [`GET ${base}/members`]: [200, [{ user_id: "u1", email: "ana@fixture.example", display_name: "Ana", role: "member" }]], [`GET ${base}/account-systems`]: [200, [system()]], [`GET ${base}/account-changes`]: [200, { total: 1, changes: [change("a", { kind: "role_gained", roles: ["Owner"] })] }],
    [`POST ${base}/account-changes/a/unexpected`]: [201, { reviewed: 1, pending: 0 }] });
  renderWithProviders(<AccessReviewsView org={org("member")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review Person a: New role" }));
  fireEvent.click(screen.getByRole("button", { name: "It should not have happened" }));
  const note = screen.getByLabelText("Why it is not right");
  expect(document.activeElement).toBe(note);
  fireEvent.change(note, { target: { value: "Nobody asked for it" } });
  await screen.findByRole("option", { name: "Ana" });
  const [owner, due] = [screen.getByLabelText("Owner") as HTMLSelectElement, screen.getByLabelText("Due date") as HTMLInputElement];
  expect([owner.required, due.required]).toEqual([true, true]); // nobody is told of a task without an owner and a date
  fireEvent.change(owner, { target: { value: "u1" } });
  fireEvent.change(due, { target: { value: "2027-01-10" } });
  fireEvent.click(screen.getByRole("button", { name: "Create the task" }));
  expect(await sent(requests, "/a/unexpected")).toEqual({ title: "Put right the account of Person a in Microsoft 365", note: "Nobody asked for it", owner_user_id: "u1", due_on: "2027-01-10" });
});

it("starts a review filled in from the last reading", async () => {
  const requests = stubApi({ ...nothing, [`GET ${base}/account-systems`]: [200, [system({ still_active: 1 }), system({ connection_id: "c2", name: "Okta", state: "not_listed", read_at: null, total: 0 }),
    system({ connection_id: "c3", name: "Slack", state: "waiting", read_at: null, unread_at: "2026-12-20T08:00:00Z", unread_reason: "denied", total: 0 })]],
  [`GET ${base}/account-changes`]: [200, { total: 0, changes: [] }], [`POST ${base}/account-systems/c1/access-review`]: [201, { id: "r9" }] });
  renderWithProviders(<AccessReviewsView org={org("owner")} />);
  const table = await screen.findByRole("group", { name: "Accounts in your systems" });
  expect(within(table).getByText("Grulla does not read the accounts of this system")).toBeTruthy();
  expect(within(table).getByText("Not read on 20 Dec 2026")).toBeTruthy();
  expect(within(table).getByRole("link", { name: "1 active after leaving" }).getAttribute("href")).toBe("/app/accounts?org=primary&id=c1&state=still_active");
  expect(screen.queryByText("Changes to confirm")).toBeNull();
  fireEvent.click(within(table).getByRole("button", { name: "Review the access to Microsoft 365" }));
  fireEvent.change(screen.getByLabelText("Review name"), { target: { value: "Q4" } });
  fireEvent.change(screen.getByLabelText("Accounts to review"), { target: { value: "roles" } });
  fireEvent.click(screen.getByRole("button", { name: "Start the review" }));
  expect(await sent(requests, "/c1/access-review")).toEqual({ title: "Q4", due_on: null, only_with_roles: true });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/access-review?org=primary&id=r9"));
});

it("asks for no account when an auditor reads the page", async () => {
  const requests = stubApi(nothing);
  renderWithProviders(<AccessReviewsView org={org("auditor")} />);
  await screen.findByText("No access reviews yet.");
  expect(requests.some((r) => r.url.includes("/account-"))).toBe(false);
});

it("lists, searches and filters the accounts of a system", async () => {
  const requests = stubApi({
    [`GET ${base}/account-systems/c1/accounts`]: [200, { system: system({ name: "Sentry" }), total: 3, accounts: [account("a", { still_active: true }), account("b", { state: "gone", gone_at: "2026-12-19T08:00:00Z" }), account("c", { state_known: false, name: "", roles: ["Owner"] })] }],
    [`GET ${base}/account-changes`]: [200, { total: 1, changes: [change("z", { outcome: "unexpected", happened_on: "2026-12-18", reviewed_by: "ana@fixture.example" })] }],
  });
  renderWithProviders(<AccountsView org={org("member")} connection="c1" show="still_active" />);
  const table = await screen.findByRole("region", { name: "Accounts in Sentry" });
  expect(new URL(requests[0]!.url).searchParams.get("state")).toBe("still_active");
  expect(within(table).getByText("Active after leaving")).toBeTruthy();
  expect(within(table).getByText("Gone since 19 Dec 2026")).toBeTruthy();
  expect(within(table).getByText("Not given by the system")).toBeTruthy();
  expect(within(table).getByText("c@fixture.example")).toBeTruthy(); // no name: the email stands for it
  fireEvent.change(screen.getByLabelText("Name or email"), { target: { value: " ana " } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  fireEvent.change(screen.getByLabelText("Show"), { target: { value: "" } });
  await waitFor(() => { const last = new URL(requests.filter((r) => r.url.includes("/accounts?")).at(-1)!.url).searchParams; expect([last.get("q"), last.get("state"), last.get("offset")]).toEqual(["ana", null, "0"]); });
  expect(await screen.findByText("1 change reviewed")).toBeTruthy();
  expect(screen.getByText("Reviewed by ana@fixture.example")).toBeTruthy();
});
