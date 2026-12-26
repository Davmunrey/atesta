// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { RehearsalView } from "@/components/rehearsal-view";
import { RehearsalsView } from "@/components/rehearsals-view";
import type { Rehearsal, RehearsalDocument, RehearsalQuestion, RehearsalSummary } from "@/lib/api/rehearsals";
import en from "../../messages/en.json";
import { readMargin } from "@/lib/rehearsal-margin";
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
type Page = RehearsalDocument["requirements"][number];
const piece = (over: Partial<Page["controls"][number]["evidence"][number]> = {}) => ({ title: "Acta", statement: "Aprobada.", reference_url: null, collected_at: "2025-03-01T09:00:00Z", source_type: "manual", file_name: null, sha256: null, scan_status: null, ...over });
const control = (over: Partial<Page["controls"][number]> = {}): Page["controls"][number] => ({ key: "c1", title_es: "Gobierno", title_en: "Governance", manual: true, observed_status: null, review: null, evidence: [], evidence_total: 0, ...over });
const page = (over: Partial<Page> = {}): Page => ({ code: "a.1", title_es: "Política", title_en: null, source: null, decision: "applies", implementation: "implemented", justification: "Aprobada por dirección", controls: [control()], has_evidence: false, one_person: false, old_evidence: false, expected_evidence: null, ...over });
const paper = (...requirements: Page[]) => ({ [`GET ${base}/r1/document`]: [200, { requirements }] as [number, unknown] });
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
  stubApi({ ...paper(page()), [`GET ${base}/r1`]: [200, detail()] });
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
  stubApi({ ...paper(page()), [`GET ${base}/r1`]: [[200, detail()], [200, after]], [`POST ${base}/r1/questions/q1/answer`]: [200, after] });
  renderWithProviders(<RehearsalView org={org("owner")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "3 unanswered" }));
  fireEvent.click(screen.getAllByRole("button", { name: "I cannot show it" })[0]!);
  expect(await screen.findByRole("button", { name: "Create task" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "2 unanswered" }).getAttribute("aria-pressed")).toBe("true");
});

it("records what the person says, and only an admin turns what is missing into a task", async () => {
  const missing = detail({ questions: [question({ answer: "missing" }), guide, supplier], unanswered: 2, missing: 1 });
  const requests = stubApi({ ...paper(page()), [`GET ${base}/r1`]: [[200, detail()], [200, missing]], [`POST ${base}/r1/questions/q1/answer`]: [200, missing] });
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
  const requests = stubApi({ ...members, ...paper(page()), [`GET ${base}/r1`]: [[200, detail({ questions: [asked] })], [200, done]], [`POST ${base}/r1/questions/q2/action`]: [201, done] });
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
  const requests = stubApi({ ...paper(page()), [`GET ${base}/r1`]: [200, detail({ repeats_id: "r0", not_checked_again: 2, no_longer_raised: [{ requirement_code: "a.1", kind: "unanswered", detail: nothing }] })], [`POST ${base}`]: [409, { detail: { code: "compliance.rehearsal_nothing_to_ask" } }] });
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
  // What came after the rehearsal, or is cited by the assessment alone, is not what was objected to.
  expect(at("no_evidence", page({ controls: [control({ evidence: [piece()] })] }))).toEqual({ at: "declaration" });
  expect(at("no_evidence", page({ controls: [control({ evidence: [piece()] }), control({ key: "c2" })], has_evidence: true }))).toEqual({ at: "declaration" });
  expect(at("only_words", page({ has_evidence: true }))).toEqual({ at: "declaration" });
  expect(at("only_words", page({ controls: [control({ evidence: [piece({ reference_url: "https://example.test/a" }), piece()] })] }))).toEqual({ at: "evidence", control: 0, piece: 1 });
  const kinds = openapi.components.schemas.RehearsalQuestionKind.enum.filter((k) => k !== "expected").sort();
  for (const messages of [en]) {
    expect(Object.keys(messages.rehearsals.raised).sort()).toEqual(kinds);
    expect(Object.keys(messages.rehearsals.task).sort()).toEqual(kinds);
  }
});

it("marks an untranslated title as Spanish", async () => {
  stubApi({ ...paper(page()), [`GET ${base}/r1`]: [200, detail()] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findByText("Approval minutes")).toBeTruthy();
  expect(screen.getByText("Policy").getAttribute("lang")).toBe("es");
  expect(screen.getByText("Suppliers").getAttribute("lang")).toBeNull();
});

// Read on the document (queue spec, part 3).
const at = (kind: RehearsalQuestion["kind"], measure: Page, over: Partial<RehearsalQuestion["detail"]> = {}) =>
  readMargin([question({ kind, detail: { ...nothing, ...over } })], measure).notes[0]?.sentence;

it("finds the sentence each objection stops at, and never loses one", () => {
  const two = page({ controls: [control({ evidence: [piece()] }), control({ key: "c2", evidence: [piece({ collected_at: "2025-09-01T09:00:00Z", scan_status: "threats_found" }), piece({ collected_at: "2025-08-01T09:00:00Z" })] })] });
  expect(at("unanswered", two)).toEqual({ at: "declaration" });
  expect(at("gap_without_plan", two)).toEqual({ at: "declaration" });
  for (const kind of ["review_says_no", "review_expired", "check_fails"] as const) {
    expect(at(kind, two, { control_key: "c2" })).toEqual({ at: "result", control: 1 });
    expect(at(kind, two, { control_key: "left" })).toEqual({ at: "declaration" }); // the control is no longer mapped
  }
  expect(at("no_evidence", page())).toEqual({ at: "evidence", control: 0, piece: 0 });
  expect(at("only_words", two)).toEqual({ at: "evidence", control: 0, piece: 0 });
  expect(at("old_evidence", two, { on: "2025-08-01" })).toEqual({ at: "evidence", control: 1, piece: 1 });
  expect(at("old_evidence", two, { on: "2025-09-01" })).toEqual({ at: "declaration" }); // the blocked file is not evidence
  for (const kind of ["no_evidence", "only_words", "old_evidence"] as const) expect(at(kind, page({ controls: [] }))).toEqual({ at: "declaration" });
  const kinds = openapi.components.schemas.RehearsalQuestionKind.enum as RehearsalQuestion["kind"][];
  const { notes, rest } = readMargin(kinds.map((kind) => question({ id: kind, kind })), two);
  expect(notes.length + rest.length).toBe(kinds.length);
  expect(notes.map((n) => n.number)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  expect(rest.map((q) => q.kind)).toContain("supplier_no_contract");
});

it("puts the objection beside the marked sentence, and what no sentence says below", async () => {
  const thread = { ...supplier, requirement_code: "a.1" };
  const fails = question({ id: "q4", kind: "check_fails", detail: { ...nothing, control_key: "c1" } });
  stubApi({ ...paper(page()), [`GET ${base}/r1`]: [200, detail({ questions: [question(), fails, guide, thread] })] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findByText("Aprobada por dirección")).toBeTruthy();
  expect([...container.querySelectorAll("mark")].map((m) => m.textContent)).toEqual(["No current review", "No evidence recorded."]);
  const first = container.querySelectorAll<HTMLElement>(".margin-row")[1]!; // the control's result, cut after it
  expect(first.querySelector(".margin-notes .margin-number")!.textContent).toBe("Objection 1");
  const marked = screen.getByText("No evidence recorded.").closest<HTMLElement>(".margin-row")!;
  const notes = [...marked.querySelectorAll(".margin-notes > li")];
  expect(notes.map((n) => n.querySelector(".margin-number")!.textContent)).toEqual(["Objection 2"]);
  expect(notes[0]!.textContent).toContain("It is declared as implemented and has no evidence.");
  expect(within(notes[0] as HTMLElement).getByRole("button", { name: "I can show it" })).toBeTruthy();
  const below = screen.getByRole("heading", { name: "What they would object to in other records" }).nextElementSibling!;
  expect(below.textContent).toContain("Hosting Ejemplo");
  expect(container.querySelector(".margin-document")!.textContent).not.toContain("Hosting Ejemplo");
});

it("cuts the page after the piece objected to, and prints every piece once", async () => {
  const pieces = [piece({ title: "New", collected_at: "2025-02-01T09:00:00Z", scan_status: "threats_found" }), piece({ title: "Second" }), piece({ title: "Third", collected_at: "2024-03-01T09:00:00Z" })];
  stubApi({ ...paper(page({ controls: [control({ evidence: pieces, evidence_total: 5 })] })), [`GET ${base}/r1`]: [200, detail({ questions: [question({ kind: "old_evidence", detail: { ...nothing, on: "2025-03-01" } })] })] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  await screen.findByText("Second");
  const rows = [...container.querySelectorAll(".margin-row")].slice(1);
  expect(rows.map((r) => [...r.querySelectorAll("strong")].map((s) => s.textContent))).toEqual([["Governance", "New", "Second"], ["Third"]]);
  expect(rows.map((r) => r.querySelectorAll(".margin-notes > li").length)).toEqual([1, 0]);
  expect(rows.map((r) => /3 .*5|5 .*3/.test(r.textContent!))).toEqual([false, true]); // what is cut is said once, at the end
});

it("keeps the numbers when a filter hides an objection", async () => {
  const first = question({ id: "q0", kind: "gap_without_plan", answer: "shown" });
  stubApi({ ...paper(page()), [`GET ${base}/r1`]: [200, detail({ questions: [first, question()] })] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "1 unanswered" }));
  expect([...container.querySelectorAll(".margin-notes .margin-number")].map((n) => n.textContent)).toEqual(["Objection 2"]);
  expect(container.querySelectorAll("mark")).toHaveLength(1);
});

it("still asks when the document cannot be read", async () => {
  stubApi({ [`GET ${base}/r1/document`]: [500, {}], [`GET ${base}/r1`]: [200, detail()] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findAllByRole("heading", { name: "What they would object to in your records" })).toHaveLength(2);
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(container.querySelector(".margin-document")).toBeNull();
  expect(screen.getAllByRole("button", { name: "I can show it" }).length).toBeGreaterThan(0);
});
