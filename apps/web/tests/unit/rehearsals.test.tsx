// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { RehearsalView } from "@/components/rehearsal-view";
import { RehearsalsView } from "@/components/rehearsals-view";
import type { Rehearsal, RehearsalQuestion, RehearsalSummary } from "@/lib/api/rehearsals";
import en from "../../messages/en.json";
import es from "../../messages/es.json";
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
const item = { es: "Acta de aprobación.", en: "Approval minutes", ref: { guide: "Guía sintética", edition: "2026-04", section: "6.2", page: 32 } };
const question = (over: Partial<RehearsalQuestion> = {}): RehearsalQuestion => ({ id: "q1", requirement_code: "a.1", kind: "no_evidence", detail: nothing, answer: null, answered_at: null, action: null, ...over });
const guide = question({ id: "q2", kind: "expected", detail: { ...nothing, item } });
const supplier = question({ id: "q3", requirement_code: "a.2", kind: "supplier_no_contract", detail: { ...nothing, title: "Hosting Ejemplo", record_kind: "supplier", record_id: "s1" } });
const detail = (over: Partial<Rehearsal> = {}): Rehearsal => ({
  ...summary(), questions: [question(), guide, supplier], no_longer_raised: [], not_checked_again: 0,
  sample: [{ code: "a.1", title_es: "Política", title_en: null, reason: "group", implementation: "implemented" }, { code: "a.2", title_es: "Proveedores", title_en: "Suppliers", reason: "random", implementation: null }], ...over,
});
const members = { "GET /api/v1/orgs/primary/members": [200, [{ user_id: "u1", email: "ana@example.test", display_name: "Ana", role: "member", joined_at: "2026-01-01T00:00:00Z" }]] as [number, unknown] };
const sent = async (requests: Request[]) => requests.find((r) => r.method === "POST")!.json();

it("lists the rehearsals in counts and says how much of the framework has come up", async () => {
  stubApi({ [`GET ${base}`]: [200, { frameworks: [{ key: "alpha", name: "Marco Alfa", measures: 73, rehearsed: 10 }, { key: "beta", name: "Marco Beta", measures: 5, rehearsed: 0 }],
    rehearsals: [summary({ repeats_id: "r0", missing: 2, actions_open: 1, actions_closed: 3 })] }] });
  const { container } = renderWithProviders(<RehearsalsView org={org("member")} />);
  const table = await screen.findByRole("region", { name: "Simulacros" });
  expect(within(table).getByRole("link").getAttribute("href")).toBe("/app/rehearsal?org=primary&id=r1");
  expect(within(table).getByText("Marco Alfa · repetición")).toBeTruthy();
  expect(within(table).getByText("1 abierta y 3 cerradas")).toBeTruthy();
  expect(screen.getByText("Marco Alfa: han salido 10 medidas de 73.")).toBeTruthy();
  expect(screen.queryByText(/Marco Beta:/)).toBeNull();
  expect(screen.getByText("Sirve para prepararte. No predice el resultado de la auditoría.")).toBeTruthy();
  expect(container.textContent).not.toContain("%");
});

it("starts one by saying how many measures, never which", async () => {
  const requests = stubApi({ [`GET ${base}`]: [200, { frameworks: [{ key: "alpha", name: "Marco Alfa", measures: 73, rehearsed: 0 }, { key: "small", name: "Marco Corto", measures: 3, rehearsed: 0 }], rehearsals: [] }], [`POST ${base}`]: [409, { detail: { code: "compliance.rehearsal_nothing_to_ask" } }] });
  renderWithProviders(<RehearsalsView org={org("member")} />);
  expect(await screen.findByText("Todavía no hay simulacros.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Empezar un simulacro" }));
  const panel = screen.getByRole("dialog");
  expect(within(panel).getAllByRole<HTMLInputElement>("radio").map((r) => [r.value, r.checked])).toEqual([["10", true], ["25", false], ["all", false]]);
  fireEvent.click(within(panel).getByLabelText("Las 73 que hay"));
  fireEvent.click(within(panel).getByRole("button", { name: "Elegir la muestra" }));
  expect(await within(panel).findByText(/No hay medidas que puedan salir/)).toBeTruthy();
  expect(await sent(requests)).toEqual({ framework_key: "alpha", size: 73 });
  fireEvent.change(within(panel).getByLabelText("Marco"), { target: { value: "small" } });
  expect(within(panel).getAllByRole("radio")).toHaveLength(1); // three measures: all of them
});

it("sends whoever follows no framework to choose one", async () => {
  stubApi({ [`GET ${base}`]: [200, { frameworks: [], rehearsals: [] }] });
  renderWithProviders(<RehearsalsView org={org("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Empezar un simulacro" }));
  expect(screen.getByRole("link", { name: "Elegir marco" }).getAttribute("href")).toBe("/app/frameworks?org=primary");
});

it("asks measure by measure: what the records do not stand up to, then what the guide lists", async () => {
  stubApi({ [`GET ${base}/r1`]: [200, detail()] });
  const { container } = renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  expect(await screen.findByText("Está declarada como implantada y no tiene ninguna evidencia.")).toBeTruthy();
  expect(screen.getByText(/2 medidas, 2 objeciones a tus registros y 1 petición de la guía/)).toBeTruthy();
  expect(screen.getByText("Acta de aprobación.").parentElement!.textContent).toContain("Guía sintética");
  const rows = [...container.querySelectorAll("details")];
  expect(rows.map((d) => d.open)).toEqual([true, false]);
  expect(rows[1]!.textContent).toContain("El proveedor «Hosting Ejemplo» no tiene un contrato vigente registrado.");
  expect(within(rows[1]!).getByRole("link", { name: "Abrir la ficha", hidden: true }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  fireEvent.click(screen.getByRole("button", { name: "3 sin responder" }));
  expect([...container.querySelectorAll("details")].map((d) => d.open)).toEqual([true, true]);
});

it("keeps a question in the filter that found it once it is answered", async () => {
  const after = detail({ questions: [question({ answer: "missing" }), guide, supplier], unanswered: 2, missing: 1 });
  stubApi({ [`GET ${base}/r1`]: [[200, detail()], [200, after]], [`POST ${base}/r1/questions/q1/answer`]: [200, after] });
  renderWithProviders(<RehearsalView org={org("owner")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "3 sin responder" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Me falta" })[0]!);
  expect(await screen.findByRole("button", { name: "Crear tarea" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "2 sin responder" }).getAttribute("aria-pressed")).toBe("true");
});

it("records what the person says, and only an admin turns what is missing into a task", async () => {
  const missing = detail({ questions: [question({ answer: "missing" }), guide, supplier], unanswered: 2, missing: 1 });
  const requests = stubApi({ [`GET ${base}/r1`]: [[200, detail()], [200, missing]], [`POST ${base}/r1/questions/q1/answer`]: [200, missing] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  const about = await screen.findByRole("group", { name: "Está declarada como implantada y no tiene ninguna evidencia." });
  fireEvent.click(within(about).getByRole("button", { name: "Me falta" }));
  await waitFor(() => expect(within(about).getByRole("button", { name: "Me falta" }).getAttribute("aria-pressed")).toBe("true"));
  expect(await sent(requests)).toEqual({ answer: "missing" });
  expect(screen.getByRole("button", { name: "1 que te falta" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Crear tarea" })).toBeNull();
});

it("creates the task with its words written and says who will read it", async () => {
  const action = { id: "x1", status: "open" as const, owner_user_id: "u1", due_on: "2026-12-01" };
  const asked = { ...guide, answer: "missing" as const };
  const done = detail({ questions: [{ ...asked, action }], actions_open: 1 });
  const requests = stubApi({ ...members, [`GET ${base}/r1`]: [[200, detail({ questions: [asked] })], [200, done]], [`POST ${base}/r1/questions/q2/action`]: [201, done] });
  renderWithProviders(<RehearsalView org={org("owner")} rehearsalId="r1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Crear tarea" }));
  const panel = screen.getByRole("dialog");
  expect(within(panel).getByText(/También la verá quien audite el dossier/)).toBeTruthy();
  expect(within(panel).getByLabelText<HTMLInputElement>("Qué hay que corregir").value).toBe("Acta de aprobación (a.1)");
  await within(panel).findByRole("option", { name: "Ana" });
  fireEvent.change(within(panel).getByLabelText("Responsable"), { target: { value: "u1" } });
  fireEvent.change(within(panel).getByLabelText("Fecha límite"), { target: { value: "2027-01-10" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Crear tarea" }));
  expect((await screen.findByRole("link", { name: "Tarea" })).getAttribute("href")).toBe("/app/plan?org=primary&task=x1");
  expect(screen.getByText("Vencida")).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: "Me falta" })).toBeNull(); // the answer is fixed
  expect(await sent(requests)).toMatchObject({ title: "Acta de aprobación (a.1)", requirement_code: "a.1", owner_user_id: "u1", starts_on: null, due_on: "2027-01-10" });
});

it("says what the same sample no longer raises", async () => {
  const requests = stubApi({ [`GET ${base}/r1`]: [200, detail({ repeats_id: "r0", not_checked_again: 2, no_longer_raised: [{ requirement_code: "a.1", kind: "unanswered", detail: nothing }] })], [`POST ${base}`]: [409, { detail: { code: "compliance.rehearsal_nothing_to_ask" } }] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />);
  const gone = (await screen.findByRole("heading", { name: "Ya no se objeta" })).closest("section")!;
  expect(within(gone).getByText("Nadie ha evaluado todavía esta medida.").tagName).toBe("S");
  expect(within(gone).getByText(/^2 objeciones de la vez anterior no se han comprobado/)).toBeTruthy();
  expect(within(gone).getByRole("link", { name: "Ver el anterior" }).getAttribute("href")).toBe("/app/rehearsal?org=primary&id=r0");
  fireEvent.click(screen.getByRole("button", { name: "Repetir esta muestra" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await sent(requests)).toMatchObject({ repeats_id: "r1" });
});

it("has words, in both languages, for every kind of question the API can ask", () => {
  const kinds = openapi.components.schemas.RehearsalQuestionKind.enum.filter((k) => k !== "expected").sort();
  for (const messages of [es, en]) {
    expect(Object.keys(messages.rehearsals.raised).sort()).toEqual(kinds);
    expect(Object.keys(messages.rehearsals.task).sort()).toEqual(kinds);
  }
});

it("speaks English, with the untranslated title marked as Spanish", async () => {
  stubApi({ [`GET ${base}/r1`]: [200, detail()] });
  renderWithProviders(<RehearsalView org={org("member")} rehearsalId="r1" />, "en");
  expect(await screen.findByText("Approval minutes")).toBeTruthy();
  expect(screen.getByText("Política").getAttribute("lang")).toBe("es");
  expect(screen.getByText("Suppliers").getAttribute("lang")).toBeNull();
});
