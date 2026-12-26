// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Portfolio } from "@/components/portfolio";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const m = (id: string, name: string, role: "owner" | "auditor" = "owner") => ({ organization_id: id, organization_name: name, role, access_expires_on: role === "auditor" ? "2027-01-01" : null, closure_erase_after: null });
const summary = (frameworks: number, assessed: number, total: number, overdue: number, pending = 0, pendingOverdue = 0, last: string | null = null) => ({
  frameworks_in_progress: frameworks, assessed, total, overdue, pending, pending_overdue: pendingOverdue, last_assessed_at: last,
});
const row = (id: string, name: string, role: "owner" | "auditor", s: ReturnType<typeof summary> | null) => ({ organization_id: id, organization_name: name, role, summary: s });
const names = (table: HTMLElement) => within(table).getAllByRole("link").map((a) => a.textContent);

it("shows the server's rows in the server's order, from one request, and summarises them", async () => {
  // Most urgent first is decided by the API (issue 228): the page keeps the order it is given.
  const calls = stubApi({
    "GET /api/v1/portfolio": [200, { not_shown: 0, next_offset: null, rows: [
      row("urgent", "Urgente S.A.", "owner", summary(1, 10, 73, 3, 2, 1)),
      row("calm", "Calma S.L.", "owner", summary(1, 73, 73, 0, 0, 0, "2026-11-20T10:00:00Z")),
      row("fresh", "Nueva S.L.", "auditor", summary(0, 0, 0, 0)),
    ] }],
  });
  renderWithProviders(<Portfolio memberships={[m("calm", "Calma S.L."), m("urgent", "Urgente S.A."), m("fresh", "Nueva S.L.", "auditor")]} />);
  const table = await screen.findByRole("table");
  expect(names(table)).toEqual(["Calma S.L.", "Urgente S.A.", "Nueva S.L."]); // what the session knows, while loading
  expect(within(table).getAllByText("Loading…")).toHaveLength(3);
  // Nobody has counted yet, so no count is shown: only how far the reading is (issue 634).
  expect(screen.getByText("Reading: 0 of 3")).toBeTruthy();
  expect(screen.queryByText(/with something overdue/)).toBeNull();
  await vi.waitFor(() => { if (names(table)[0] !== "Urgente S.A.") throw new Error(String(names(table))); });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(names(table)).toEqual(["Urgente S.A.", "Calma S.L.", "Nueva S.L."]);
  expect(within(rows[0]!).getByText("10 of 73")).toBeTruthy();
  expect(within(rows[0]!).getByText("3")).toBeTruthy();
  expect(within(rows[0]!).getByText("2 (1 overdue)")).toBeTruthy();
  expect(within(rows[0]!).getByText(/1 framework in progress/)).toBeTruthy();
  expect(within(rows[2]!).getByText("Not started")).toBeTruthy();
  expect(within(rows[2]!).getByText(/auditor/)).toBeTruthy();
  const list = screen.getByRole("list", { name: "Portfolio summary" });
  expect(within(list).getByText("3 organizations")).toBeTruthy();
  expect(within(list).getByText("1 with something overdue")).toBeTruthy();
  expect(within(list).getByText("1 not started")).toBeTruthy();
  expect(within(list).queryByText(/more organization not shown/)).toBeNull();
  expect(calls.map((c) => new URL(c.url).pathname)).toEqual(["/api/v1/portfolio"]); // one request, whatever the number of organizations
});

it("keeps the other rows when one organization could not be read, in English", async () => {
  stubApi({
    "GET /api/v1/portfolio": [200, { not_shown: 0, next_offset: null, rows: [
      row("ok", "Fine Ltd", "owner", summary(1, 5, 10, 0)),
      row("broken", "Broken Ltd", "owner", null),
    ] }],
  });
  renderWithProviders(<Portfolio memberships={[m("ok", "Fine Ltd"), m("broken", "Broken Ltd")]} />);
  expect(await screen.findByText("5 of 10")).toBeTruthy();
  expect(await screen.findByText("Could not load")).toBeTruthy();
});

it("says why an organization that asks for Microsoft or Google is not read (issue 846)", async () => {
  stubApi({ "GET /api/v1/portfolio": [200, { not_shown: 0, next_offset: null, rows: [row("a", "Alfa", "owner", null)] }] });
  renderWithProviders(<Portfolio signIn="email" memberships={[{ ...m("a", "Alfa"), company_sign_in_only: true }]} />);
  expect(await screen.findByText("Only with Microsoft or Google")).toBeTruthy();
  expect(screen.queryByText("Could not load")).toBeNull();
});

it("says how many organizations the server left out, and counts them", async () => {
  stubApi({ "GET /api/v1/portfolio": [200, { not_shown: 2, next_offset: null, rows: [row("a", "Alfa", "owner", summary(0, 0, 0, 0))] }] });
  renderWithProviders(<Portfolio memberships={[m("a", "Alfa"), m("b", "Beta"), m("c", "Gamma")]} />);
  expect(await screen.findByText("2 more organizations not shown")).toBeTruthy();
  expect(screen.getByText("3 organizations")).toBeTruthy();
});

it("says every row could not be loaded when the request fails", async () => {
  stubApi({ "GET /api/v1/portfolio": [500, {}] });
  renderWithProviders(<Portfolio memberships={[m("a", "Alfa"), m("b", "Beta")]} />);
  expect(await screen.findAllByText("Could not load")).toHaveLength(2);
  expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["Alfa", "Beta"]);
});

const part = (next: number | null, ...rows: ReturnType<typeof row>[]) => ({ not_shown: 0, next_offset: next, rows });
const three = [m("a", "Alfa"), m("b", "Beta"), m("c", "Gamma")];

it("fills in the first figures where each organization is, and orders by urgency once all are read (#634)", async () => {
  let answer: (r: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn((request: Request) => new URL(request.url).searchParams.get("offset") === "0"
    ? Promise.resolve(Response.json(part(25, row("b", "Beta", "owner", summary(1, 5, 10, 1)), row("a", "Alfa", "owner", summary(0, 0, 0, 0)))))
    : new Promise<Response>((resolve) => { answer = resolve; })));
  renderWithProviders(<Portfolio memberships={three} />);
  const table = await screen.findByRole("table");
  expect(await screen.findByText("Reading: 2 of 3")).toBeTruthy();
  expect(names(table)).toEqual(["Alfa", "Beta", "Gamma"]); // nothing moves under the reader
  expect(within(table).getByText("5 of 10")).toBeTruthy();
  expect(within(table).getAllByText("Loading…")).toHaveLength(1);
  answer(Response.json(part(null, row("c", "Gamma", "owner", summary(1, 1, 10, 4)))));
  await waitFor(() => expect(names(table)).toEqual(["Gamma", "Beta", "Alfa"]));
  expect(screen.getByText("2 with something overdue")).toBeTruthy();
  expect(screen.queryByText(/Reading/)).toBeNull();
});

it("keeps what it read when a later part fails (#634)", async () => {
  stubApi({ "GET /api/v1/portfolio": [[200, part(25, row("a", "Alfa", "owner", summary(1, 5, 10, 0)))], [500, {}]] });
  renderWithProviders(<Portfolio memberships={three} />);
  expect(await screen.findAllByText("Could not load")).toHaveLength(2);
  expect(screen.getByText("5 of 10")).toBeTruthy();
  expect(screen.queryByText(/with something overdue/)).toBeNull(); // still not all counted
});

it("asks for a small first part and larger ones after it when there are many (#634)", async () => {
  const many = Array.from({ length: 30 }, (_, i) => m(`o${i}`, `Org ${i}`));
  const calls = stubApi({ "GET /api/v1/portfolio": [[200, part(10, row("o0", "Org 0", "owner", summary(1, 5, 10, 0)))], [200, part(null, row("o1", "Org 1", "owner", summary(1, 6, 10, 0)))]] });
  renderWithProviders(<Portfolio memberships={many} />);
  await screen.findByText("6 of 10");
  expect(calls.map((c) => new URL(c.url).search)).toEqual(["?offset=0&limit=10", "?offset=10&limit=50"]);
});
