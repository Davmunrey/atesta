// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LawChangesPanel, LawChangesView } from "@/components/law-changes-view";
import { AttentionList, useAttention } from "@/components/readiness";
import type { LawChange, LawChanges } from "@/lib/api/law-changes";
import { actions, renderWithProviders, stubApi } from "./render";

// Regulatory watch (law-watch spec).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/law-changes";
const change = (over: Partial<LawChange> = {}): LawChange => ({
  id: "c1", act_title: "Ley sintética", act_url: "https://www.boe.es/a", title: "Ley que modifica", url: "https://www.boe.es/b", published_on: "2026-02-10", in_force_on: "2026-03-01",
  provisions: [{ name: "Artículo 2", change: "amended", url: "https://www.boe.es/a#a2", in_force_on: null }, { name: "Artículo 3", change: "repealed", url: "https://www.boe.es/a#a3", in_force_on: "2027-01-01" }],
  frameworks: [{ framework_key: "fw", framework_name: "Framework", requirements: [{ code: "r.1", title_es: "Measure uno", title_en: null, state: "implemented" }, { code: "r.2", title_es: "Measure dos", title_en: null, state: null }] }],
  affected: "listed", pending: true, reviews: [], ...over,
});
const answer = (over: Partial<LawChanges> = {}): LawChanges => ({
  acts: [{ title: "Ley sintética", url: "https://www.boe.es/a", frameworks: ["Framework"], checked_through: "2026-02-15" }], unwatched: ["ISO", "SOC 2"], changes: [change()], ...over,
});

it("leads with what to review: the act, its provisions and the measures with their record", async () => {
  stubApi({ [`GET ${base}`]: [200, answer()] });
  renderWithProviders(<LawChangesView org={org("member")} />);
  expect((await screen.findByText("1 regulatory change to review.")).closest(".record-summary")).toBeTruthy();
  const item = screen.getByRole("article");
  expect(within(item).getByRole("link", { name: "Ley que modifica" }).getAttribute("lang")).toBe("es");
  expect(within(item).getByText("Published on 10 Feb 2026 · In force from 1 Mar 2026")).toBeTruthy();
  const provisions = within(within(item).getByRole("list", { name: "Provisions that change" })).getAllByRole("listitem").map((li) => li.textContent);
  expect(provisions).toEqual(["Artículo 2 amended", "Artículo 3 repealed, from 1 Jan 2027"]);
  expect(within(item).getByText("2 measures may be affected · Framework")).toBeTruthy();
  expect(within(item).getByText("Implemented")).toBeTruthy();
  expect(within(item).getByText("Not recorded")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record the decision" })).toBeNull(); // a member only reads
  expect(screen.getByText("Grulla does not report changes to: ISO and SOC 2.")).toBeTruthy();
  expect(screen.getByText("15 Feb 2026")).toBeTruthy();
});

it("asks for a note only when action is needed, and sends the decision", async () => {
  const calls = stubApi({ [`GET ${base}`]: [200, answer()], [`POST ${base}/c1/reviews`]: [201, answer()] });
  renderWithProviders(<LawChangesView org={org("owner")} />);
  const outcome = await screen.findByLabelText("Decision");
  expect((screen.getByLabelText("Note (optional)") as HTMLTextAreaElement).required).toBe(false);
  fireEvent.change(outcome, { target: { value: "action_needed" } });
  const note = screen.getByLabelText("What has to be done") as HTMLTextAreaElement;
  expect(note.required).toBe(true);
  expect(document.getElementById(note.getAttribute("aria-describedby")!)!.textContent).toContain("This opens a corrective action");
  fireEvent.change(note, { target: { value: "Revisar el procedimiento" } });
  fireEvent.click(screen.getByRole("button", { name: "Record the decision" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect(await calls.find((c) => c.method === "POST")!.json()).toEqual({ outcome: "action_needed", note: "Revisar el procedimiento", reviews_seen: 0 });
});

it("keeps reviewed and earlier changes with their decision, and says when none is pending", async () => {
  stubApi({ [`GET ${base}`]: [200, answer({ changes: [change({ pending: false, affected: "none", frameworks: [], reviews: [{ outcome: "action_needed", note: "Actualizar la política", recorded_at: "2026-02-20T10:00:00Z", action: { framework_key: "fw", framework_name: "Framework" } }] })] })] });
  renderWithProviders(<LawChangesView org={org("owner")} />);
  expect(await screen.findByText("There are no regulatory changes to review.")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Changes to review" })).toBeNull();
  const item = screen.getByRole("article");
  expect(within(item).getByText("Action needed")).toBeTruthy();
  expect(within(item).getByText("Actualizar la política")).toBeTruthy();
  expect(within(item).getByRole("link", { name: "Corrective action in Framework" }).getAttribute("href")).toBe("/app/framework?org=primary&framework=fw#corrective-actions");
  expect(within(item).getByText("It affects none of the measures in Grulla.")).toBeTruthy();
  expect(actions()).toEqual([]);
});

it("says so when no law behind the frameworks is watched", async () => {
  stubApi({ [`GET ${base}`]: [200, { acts: [], unwatched: ["SOC 2"], changes: [] }] });
  renderWithProviders(<LawChangesView org={org("auditor")} />);
  expect(await screen.findByText("None of your frameworks relies on a law that Grulla watches.")).toBeTruthy();
  expect(screen.getByText("Grulla does not report changes to: SOC 2.")).toBeTruthy();
  expect(screen.queryByText("There are no regulatory changes to review.")).toBeNull();
});

it("puts a pending change in the task list", async () => {
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ kind: "law_change", id: "c1", item_id: null, title: "Ley que modifica", due_on: null, overdue: false, due_at: null, clock: null }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  const link = await screen.findByRole("link", { name: /Review the regulatory change “Ley que modifica”/ });
  expect(link.getAttribute("href")).toBe("/app/law-changes?org=primary");
});

it("is reached from the frameworks page, and stays out of it when no law is watched", async () => {
  stubApi({ [`GET ${base}`]: [200, answer()] });
  renderWithProviders(<LawChangesPanel orgId="primary" />);
  expect((await screen.findByRole("link", { name: "See regulatory changes" })).getAttribute("href")).toBe("/app/law-changes?org=primary");
  expect(screen.getByText("1 regulatory change to review.")).toBeTruthy();
  cleanup();
  const calls = stubApi({ [`GET ${base}`]: [200, answer({ acts: [], changes: [] })] });
  const { container } = renderWithProviders(<LawChangesPanel orgId="primary" />);
  await waitFor(() => expect(calls.length).toBe(1));
  expect(container.textContent).toBe("");
});

it.each([["unknown", /Grulla cannot tell which measures it affects/], ["elsewhere", /It affects measures of a framework you do not follow or your plan does not include/]] as const)("does not say none is affected when that is %s", async (affected, words) => {
  stubApi({ [`GET ${base}`]: [200, answer({ changes: [change({ affected, frameworks: [] })] })] });
  renderWithProviders(<LawChangesView org={org("member")} />);
  expect(await screen.findByText(words)).toBeTruthy();
  expect(screen.queryByText(/No afecta a ninguna/)).toBeNull();
});
