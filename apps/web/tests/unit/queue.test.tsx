// @vitest-environment jsdom
/** The queue as the way into the console (queue spec, issue 733). */
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { useVisit } from "@/components/queue-place";
import { following, whenOf } from "@/lib/queue";
import { useMutation } from "@/lib/api/use-mutation";
import type { Attention } from "@/components/readiness";
import { renderWithProviders, stubApi } from "./render";

// A small router: a link or a push moves the address, and the shell reads it again.
const readers = new Set<() => void>();
const arrive = () => { for (const read of readers) read(); };
let moved = arrive;
vi.mock("next/navigation", () => ({
  usePathname: () => {
    const [, again] = useState(0);
    useEffect(() => { const read = () => again((n) => n + 1); readers.add(read); return () => { readers.delete(read); }; }, []);
    return window.location.pathname;
  },
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: (url: string) => window.history.pushState(null, "", url) }),
}));
vi.mock("next/link", () => ({ default: ({ href, onClick, children, ...rest }: React.ComponentProps<"a">) =>
  <a href={href} {...rest} onClick={(e) => { onClick?.(e); if (e.ctrlKey) return; e.preventDefault(); window.history.pushState(null, "", href); moved(); }}>{children}</a> }));

const orgs = "/api/v1/orgs/primary";
const due = { item_id: null, due_at: null, clock: null, due_on: null, overdue: false, owner_user_id: null };
const late = { ...due, kind: "access_review_overdue", id: "a1", title: "Accounts", due_on: "2026-12-01", overdue: true };
const soon = { ...due, kind: "supplier_review", id: "s1", title: "Hosting", due_on: "2026-12-28" };
const undated = { ...due, kind: "policy_unapproved", id: "p1", title: "Backups" };
const readiness = { key: "alpha", name: "Alpha", status: "released", followed: true, has_axes: false, scope_defined: true, total: 10, assessed: 4, implemented: 4, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 0, overdue: 0, unowned_open: 0, unevidenced: 0, review_on: null };

let requests: Request[];
function show(url: string, { role = "owner", routines = [200, [undated, soon, late]], page = <h1>Page</h1>, ...more }: { role?: string; routines?: [number, unknown] | [number, unknown][]; page?: React.ReactNode; [route: string]: unknown } = {}) {
  window.history.replaceState(null, "", url);
  requests = stubApi({
    "GET /api/v1/me": [200, { id: "me", email: "queue@example.test", email_verified: true, locale: "en", memberships: [{ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null }] }],
    [`GET ${orgs}/readiness`]: [200, [readiness]], [`GET ${orgs}/members`]: [200, []], [`GET ${orgs}/my-work`]: [200, []],
    [`GET ${orgs}/my-work/corrective-actions`]: [200, []], [`GET ${orgs}/audit-questions`]: [200, []],
    [`GET ${orgs}/routines/due`]: routines, [`GET ${orgs}/plan`]: [200, { today: "2026-12-25", items: [], milestones: [] }],
    ...(more as Parameters<typeof stubApi>[0]),
  });
  renderWithProviders(<AppLayout>{page}</AppLayout>);
}
const menu = () => screen.findByRole("navigation", { name: "Organization sections" });
const pressed = (nav: HTMLElement) => within(nav).getAllByRole("button", { pressed: true }).map((b) => b.textContent);
const tasks = (nav: HTMLElement) => [...nav.querySelectorAll(".queue li a .queue-text")].map((a) => a.textContent);

beforeEach(() => { localStorage.clear(); vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-25T10:00:00Z") }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("the order", () => {
  const at = (group: Attention["group"], day: string) => whenOf({ group, due: Date.parse(day) }, "2026-12-25");
  it("puts deadlines and what is overdue in now, seven days in this week, and the rest later", () => {
    expect([at(0, "2027-02-01"), at(1, "2026-12-01")]).toEqual(["now", "now"]);
    expect([at(2, "2026-12-30"), at(3, "2027-01-01")]).toEqual(["week", "week"]);
    expect([at(3, "2027-01-02"), whenOf({ group: 3, due: Number.MAX_SAFE_INTEGER }, "2026-12-25")]).toEqual(["later", "later"]);
  });

  it("goes to the next one, and round to the first after the last", () => {
    const items = ["a", "b", "c"].map((key) => ({ key }) as Attention);
    expect(following(items, { key: "a", index: 0 })).toEqual({ done: false, next: items[1] });
    expect(following(items, { key: "c", index: 2 })).toEqual({ done: false, next: items[0] });
    expect(following(items, { key: "gone", index: 1 })).toEqual({ done: true, next: items[1] });
    expect(following(items, { key: "gone", index: 3 })).toEqual({ done: true, next: items[0] });
    expect(following([items[0]!], { key: "a", index: 0 })).toEqual({ done: false, next: null });
    expect(following([], { key: "a", index: 0 })).toEqual({ done: true, next: null });
  });

  it("still finds the open task when others alike have joined it in one line", () => {
    const joined = { key: "alike", covers: ["a", "b"] } as Attention;
    const other = { key: "c" } as Attention;
    expect(following([joined, other], { key: "a", index: 0 })).toEqual({ done: false, next: other });
    expect(following([joined], { key: "a", index: 0 })).toEqual({ done: false, next: null });
    const [a, b] = [{ key: "a" }, { key: "b" }] as Attention[]; // and when the line comes apart again
    expect(following([a!, b!, other], { key: "alike", covers: ["a", "b"], index: 0 })).toEqual({ done: false, next: other });
  });
});

describe("the menu", () => {
  it("opens on the queue at home, in order, with how many wait", async () => {
    show("/app/org?org=primary");
    const nav = await menu();
    await waitFor(() => expect(tasks(nav)).toEqual([
      "Finish the access review “Accounts” (due 1 December 2026)", "Review the supplier “Hosting” by 28 December 2026", "Record the approval of the policy “Backups”", "Assess 6 pending measures of Alpha"]));
    expect(within(nav).getAllByText(/^(Now|This week|Later) \(\d\)$/).map((e) => e.textContent)).toEqual(["Now (1)", "This week (1)", "Later (2)"]);
    expect(screen.getByText("Later (2)").closest("details")!.open).toBe(false);
    expect(pressed(nav)).toEqual(["Queue44 tasks waiting"]);
    expect(within(nav).getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBe("page");
  });

  it.each([["/app/risks", "Records"], ["/app/supplier", "Records"], ["/app/settings", "Records"], ["/app/audits", "Audit"], ["/app/rehearsal", "Audit"], ["/app/plan", "Queue"], ["/app/my-work", "Queue"]])("opens on the tab that holds %s", async (path, tab) => {
    show(`${path}?org=primary`, { routines: [200, []], [`GET ${orgs}/readiness`]: [200, []] });
    expect(pressed(await menu())).toEqual([tab]);
  });

  it("keeps the tab a person chose until they change section", async () => {
    show("/app/org?org=primary");
    const nav = await menu();
    fireEvent.click(within(nav).getByRole("button", { name: "Audit" }));
    expect(pressed(nav)).toEqual(["Audit"]);
    fireEvent.click(within(nav).getByRole("button", { name: "Records" }));
    fireEvent.click(await within(nav).findByRole("link", { name: "Risks" }));
    expect(pressed(nav)).toEqual(["Records"]);
    expect(within(nav).getByRole("link", { name: "Risks" }).getAttribute("aria-current")).toBe("page");
  });

  it("ends with the next step of the framework under way", async () => {
    show("/app/org?org=primary", { routines: [200, []] });
    const nav = await menu();
    await waitFor(() => expect(tasks(nav)).toEqual(["Assess 6 pending measures of Alpha"]));
  });

  it("says when part of it did not load, and asks again", async () => {
    show("/app/org?org=primary", { routines: [[500, {}], [200, [late]]] });
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(tasks(nav)).toHaveLength(2));
    expect(within(nav).queryByText("Part of the queue did not load.")).toBeNull();
  });

  it("gives a member their part of the plan first, then what the home asks of them", async () => {
    const work = (title: string, extra: object) => ({ kind: "task", action_id: title, title_es: title, title_en: null, owner_user_id: "me", may: true, starts_on: null, due_on: null, due_at: null, overdue: false, clock: null, record: null, owned_in: null, framework_key: null, risk_id: null, code: null, given_by: null, ...extra });
    show("/app/org?org=primary", { role: "member", [`GET ${orgs}/plan`]: [200, { today: "2026-12-25", milestones: [], items: [work("Overdue one", { due_on: "2026-12-20", overdue: true }), work("Next week", { due_on: "2026-12-29" }), work("Someone else's", { owner_user_id: "other" }), work("No date", {})] }] });
    const nav = await menu();
    await waitFor(() => expect(tasks(nav)).toEqual(["Overdue one", "Next week", "No date"]));
    expect(requests.some((r) => r.url.endsWith("/readiness"))).toBe(false);
  });

  it("tells apart two follow-ups of one supplier", async () => {
    const followup = (item_id: string, title: string) => ({ kind: "supplier_followup", item_id, title_es: title, title_en: null, owner_user_id: "me", may: null, starts_on: null, due_on: "2026-12-29", due_at: null, overdue: false, clock: null, record: null, owned_in: { kind: "followup", id: "s1" }, action_id: null, framework_key: null, risk_id: null, code: null, given_by: null });
    show("/app/org?org=primary", { role: "member", [`GET ${orgs}/plan`]: [200, { today: "2026-12-25", milestones: [], items: [followup("f1", "Daily copies"), followup("f2", "New contract")] }] });
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /New contract/ }));
    await waitFor(() => expect(within(nav).getAllByRole("link", { current: "page" }).map((a) => a.textContent)).toEqual([expect.stringContaining("New contract")]));
  });

  it("moves with the clock on a console left open", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"], now: new Date("2026-12-25T10:00:00Z") });
    show("/app/org?org=primary", { routines: [200, [{ ...soon, due_on: "2027-01-02" }]] });
    const nav = await menu();
    await waitFor(() => expect(within(nav).getByText(/^Later/)).toBeTruthy());
    vi.setSystemTime(new Date("2026-12-26T10:00:00Z"));
    act(() => { vi.advanceTimersByTime(60_000); });
    expect(within(nav).getByText(/^This week/)).toBeTruthy();
  });

  it("leaves an auditor's menu as it was, and asks for no queue", async () => {
    show("/app/org?org=primary", { role: "auditor" });
    const nav = await menu();
    await waitFor(() => expect(within(nav).getByRole("link", { name: "Audits" })).toBeTruthy());
    expect(within(nav).getByRole("link", { name: "Overview" })).toBeTruthy();
    expect(within(nav).queryByRole("button", { name: "Queue" })).toBeNull();
    expect(requests.filter((r) => /routines\/due|\/plan|my-work|readiness/.test(r.url))).toEqual([]);
  });
});

describe("from one task to the next", () => {
  const bar = () => screen.queryByRole("complementary", { name: "Next in the queue" });

  it("offers the next one at the foot of a page opened from the queue, and only there", async () => {
    show("/app/org?org=primary");
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }));
    expect(window.location.pathname).toBe("/app/access-review");
    expect(pressed(nav)[0]).toContain("Queue");
    expect(within(nav).getByRole("link", { name: /Accounts/ }).getAttribute("aria-current")).toBe("page");
    expect(bar()!.textContent).toContain("Next: Review the supplier “Hosting”");
    expect(within(bar()!).getByRole("link", { name: "Next task" }).className).toBe("dashboard-button"); // the page's own button leads
    fireEvent.click(within(bar()!).getByRole("link", { name: "Next task" }));
    expect(window.location.pathname).toBe("/app/supplier");
    expect(bar()!.textContent).toContain("Next: Record the approval");
    fireEvent.click(within(nav).getByRole("button", { name: "Records" })); // a look at another tab
    expect(bar()).not.toBeNull();
    fireEvent.click(within(nav).getByRole("link", { name: "Risks" }));
    expect(bar()).toBeNull();
  });

  it("does not follow a link opened in another tab", async () => {
    show("/app/access-reviews?org=primary");
    const nav = await menu();
    fireEvent.click(within(nav).getByRole("button", { name: /Queue/ }));
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }), { ctrlKey: true });
    expect(bar()).toBeNull();
  });

  it("asks again after a save, and says the task has left, never that a requirement is met", async () => {
    function Save() { const m = useMutation({ mutationFn: async () => 1 }); return <button type="button" onClick={() => m.mutate()}>Save it</button>; }
    show("/app/org?org=primary", { routines: [[200, [late, soon]], [200, [late, soon]], [200, [soon]]], page: <Save /> });
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }));
    await waitFor(() => expect(requests.filter((r) => r.url.endsWith("/routines/due"))).toHaveLength(2)); // once more on the way to the page
    fireEvent.click(screen.getByRole("button", { name: "Save it" }));
    await waitFor(() => expect(tasks(nav)).toEqual(["Review the supplier “Hosting” by 28 December 2026", "Assess 6 pending measures of Alpha"]));
    expect(bar()!.textContent).toContain("This task has left your queue.Next: Review the supplier “Hosting”");
    expect(within(bar()!).getByRole("link", { name: "Next task" }).className).toBe("button-primary");
  });

  it("brings to the menu the register that has just had its first record (#844)", async () => {
    function Save() { const m = useMutation({ mutationFn: async () => 1 }); return <button type="button" onClick={() => m.mutate()}>Save it</button>; }
    const suppliers = (used: boolean): [number, unknown] => [200, [{ key: "suppliers", needed: false, used }]];
    show("/app/policies?org=primary", { [`GET ${orgs}/record-use`]: [suppliers(false), suppliers(true)], page: <Save /> });
    const nav = await menu();
    await waitFor(() => expect(within(nav).queryByRole("link", { name: "Suppliers" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Save it" }));
    expect(await within(nav).findByRole("link", { name: "Suppliers" })).toBeTruthy();
  });

  it("opens another task of the framework on the screen, and reads again what it is about", async () => {
    const alpha = { ...readiness, unowned_open: 3, unevidenced: 2 };
    function Visits() { return <p>{`visit ${useVisit()} ${window.location.hash}`}</p>; }
    show("/app/org?org=primary", { routines: [200, []], [`GET ${orgs}/readiness`]: [200, [alpha]], page: <Visits /> });
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /without an owner/ }));
    expect(screen.getByText("visit 0 #assign")).toBeTruthy();
    fireEvent.click(within(bar()!).getByRole("link", { name: "Next task" }));
    expect(screen.getByText("visit 1 #without-evidence")).toBeTruthy();
    expect(within(nav).getByRole("link", { name: /without any evidence/ }).getAttribute("aria-current")).toBe("page");
  });

  it("forgets a task whose page never arrived", async () => {
    show("/app/org?org=primary");
    const nav = await menu();
    moved = () => {}; // slow, and they go somewhere else
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }));
    moved = arrive;
    const go = (url: string) => act(() => { window.history.pushState(null, "", url); arrive(); });
    go("/app/risks?org=primary");
    go("/app/access-review?org=primary&id=a1");
    expect(bar()).toBeNull();
  });

  it("leaves the bar behind when the page shows another record", async () => {
    show("/app/org?org=primary", { routines: [200, [late, { ...late, id: "a2", title: "Admins" }]] });
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }));
    fireEvent.click(within(bar()!).getByRole("link", { name: "Next task" }));
    expect(window.location.search).toContain("id=a2");
    expect(bar()).not.toBeNull();
    act(() => { window.history.pushState(null, "", "/app/access-review?org=primary&id=a1"); arrive(); });
    expect(bar()).toBeNull();
    expect(within(nav).queryByRole("link", { current: "page", name: /Admins/ })).toBeNull();
  });

  it("does not start the framework page again from the very same address, and shows its top when there is no part to go to", async () => {
    const scroll = vi.fn();
    vi.stubGlobal("scrollTo", scroll);
    function Visits() { return <p>{`visit ${useVisit()}`}</p>; }
    show("/app/framework?org=primary&framework=alpha#assign", { routines: [200, []], [`GET ${orgs}/readiness`]: [200, [{ ...readiness, unowned_open: 3 }]], page: <Visits /> });
    const nav = await menu();
    fireEvent.click(within(nav).getByRole("button", { name: /Queue/ }));
    fireEvent.click(await within(nav).findByRole("link", { name: /without an owner/ }));
    expect(screen.getByText("visit 0")).toBeTruthy();
    expect(scroll).not.toHaveBeenCalled();
    fireEvent.click(within(bar()!).getByRole("link", { name: "Next task" }));
    expect(screen.getByText("visit 1")).toBeTruthy();
    expect(scroll).toHaveBeenCalledWith(0, 0);
    expect(document.activeElement?.id).toBe("main-content");
  });

  it("keeps the menu and the bar until the next page arrives", async () => {
    show("/app/org?org=primary");
    const nav = await menu();
    fireEvent.click(await within(nav).findByRole("link", { name: /Accounts/ }));
    moved = () => {}; // the next page is slow
    fireEvent.click(within(bar()!).getByRole("link", { name: "Next task" }));
    expect(pressed(nav)[0]).toContain("Queue");
    expect(bar()).not.toBeNull();
    moved = arrive;
    act(arrive);
    await waitFor(() => expect(bar()!.textContent).toContain("Next: Record the approval"));
  });
});
