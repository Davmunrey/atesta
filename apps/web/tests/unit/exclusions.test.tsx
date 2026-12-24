// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import { nextStep } from "@/components/readiness";
import { isOverdue, type Readiness, type Register, type RegisterItem, registerProgress, workload } from "@/lib/api/register-hooks";
import { framework } from "../fixtures/framework";
import { renderWithProviders, stubApi } from "./render";

const base = "/api/v1/orgs/primary/frameworks/synthetic_alpha";
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const decided: RegisterItem["assessment"] = { applicability: "not_applicable", implementation: "not_implemented", regularly_reviewed: false, justification: "x", performed_by: "", performed_on: null,
  evidence_statement_ids: [], notes: "", recorded_by: "u", recorded_at: "2026-12-24T10:00:00Z" };
const item = (code: string, decision: "applies" | "not_applicable", assessment: RegisterItem["assessment"] = null): RegisterItem => ({ code, title_es: `Medida sintética ${code}`, title_en: null,
  selection_basis: "tier · Todas", proposal: { decision, rule: decision === "applies" ? "aplica" : "n.a.", level: "LOW" }, assessment, assignment: null, has_evidence: false });
const register = (items: RegisterItem[]): Register => ({ framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2", axes: {}, review: null,
  scope: { axis_values: { tier: "LOW" }, decided_by: "u", decided_at: "2026-12-24T09:00:00Z" }, groups_es: [{ prefix: "R", title: "Requisitos sintéticos" }], term_labels: [], profiles: [], scope_guide: null, items });
const before = register([item("R1", "applies"), item("R2", "not_applicable"), item("R3", "not_applicable")]);
const after = register([item("R1", "applies"), item("R2", "not_applicable", decided), item("R3", "not_applicable", decided)]);
const render = (role: "admin" | "member" = "admin") => renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role={role} />);

it("counts only what applies, and an admin confirms the rest in one step (#621)", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [[200, before], [200, after]], [`POST ${base}/exclusions`]: [201, { confirmed: 2 }] });
  render();
  expect(await screen.findByText("0 de 1 medida")).toBeTruthy();
  expect(screen.getByRole("button", { name: /^Pendientes/ }).textContent).toContain("1");
  const form = screen.getByRole("form", { name: "2 medidas no te aplican según tu alcance" });
  expect(within(form).getAllByText(/LOW: n\.a\./)).toHaveLength(2);
  const reason = within(form).getByLabelText("Justificación, igual para todas") as HTMLTextAreaElement;
  expect(reason.value).toMatch(/alcance registrado/);
  fireEvent.change(reason, { target: { value: "Sistema de categoría baja." } });
  fireEvent.click(within(form).getByRole("button", { name: "Confirmar que las 2 no aplican" }));
  await waitFor(() => expect(screen.getByText("2 medidas confirmadas como no aplicables.")).toBeTruthy());
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.json()).toMatchObject({ requirement_codes: ["R2", "R3"], justification: "Sistema de categoría baja." });
  expect(await screen.findByText("2 de 3 medidas")).toBeTruthy();
});

it("scrolls to the form once it exists when the home links to it (#621)", async () => {
  stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [200, before] });
  window.location.hash = "#exclusions";
  render();
  const form = await screen.findByRole("form", { name: "2 medidas no te aplican según tu alcance" });
  expect(vi.mocked(Element.prototype.scrollIntoView).mock.instances).toContain(form);
  window.location.hash = "";
});

it("shows them to a contributor without the button (#621)", async () => {
  stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [200, before] });
  render("member");
  const form = await screen.findByRole("form", { name: /no te aplican/ });
  expect(within(form).queryByRole("button")).toBeNull();
  expect(within(form).getByText("Las confirma una persona administradora.")).toBeTruthy();
});

it("after the last assessment, the next step is confirming what does not apply (#621)", () => {
  const r: Readiness = { key: "k", name: "K", total: 73, assessed: 0, implemented: 0, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 21, has_axes: true, scope_defined: true,
    review_on: null, overdue: 0, unowned_open: 52, open_by_owner: {}, last_assessed_at: null };
  expect(nextStep(r)).toEqual({ kind: "assess", count: 52 });
  expect(nextStep({ ...r, assessed: 52 })).toEqual({ kind: "confirm", count: 21 });
  expect(nextStep({ ...r, assessed: 73, to_confirm: 0 })).toEqual({ kind: "review", count: 0 });
});

it("leaves out of every open count what the scope excludes, except a measure with its own criteria (#621)", () => {
  const assignment = { owner_user_id: "u", due_on: "2026-12-01", assigned_at: "2026-11-01T00:00:00Z" };
  const excluded = { ...item("R2", "not_applicable"), assignment };
  const judged = { ...excluded, code: "R3", proposal: { ...excluded.proposal, criterion: { guide: "G", edition: "2026-11", section: "5.8", page: 13 } } };
  expect([excluded, judged].map((i) => isOverdue(i, "2026-12-24"))).toEqual([false, true]);
  expect([...workload([excluded, judged])]).toEqual([["u", 1]]);
  expect(registerProgress([excluded, judged])).toMatchObject({ total: 1, toConfirm: 1 });
});

it("names the adopted profile's guide once instead of its key (#621)", async () => {
  const source = { guide: "Guía sintética", edition: "2026-11", section: "4", page: 8 };
  const profiled = register([{ ...item("R2", "not_applicable"), proposal: { decision: "not_applicable", rule: "n.a.", level: "small_it", source } }]);
  stubApi({ [`GET ${base}`]: [200, { ...framework, snapshot: null }], [`GET ${base}/register`]: [200, profiled] });
  render();
  const form = await screen.findByRole("form", { name: "1 medida no te aplica según tu alcance" });
  expect(form.textContent).toContain("Guía sintética");
  expect(form.textContent).not.toContain("small_it");
});
