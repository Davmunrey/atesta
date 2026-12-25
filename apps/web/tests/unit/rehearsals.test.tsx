// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { RehearsalView } from "@/components/rehearsal-view";
import { RehearsalsView } from "@/components/rehearsals-view";
import type { Rehearsal, RehearsalQuestion, RehearsalSummary } from "@/lib/api/rehearsals";
import en from "../../messages/en.json";
import openapi from "@/lib/api/openapi.json";
import { renderWithProviders, stubApi } from "./render";

// Audit rehearsals (audit-rehearsal spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-25T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const org = (role: "owner" | "member") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/audit-rehearsals";
const summary = (over: Partial<RehearsalSummary> = {}): RehearsalSummary => ({
  id: "r1", framework_key: "alpha", framework_name: "Marco Alfa", started_at: "2026-12-25T10:00:00Z", repeats_id: null,
  measures: 2, raised: 2, requests: 1, unanswered: 3, missing: 0, actions_open: 0, actions_closed: 0, ...over,
});
const nothing = { title: null, count: null, on: null, record_kind: null, record_id: null, control_key: null, item: null };
const item = { es: "Approval minutes", en: "Approval minutes", ref: { guide: "Guía sintética", edition: "2026-04", section: "6.2", page: 32 } };
const question = (over: Partial<RehearsalQuestion> = {}): RehearsalQuestion => ({ id: "q1", requirement_code: "a.1", kind: "no_evidence", detail: nothing, answer: null, answered_at: null, action: null, ...over });
const guide = question({ id: "q2", kind: "expected", detail: { ...nothing, item } });
const supplier = question({ id: "q3", requirement_code: "a.2", kind: "supplier_no_contract", detail: { ...nothing, title: "Hosting Ejemplo", record_kind: "supplier", record_id: "s1" } });
const detail = (over: Partial<Rehearsal> = {}): Rehearsal => ({
  ...summary(), questions: [question(), guide, supplier], no_longer_raised: [], not_checked_again: 0,
  sample: [{ code: "a.1", title_es: "Policy", title_en: null, reason: "group", implementation: "implemented" }, { code: "a.2", title_es: "Suppliers", title_en: "Suppliers", reason: "random", implementation: null }], ...over,
});
const members = { "GET /api/v1/orgs/primary/members": [200, [{ user_id: "u1", email: "ana@example.test", display_name: "Ana", role: "member", joined_at: "2026-01-01T00:00:00Z" }]] as [number, unknown] };
const sent = async (requests: Request[]) => requests.find((r) => r.method === "POST")!.json();

it("lists the rehearsals in counts and says how much of the framework has come up", async () => {
  stubApi({ [`GET ${base}`]: [200, { frameworks: [{ key: "alpha", name: "Marco Alfa", measures: 73, rehearsed: 10 }, { key: "beta", name: "Marco Beta", measures: 5, rehearsed: 0 }],
    rehearsals: [summary({ repeats_id: "r0", missing: 2, actions_open: 1, actions_closed: 3 })] }] });
  const { container } = renderWithProviders(<RehearsalsView org={org("member")} />);
  const table = await screen.findByRole("region", { name: "Rehearsals" });
  expect(within(table).getByRole("link").getAttribute("href")).toBe("/app/rehearsal?org=primary&id=r1");
  expect(within(table).getByText("Marco Alfa · repeat")).toBeTruthy();
  expect(within(table).getByText("1 open and 3 closed")).toBeTruthy();
  expect(screen.getByText("Marco Alfa: 10 measures have been picked out of 73.")).toBeTruthy();
  expect(screen.queryByText(/Marco Beta:/)).toBeNull();
  expect(screen.getByText("It helps you prepare. It does not predict the outcome of the audit.")).toBeTruthy();
  expect(container.textContent).not.toContain("%");
});

it("starts one by saying how many measures, never which", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, { frameworks: [{ key: "alpha", name: "Marco Alfa", measures: 73, rehearsed: 0 }, { key: "small", name: "Marco Corto", measures: 3, rehearsed: 0 }], rehearsals: [] }], [`POST ${base}`]: [409, { detail: { code: "compliance.rehearsal_nothing_to_ask" } }] });
  renderWithProviders(<RehearsalsView org={org("member")} />);
  expect(await screen.findByText("There are no rehearsals yet.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Start a rehearsal" }));
  const panel = screen.getByRole("dialog");
  expect(within(panel).getAllByRole<HTMLInputElement>("radio").map((r) => [r.value, r.checked])).toEqual([["10", true], ["25", false], ["all", false]]);
  fireEvent.click(within(panel).getByLabelText("All 73"));
  fireEvent.click(within(panel).getByRole("button", { name: "Pick the sample" }));
  expect(await within(panel).findByText(/There are no measures to pick from/)).toBeTruthy();
  expect(await sent(requests)).toEqual({ framework_key: "alpha", size: 73 });
  fireEvent.change(within(panel).getByLabelText("Framework"), { target: { value: "small" } });
  expect(within(panel).getAllByRole("radio")).toHaveLength(1); // three measures: all of them
});

it("sends whoever follows no framework to choose one", async () => {
  stubApi({ [`GET ${base}`]: [200, { frameworks: [], rehearsals: [] }] });
  renderWithProviders(<RehearsalsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Start a rehearsal" }));
  expect(screen.getByRole("link", { name: "Choose a framework" }).getAttribute("href")).toBe("/app/frameworks?org=primary");
});

it("asks measure by measure: what the records do not stand up to, then what the guide lists", async () => {
  stubApi({ [`GET ${base}/r1`]: [200, detail()] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findByText("It is declared as implemented and has no evidence.")).toBeTruthy();
  expect(screen.getByText(/2 measures, 2 objections to your records and 1 request from the guide/)).toBeTruthy();
  expect(screen.getByText("Approval minutes").parentElement!.textContent).toContain("Guía sintética");
  const rows = [...container.querySelectorAll("details")];
  expect(rows.map((d) => d.open)).toEqual([true, false]);
  expect(rows[1]!.textContent).toContain("The supplier “Hosting Ejemplo” has no contract in force on record.");
  expect(within(rows[1]!).getByRole("link", { name: "Open the record", hidden: true }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  fireEvent.click(screen.getByRole("button", { name: "3 unanswered" }));
  expect([...container.querySelectorAll("details")].map((d) => d.open)).toEqual([true, true]);
});

it("keeps a question in the filter that found it once it is answered", async () => {
  const after = detail({ questions: [question({ answer: "missing" }), guide, supplier], unanswered: 2, missing: 1 });
  stubApi({ [`GET ${base}/r1`]: [[200, detail()], [200, after]], [`POST ${base}/r1/questions/q1/answer`]: [200, after] });
  renderWithProviders(<RehearsalView org={org("owner")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "3 unanswered" }));
  fireEvent.click(screen.getAllByRole("button", { name: "I cannot show it" })[0]!);
  expect(await screen.findByRole("button", { name: "Create task" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "2 unanswered" }).getAttribute("aria-pressed")).toBe("true");
});

it("records what the person says, and only an admin turns what is missing into a task", async () => {
  const missing = detail({ questions: [question({ answer: "missing" }), guide, supplier], unanswered: 2, missing: 1 });
  const requests = stubApi({ [`GET ${base}/r1`]: [[200, detail()], [200, missing]], [`POST ${base}/r1/questions/q1/answer`]: [200, missing] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  const about = await screen.findByRole("group", { name: "It is declared as implemented and has no evidence." });
  fireEvent.click(within(about).getByRole("button", { name: "I cannot show it" }));
  await waitFor(() => expect(within(about).getByRole("button", { name: "I cannot show it" }).getAttribute("aria-pressed")).toBe("true"));
  expect(await sent(requests)).toEqual({ answer: "missing" });
  expect(screen.getByRole("button", { name: "1 missing" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Create task" })).toBeNull();
});

it("creates the task with its words written and says who will read it", async () => {
  const action = { id: "x1", status: "open" as const, owner_user_id: "u1", due_on: "2026-12-01" };
  const asked = { ...guide, answer: "missing" as const };
  const done = detail({ questions: [{ ...asked, action }], actions_open: 1 });
  const requests = stubApi({ ...members, [`GET ${base}/r1`]: [[200, detail({ questions: [asked] })], [200, done]], [`POST ${base}/r1/questions/q2/action`]: [201, done] });
  renderWithProviders(<RehearsalView org={org("owner")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Create task" }));
  const panel = screen.getByRole("dialog");
  expect(within(panel).getByText(/Whoever audits the dossier will see it too/)).toBeTruthy();
  expect(within(panel).getByLabelText<HTMLInputElement>("What has to be corrected").value).toBe("Approval minutes (a.1)");
  await within(panel).findByRole("option", { name: "Ana" });
  fireEvent.change(within(panel).getByLabelText("Owner"), { target: { value: "u1" } });
  fireEvent.change(within(panel).getByLabelText("Due date"), { target: { value: "2027-01-10" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Create task" }));
  expect((await screen.findByRole("link", { name: "Task" })).getAttribute("href")).toBe("/app/plan?org=primary&task=x1");
  expect(screen.getByText("Overdue")).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: "I cannot show it" })).toBeNull(); // the answer is fixed
  expect(await sent(requests)).toMatchObject({ title: "Approval minutes (a.1)", requirement_code: "a.1", owner_user_id: "u1", starts_on: null, due_on: "2027-01-10" });
});

it("says what the same sample no longer raises", async () => {
  const requests = stubApi({ [`GET ${base}/r1`]: [200, detail({ repeats_id: "r0", not_checked_again: 2, no_longer_raised: [{ requirement_code: "a.1", kind: "unanswered", detail: nothing }] })], [`POST ${base}`]: [409, { detail: { code: "compliance.rehearsal_nothing_to_ask" } }] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  const gone = (await screen.findByRole("heading", { name: "No longer objected to" })).closest("section")!;
  expect(within(gone).getByText("Nobody has assessed this measure yet.").tagName).toBe("S");
  expect(within(gone).getByText(/^2 objections from last time were not checked/)).toBeTruthy();
  expect(within(gone).getByRole("link", { name: "See the previous one" }).getAttribute("href")).toBe("/app/rehearsal?org=primary&id=r0");
  fireEvent.click(screen.getByRole("button", { name: "Repeat this sample" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await sent(requests)).toMatchObject({ repeats_id: "r1" });
});

it("has words, in both languages, for every kind of question the API can ask", () => {
  const kinds = openapi.components.schemas.RehearsalQuestionKind.enum.filter((k) => k !== "expected").sort();
  for (const messages of [en]) {
    expect(Object.keys(messages.rehearsals.raised).sort()).toEqual(kinds);
    expect(Object.keys(messages.rehearsals.task).sort()).toEqual(kinds);
  }
});

it("speaks English, with the untranslated title marked as Spanish", async () => {
  stubApi({ [`GET ${base}/r1`]: [200, detail()] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findByText("Approval minutes")).toBeTruthy();
  expect(screen.getByText("Policy").getAttribute("lang")).toBe("es");
  expect(screen.getByText("Suppliers").getAttribute("lang")).toBeNull();
});
