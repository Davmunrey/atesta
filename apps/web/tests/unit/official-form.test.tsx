// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FormView } from "@/components/form-view";
import type { FormRecord } from "@/lib/api/forms";
import { blocked, form, row } from "../fixtures/official-form";
import { renderWithProviders, stubApi } from "./render";

// Official forms (official-forms spec), on a small invented form.
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/frameworks/synthetic/form";
const routes = (record: FormRecord) => ({ [`GET ${base}`]: [200, form] as [number, unknown], [`GET ${base}/rows`]: [200, record] as [number, unknown] });
const view = (role: "owner" | "member" | "auditor", table: string | null = null, locale: "es" | "en" = "es") =>
  renderWithProviders(<FormView org={org(role)} frameworkKey="synthetic" tableCode={table} />, locale);

it("lists the templates with their state and refuses the file while something blocks it", async () => {
  stubApi(routes(blocked));
  view("member");
  expect((await screen.findByText(/impide generar el archivo/)).closest(".record-summary")!.textContent)
    .toBe("Requiere acción 1 dato impide generar el archivo y 1 dato que la autoridad señalaría.");
  const table = screen.getByRole("region", { name: "Estado de cada plantilla" });
  expect(within(table).getByRole("link", { name: "Proveedores" }).getAttribute("href")).toBe("/app/form?org=primary&framework=synthetic&table=T.01");
  expect(within(table).getByText("1 impide el archivo").closest(".badge")?.getAttribute("data-severity")).toBe("overdue");
  expect((screen.getByRole("button", { name: "Descargar el archivo" }) as HTMLButtonElement).disabled).toBe(true);
});

it("downloads the file under the name the API gives it, for the last 31 December", async () => {
  const requests = stubApi(routes({ rows: [row], findings: [] }));
  const stubbed = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    if (!request.url.endsWith("/package")) return stubbed(request);
    requests.push(request);
    return new Response("zip", { headers: { "content-type": "application/zip", "content-disposition": 'attachment; filename="CODE.IND.zip"' } });
  }));
  const saved: string[] = [];
  Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
  view("owner");
  expect(await screen.findByText(/^No falta ningún dato obligatorio/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Descargar el archivo" }));
  expect(await screen.findByText(/^Archivo descargado\./)).toBeTruthy();
  expect(saved).toEqual(["CODE.IND.zip"]);
  expect(await requests.at(-1)!.json()).toEqual({ reference_date: "2025-12-31", level: "individual" });
});

it("brings in suppliers and says when there is nothing new", async () => {
  stubApi({ ...routes({ rows: [], findings: [] }), [`POST ${base}/bring-in`]: [[200, { ...blocked, suppliers: 1, contracts: 2 }], [200, { ...blocked, suppliers: 0, contracts: 0 }]] });
  view("member");
  fireEvent.click(await screen.findByRole("button", { name: "Traer del registro de proveedores" }));
  expect(await screen.findByText("Se han traído 1 proveedor y 2 contratos.")).toBeTruthy();
  expect(screen.getByText("1 impide el archivo")).toBeTruthy(); // the record it answered with
  fireEvent.click(screen.getByRole("button", { name: "Traer del registro de proveedores" }));
  expect(await screen.findByText("No hay proveedores ni contratos nuevos.")).toBeTruthy();
});

it("edits a row where it is, with its problem beside the field", async () => {
  const requests = stubApi({ ...routes(blocked), [`PUT ${base}/rows/r1`]: [200, { rows: [{ ...row, values: { ...row.values, c1: "ES1" }, shown: { ...row.shown, c1: "ES1" } }], findings: [] }] });
  view("member", "T.01");
  fireEvent.click(await screen.findByRole("button", { name: "Editar «Nube Ejemplo»" }));
  const edit = document.querySelector<HTMLElement>(".official-form-edit")!;
  const code = within(edit).getByLabelText("Código");
  expect(code.getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById(code.getAttribute("aria-describedby")!)!.textContent).toBe("Falta este dato.");
  expect(within(edit).getByRole("option", { name: "España (ES)" })).toBeTruthy();
  expect(within(edit).getByRole("option", { name: "clearing" }).getAttribute("lang")).toBe("en");
  fireEvent.change(code, { target: { value: "ES1" } });
  fireEvent.change(within(edit).getByLabelText("Matriz"), { target: { value: "self" } });
  fireEvent.click(within(edit).getByRole("button", { name: "Guardar" }));
  expect(await screen.findByText("ES1 · Nube Ejemplo", { selector: ".policy-row span" })).toBeTruthy();
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ version: 3, values: { c1: "ES1", c2: "Nube Ejemplo", c4: "self", c5: "x:1" } });
});

it("does not ask for what it copies, and asks before removing", async () => {
  const requests = stubApi({ ...routes(blocked), [`DELETE ${base}/rows/r1`]: [409, { detail: { code: "compliance.form_row_in_use" } }] });
  view("member", "T.02");
  const provider = await screen.findByLabelText("Proveedor");
  expect(within(provider).getByRole("option", { name: "Nube Ejemplo" })).toBeTruthy();
  expect(screen.queryByLabelText("País del proveedor")).toBeNull();
  expect(screen.getByText("Obligatorio según lo que indiques en otros campos")).toBeTruthy();
  cleanup();
  view("member", "T.01");
  fireEvent.click(await screen.findByRole("button", { name: "Quitar «Nube Ejemplo»" }));
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Quitar" })).getByRole("button", { name: "Quitar" }));
  expect(await screen.findByText("Otras filas apuntan a esta. Cámbialas o quítalas antes.")).toBeTruthy();
});

it("lets an auditor read the rows and nothing else, in English too", async () => {
  stubApi(routes(blocked));
  view("auditor", "T.01", "en");
  expect(await screen.findByRole("heading", { level: 1, name: "Providers" })).toBeTruthy();
  expect(screen.getByText("Brought in from a supplier")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  cleanup();
  view("auditor");
  await waitFor(() => expect(screen.getByRole("region", { name: "Estado de cada plantilla" })).toBeTruthy());
  expect(screen.queryByRole("button")).toBeNull();
});
