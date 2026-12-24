// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ImportView } from "@/components/import-view";
import type { ImportPreview, ImportRow } from "@/lib/api/imports";
import { renderWithProviders, stubApi } from "./render";

// Spreadsheet import (spreadsheet-import spec): nothing is sent to apply without a confirmation.
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = (role: "admin" | "auditor" = "admin") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/suppliers/import";
const row = (over: Partial<ImportRow>): ImportRow => ({ row: 2, title: "Nube Ejemplo", state: "new", changes: [], problems: [], ...over });
const choice = (key: string, label: string, required = true) => ({ key, label, kind: "choice" as const, required, choices: [{ key: "low", label: "Baja" }, { key: "critical", label: "Crítica" }] });
const seen = (over: Partial<ImportPreview> = {}): ImportPreview => ({
  sheets: ["Hoja1", "Otra"], sheet: "Hoja1", header_row: 3, key_field: "name", fingerprint: "f1",
  file_columns: [{ index: 0, letter: "A", title: "Proveedor", sample: "Nube" }, { index: 1, letter: "B", title: "Riesgo", sample: "Alto" }, { index: 2, letter: "C", title: "", sample: "x" }],
  fields: [{ key: "name", label: "Nombre del proveedor", kind: "text", required: true, choices: [] }, choice("criticality", "Criticidad"), { key: "review_months", label: "Meses entre revisiones", kind: "number", required: true, choices: [] }],
  columns: { name: 0, criticality: 1 }, unknown_values: [], missing_values: {},
  rows: [
    row({ changes: [{ field: "criticality", before: "", after: "Crítica" }] }),
    row({ row: 4, title: "Gestoría", state: "change", changes: [{ field: "criticality", before: "Baja", after: "Crítica" }] }),
    row({ row: 5, title: "Copias", state: "error", problems: [{ field: "review_months", code: "missing", message: "Falta «Meses entre revisiones»." }] }),
  ],
  counts: { new: 1, change: 1, same: 2, skipped: 1, error: 1 }, ...over,
});
const sheet = (name = "proveedores.xlsx") => new File(["x"], name);
const choose = (file = sheet()) => fireEvent.change(screen.getByLabelText("Fichero de Excel o CSV"), { target: { files: [file] } });
/** The options sent with the nth request. */
async function sent(requests: Request[], index: number): Promise<Record<string, unknown>> {
  return JSON.parse(String((await requests[index]!.clone().formData()).get("options"))) as Record<string, unknown>;
}

it("ticks new rows, leaves changes to the person, and imports only what is ticked", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [200, { added: 1, changed: 1 }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  expect(await screen.findByText("Hoja «Hoja1», con los títulos en la fila 3. Reconocemos 2 de 3 columnas.")).toBeTruthy();
  expect((screen.getByLabelText("Importar la fila 2: Nube Ejemplo") as HTMLInputElement).checked).toBe(true);
  const change = screen.getByLabelText("Importar la fila 4: Gestoría") as HTMLInputElement;
  expect(change.checked).toBe(false);
  expect(screen.getByText("Criticidad: Baja → Crítica")).toBeTruthy();
  expect(screen.getByText("Falta «Meses entre revisiones».")).toBeTruthy();
  expect(screen.queryByLabelText(/Importar la fila 5/)).toBeNull();
  expect(screen.getByText("1 nueva y ningún cambio.")).toBeTruthy();
  fireEvent.click(change);
  fireEvent.click(screen.getByRole("button", { name: "Importar 2 filas" }));
  expect(await screen.findByText("Se ha añadido 1 fila y ha cambiado 1.")).toBeTruthy();
  expect(screen.getByText("Queda 1 fila con errores sin importar.")).toBeTruthy();
  expect(await sent(requests, 1)).toMatchObject({ fingerprint: "f1", rows: [2, 4], sheet: "Hoja1", header_row: 3, columns: { name: 0, criticality: 1 }, lang: "es" });
});

it("asks what an unknown value means and what the file lacks, and holds the import until it is checked", async () => {
  const first = seen({ unknown_values: [{ field: "criticality", value: "Tier 1", count: 3, meaning: null }], missing_values: { review_months: 2 } });
  const requests = stubApi({ [`POST ${base}/preview`]: [[200, first], [200, seen({ fingerprint: "f2" })]] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.change(await screen.findByLabelText("«Tier 1» en Criticidad (3 filas)"), { target: { value: "critical" } });
  fireEvent.change(screen.getByLabelText("Meses entre revisiones (falta en 2 filas)"), { target: { value: "12" } });
  expect((screen.getByRole("button", { name: "Importar 1 fila" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("Has cambiado algo. Actualiza la vista previa antes de importar.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Actualizar la vista previa" }));
  await waitFor(() => expect(requests.length).toBe(2));
  expect(await sent(requests, 1)).toMatchObject({ values: { criticality: { "Tier 1": "critical" } }, defaults: { review_months: "12" }, columns: { name: 0, criticality: 1 } });
  expect(((await screen.findByLabelText("Meses entre revisiones", { selector: "input" })) as HTMLInputElement).value).toBe("12");
});

it("recognises the columns again when the sheet changes", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.change(await screen.findByLabelText("Hoja"), { target: { value: "Otra" } });
  fireEvent.click(screen.getByRole("button", { name: "Actualizar la vista previa" }));
  await waitFor(() => expect(requests.length).toBe(2));
  expect(await sent(requests, 1)).toEqual({ sheet: "Otra", defaults: {}, lang: "es" });
});

it("asks for the key column when no heading is known", async () => {
  stubApi({ [`POST ${base}/preview`]: [200, seen({ columns: {}, rows: [], counts: { new: 0, change: 0, same: 0, skipped: 0, error: 0 } })] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  expect(await screen.findByText(/No sabemos en qué columna está «Nombre del proveedor»/)).toBeTruthy();
  const column = screen.getByLabelText("Nombre del proveedor");
  expect(column.closest("details")!.open).toBe(true);
  expect(within(column).getByRole("option", { name: "C: sin título, por ejemplo «x»" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Importar/ })).toBeNull();
});

it("offers to check the file again when the data changed in between", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [409, { detail: { code: "import.changed" } }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Importar 1 fila" }));
  expect((await screen.findByRole("alert")).textContent).toContain("No se ha importado nada");
  fireEvent.click(screen.getByRole("button", { name: "Volver a comprobar el fichero" }));
  await waitFor(() => expect(requests.map((r) => new URL(r.url).pathname.split("/").at(-1))).toEqual(["preview", "apply", "preview"]));
});

it("refuses other files before sending them, in the reader's language", async () => {
  const requests = stubApi({});
  renderWithProviders(<ImportView org={org()} target={{ kind: "register", framework: "synthetic" }} />, "en");
  fireEvent.change(screen.getByLabelText("Excel or CSV file"), { target: { files: [sheet("old.xls")] } });
  expect((await screen.findByRole("alert")).textContent).toContain("Only .xlsx and .csv files can be imported.");
  expect(requests).toEqual([]);
  expect(screen.getByRole("link", { name: /Download the template/ }).getAttribute("href")).toBe("/api/v1/orgs/primary/frameworks/synthetic/import/template.xlsx?lang=en");
});

it("gives an auditor no way to import", () => {
  renderWithProviders(<ImportView org={org("auditor")} target={{ kind: "suppliers" }} />);
  expect(screen.queryByLabelText("Fichero de Excel o CSV")).toBeNull();
});

it("brings assets into one analysis and says which row is still needed", async () => {
  const assets = "/api/v1/orgs/primary/risk-analyses/a1/assets/import";
  stubApi({ [`POST ${assets}/preview`]: [200, seen()], [`POST ${assets}/apply`]: [422, { detail: { code: "import.rows_needed" } }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "assets", analysis: "a1" }} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Importar activos");
  expect(screen.getByRole("link", { name: "Ver el análisis de riesgos" }).getAttribute("href")).toBe("/app/risk-analysis?org=primary&id=a1");
  expect(screen.getByRole("link", { name: /plantilla/ }).getAttribute("href")).toBe(`${assets}/template.xlsx?lang=es`);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Importar 1 fila" }));
  expect(await screen.findByText(/Alguna fila marcada depende de otra/)).toBeTruthy();
});

it("sends one import on a double click", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [200, { added: 1, changed: 0 }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  const submit = await screen.findByRole("button", { name: "Importar 1 fila" });
  act(() => { submit.click(); submit.click(); });
  expect(await screen.findByText(/^Se ha añadido 1 fila/)).toBeTruthy();
  expect(requests.filter((r) => r.url.endsWith("/apply")).length).toBe(1);
});
