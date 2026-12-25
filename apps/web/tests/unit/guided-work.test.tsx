// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import type { Register, RegisterItem } from "@/lib/api/register-hooks";
import { framework } from "../fixtures/framework";
import { renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/frameworks/synthetic_alpha";
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; });

const done: RegisterItem["assessment"] = { applicability: "applies", implementation: "implemented", regularly_reviewed: false, justification: "", performed_by: "", performed_on: null,
  evidence_statement_ids: [], notes: "", recorded_by: "u", recorded_at: "2026-11-21T10:00:00Z" };
const item = (code: string, more: Partial<RegisterItem> = {}): RegisterItem => ({ code, title_es: `Measure sintética ${code}`, title_en: null, has_evidence: false, selection_basis: null,
  proposal: { decision: "applies", rule: "aplica", level: "MID" }, assessment: null, assignment: null, ...more });
const register = (items: RegisterItem[]): Register => ({ framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2", axes: {}, scope: null, review: null,
  groups_es: [{ prefix: "R", title: "Requisitos sintéticos" }], term_labels: [], profiles: [], scope_guide: null, items });
const detail = { ...framework, snapshot: null };
const open = register([item("R1"), item("R2"), item("R3"), item("R4", { assessment: done })]);
const saved = register([item("R1", { assessment: done }), item("R2"), item("R3"), item("R4", { assessment: done })]);
const NEXT = "Save and go to the next";

const row = (code: string) => document.getElementById(`req-${code}`) as HTMLDetailsElement;
const render = (props: Partial<Parameters<typeof FrameworkDetailView>[0]> = {}) =>
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" {...props} />);
async function start(code: string) {
  await waitFor(() => expect(row(code)).toBeTruthy());
  fireEvent.click(row(code).querySelector("summary")!);
  fireEvent.click(within(row(code)).getByRole("button", { name: "Assess this measure" }));
  const level = within(row(code)).getByLabelText("Implementation") as HTMLSelectElement;
  expect(level.checkValidity()).toBe(false); // nobody has chosen a level yet
  fireEvent.change(level, { target: { value: "implemented" } });
}

it("saves and opens the next pending measure with its form ready and its title focused (#573)", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [[200, open], [200, saved]], [`POST ${base}/register/R1`]: [201, done] }); render();
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await waitFor(() => expect(row("R2").open).toBe(true));
  expect(requests.some((r) => r.method === "POST" && r.url.endsWith("/register/R1"))).toBe(true);
  expect(row("R1").open).toBe(false);
  expect(document.activeElement).toBe(row("R2").querySelector("summary"));
  expect(within(row("R2")).getByRole("button", { name: NEXT })).toBeTruthy();
});

it("moves on under the pending filter, where the saved row leaves the list (#573)", async () => {
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [[200, open], [200, saved]], [`POST ${base}/register/R1`]: [201, done] }); render();
  fireEvent.click(await screen.findByRole("button", { name: /^Pending/ }));
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await waitFor(() => expect(row("R2").open).toBe(true));
  expect(row("R1")).toBeNull();
});

it("saves and stays with Guardar, and offers no next when nothing else is pending (#573)", async () => {
  const last = register([item("R1"), item("R4", { assessment: done })]);
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [[200, open], [200, saved]], [`POST ${base}/register/R1`]: [201, done] }); render();
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: "Save" }));
  await within(row("R1")).findByRole("button", { name: "Update" });
  expect(row("R2").open).toBe(false);
  cleanup();
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, last] }); render();
  await start("R1");
  expect(within(row("R1")).queryByRole("button", { name: NEXT })).toBeNull();
});

it("goes back to the first still pending after the last one (#573)", async () => {
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, open], [`POST ${base}/register/R3`]: [201, done] }); render();
  await start("R3");
  fireEvent.click(within(row("R3")).getByRole("button", { name: NEXT }));
  await waitFor(() => expect(row("R1").open).toBe(true));
});

it("stays on the measure with what was typed when the save fails (#573)", async () => {
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, open], [`POST ${base}/register/R1`]: [500, {}] }); render();
  await start("R1");
  fireEvent.change(within(row("R1")).getByLabelText("Notes"), { target: { value: "Nota de prueba" } });
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await within(row("R1")).findByRole("alert");
  expect((within(row("R1")).getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("Nota de prueba");
  expect(row("R2").open).toBe(false);
});

it("skips the measures a member may not assess (#573)", async () => {
  const mine = { assignment: { owner_user_id: "me", due_on: null, assigned_at: "2026-11-21T10:00:00Z" } };
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, register([item("R1", mine), item("R2"), item("R3", mine)])], [`POST ${base}/register/R1`]: [201, done] });
  render({ role: "member", userId: "me" });
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await waitFor(() => expect(row("R3").open).toBe(true));
  expect(row("R2").open).toBe(false);
});

it("opens the first pending measure when the home sends the person to assess (#573)", async () => {
  window.location.hash = "#assess";
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, register([item("R1", { assessment: done }), item("R2"), item("R3")])] }); render();
  await waitFor(() => expect(row("R2")?.open).toBe(true));
  expect(within(row("R2")).getByRole("button", { name: NEXT })).toBeTruthy();
});

const members = [{ user_id: "ana", email: "ana@example.test", display_name: "Ana", role: "member" }, { user_id: "aud", email: "aud@example.test", display_name: "Auditora", role: "auditor" }];
const owned = { assignment: { owner_user_id: "luis", due_on: null, assigned_at: "2026-11-21T10:00:00Z" } };
const mixed = register([item("R1"), item("R2", owned), item("R3"), item("R4", { assessment: done })]);

it("assigns the open measures without an owner in one request, and says how many change (#574)", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, mixed], "GET /api/v1/orgs/primary/members": [200, members], [`POST ${base}/assignments`]: [201, { assigned: 2 }] }); render();
  fireEvent.click(await screen.findByRole("button", { name: "Assign several measures" }));
  const form = screen.getByRole("form", { name: "Assign several measures" });
  await within(form).findByRole("option", { name: "Ana" });
  expect(within(form).queryByRole("option", { name: "Auditora" })).toBeNull(); // auditors own nothing
  expect(within(form).getByText(/^2 measures change\./)).toBeTruthy();
  fireEvent.change(within(form).getByLabelText("Owner"), { target: { value: "ana" } });
  fireEvent.change(within(form).getByLabelText("Due date (optional)"), { target: { value: "2027-01-31" } });
  fireEvent.click(within(form).getByRole("button", { name: "Assign 2 measures" }));
  expect(await screen.findByText("2 measures assigned.")).toBeTruthy();
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.json()).toEqual({ requirement_codes: ["R1", "R3"], owner_user_id: "ana", due_on: "2027-01-31" });
});

it("changes measures that already have an owner only when asked, never the finished ones (#574)", async () => {
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, mixed], "GET /api/v1/orgs/primary/members": [200, members] }); render();
  fireEvent.click(await screen.findByRole("button", { name: "Assign several measures" }));
  fireEvent.click(screen.getByLabelText("Also change the one that already has an owner"));
  expect(screen.getByRole("button", { name: "Assign 3 measures" })).toBeTruthy();
});

it("opens the form from the home's task, and only for whoever can assign (#574)", async () => {
  window.location.hash = "#assign";
  const routes = { [`GET ${base}`]: [200, detail] as [number, unknown], [`GET ${base}/register`]: [200, mixed] as [number, unknown] };
  stubApi(routes); render();
  expect(await screen.findByRole("form", { name: "Assign several measures" })).toBeTruthy();
  cleanup();
  stubApi(routes); render({ role: "member" });
  await waitFor(() => expect(row("R1")).toBeTruthy());
  expect(screen.queryByText("Assign several measures")).toBeNull();
});

it("shows a measure's evidence and its actions once it is open, without the technical section (#575)", async () => {
  const url = "/api/v1/orgs/primary/controls/ctl.example/evidence";
  const requests = stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, open], [`GET ${url}`]: [200, { total: 0, items: [], file_uploads: { enabled: true, max_bytes: 1, extensions: [".pdf"] } }] }); render();
  await waitFor(() => expect(row("R1")).toBeTruthy());
  expect(requests.some((r) => new URL(r.url).pathname === url)).toBe(false); // nothing is asked for a closed measure
  row("R1").open = true;
  fireEvent(row("R1"), new Event("toggle"));
  const evidence = within(row("R1")).getByRole("region", { name: "Evidence for this measure" });
  expect(await within(evidence).findByText("0 evidence records")).toBeTruthy();
  expect(evidence.closest("details")).toBe(row("R1"));
  fireEvent.click(within(evidence).getByRole("button", { name: "Record evidence" }));
  expect(within(evidence).getByLabelText("Evidence name")).toBeTruthy();
});

it("draws a measure's body the first time it opens, and keeps it afterwards", async () => {
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, open] }); render();
  await waitFor(() => expect(row("R1")).toBeTruthy());
  const body = (code: string) => row(code).querySelector(".requirement-body")!.childElementCount;
  expect([body("R1"), body("R2")]).toEqual([0, 0]);
  await start("R1");
  expect(body("R2")).toBe(0);
  fireEvent.click(row("R1").querySelector("summary")!);
  expect(row("R1").open).toBe(false);
  expect((within(row("R1")).getByLabelText("Implementation") as HTMLSelectElement).value).toBe("implemented");
});

it("has a measure that a link names drawn before scrolling to it", async () => {
  window.location.hash = "#req-R3";
  const drawn: number[] = [];
  Element.prototype.scrollIntoView = vi.fn(function (this: Element) { drawn.push(this.querySelector(".requirement-body")!.childElementCount); });
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [200, open] }); render();
  await waitFor(() => expect(row("R3")?.open).toBe(true));
  expect(drawn[0]).toBeGreaterThan(0);
});
