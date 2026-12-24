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
const item = (code: string, more: Partial<RegisterItem> = {}): RegisterItem => ({ code, title_es: `Medida sintética ${code}`, title_en: null, selection_basis: null,
  proposal: { decision: "applies", rule: "aplica", level: "MID" }, assessment: null, assignment: null, ...more });
const register = (items: RegisterItem[]): Register => ({ framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2", axes: {}, scope: null, review: null,
  groups_es: [{ prefix: "R", title: "Requisitos sintéticos" }], term_labels: [], profiles: [], scope_guide: null, items });
const detail = { ...framework, snapshot: null };
const open = register([item("R1"), item("R2"), item("R3"), item("R4", { assessment: done })]);
const saved = register([item("R1", { assessment: done }), item("R2"), item("R3"), item("R4", { assessment: done })]);
const NEXT = "Guardar y seguir con la siguiente";

const row = (code: string) => document.getElementById(`req-${code}`) as HTMLDetailsElement;
const render = (props: Partial<Parameters<typeof FrameworkDetailView>[0]> = {}) =>
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" {...props} />);
async function start(code: string) {
  await waitFor(() => expect(row(code)).toBeTruthy());
  row(code).open = true;
  fireEvent.click(within(row(code)).getByRole("button", { name: "Evaluar esta medida" }));
  const level = within(row(code)).getByLabelText("Implantación") as HTMLSelectElement;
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
  fireEvent.click(await screen.findByRole("button", { name: /^Pendientes/ }));
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await waitFor(() => expect(row("R2").open).toBe(true));
  expect(row("R1")).toBeNull();
});

it("saves and stays with Guardar, and offers no next when nothing else is pending (#573)", async () => {
  const last = register([item("R1"), item("R4", { assessment: done })]);
  stubApi({ [`GET ${base}`]: [200, detail], [`GET ${base}/register`]: [[200, open], [200, saved]], [`POST ${base}/register/R1`]: [201, done] }); render();
  await start("R1");
  fireEvent.click(within(row("R1")).getByRole("button", { name: "Guardar" }));
  await within(row("R1")).findByRole("button", { name: "Actualizar" });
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
  fireEvent.change(within(row("R1")).getByLabelText("Notas"), { target: { value: "Nota de prueba" } });
  fireEvent.click(within(row("R1")).getByRole("button", { name: NEXT }));
  await within(row("R1")).findByRole("alert");
  expect((within(row("R1")).getByLabelText("Notas") as HTMLTextAreaElement).value).toBe("Nota de prueba");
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
