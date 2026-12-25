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
const row = (over: Partial<ImportRow>): ImportRow => ({ row: 2, title: "Example Cloud", state: "new", changes: [], problems: [], ...over });
const choice = (key: string, label: string, required = true) => ({ key, label, kind: "choice" as const, required, choices: [{ key: "low", label: "Low" }, { key: "critical", label: "Critical" }] });
const seen = (over: Partial<ImportPreview> = {}): ImportPreview => ({
  sheets: ["Hoja1", "Otra"], sheet: "Hoja1", header_row: 3, key_field: "name", fingerprint: "f1",
  file_columns: [{ index: 0, letter: "A", title: "Supplier", sample: "Nube" }, { index: 1, letter: "B", title: "Risk", sample: "High" }, { index: 2, letter: "C", title: "", sample: "x" }],
  fields: [{ key: "name", label: "Supplier name", kind: "text", required: true, choices: [] }, choice("criticality", "Criticality"), { key: "review_months", label: "Months between reviews", kind: "number", required: true, choices: [] }],
  columns: { name: 0, criticality: 1 }, unknown_values: [], missing_values: {},
  rows: [
    row({ changes: [{ field: "criticality", before: "", after: "Critical" }] }),
    row({ row: 4, title: "Gestoría", state: "change", changes: [{ field: "criticality", before: "Low", after: "Critical" }] }),
    row({ row: 5, title: "Copias", state: "error", problems: [{ field: "review_months", code: "missing", message: "“Months between reviews” is missing." }] }),
  ],
  counts: { new: 1, change: 1, same: 2, skipped: 1, error: 1 }, ...over,
});
const sheet = (name = "proveedores.xlsx") => new File(["x"], name);
const choose = (file = sheet()) => fireEvent.change(screen.getByLabelText("Excel or CSV file"), { target: { files: [file] } });
/** The options sent with the nth request. */
async function sent(requests: Request[], index: number): Promise<Record<string, unknown>> {
  return JSON.parse(String((await requests[index]!.clone().formData()).get("options"))) as Record<string, unknown>;
}

it("ticks new rows, leaves changes to the person, and imports only what is ticked", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [200, { added: 1, changed: 1 }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  expect(await screen.findByText("Sheet “Hoja1”, with the headings in row 3. We recognise 2 of 3 columns.")).toBeTruthy();
  expect((screen.getByLabelText("Import row 2: Example Cloud") as HTMLInputElement).checked).toBe(true);
  const change = screen.getByLabelText("Import row 4: Gestoría") as HTMLInputElement;
  expect(change.checked).toBe(false);
  expect(screen.getByText("Criticality: Low → Critical")).toBeTruthy();
  expect(screen.getByText("“Months between reviews” is missing.")).toBeTruthy();
  expect(screen.queryByLabelText(/Import row 5/)).toBeNull();
  expect(screen.getByText("1 new and no changes.")).toBeTruthy();
  fireEvent.click(change);
  fireEvent.click(screen.getByRole("button", { name: "Import 2 rows" }));
  expect(await screen.findByText("1 row was added and 1 changed.")).toBeTruthy();
  expect(screen.getByText("1 row with errors was not imported.")).toBeTruthy();
  expect(await sent(requests, 1)).toMatchObject({ fingerprint: "f1", rows: [2, 4], sheet: "Hoja1", header_row: 3, columns: { name: 0, criticality: 1 } });
});

it("asks what an unknown value means and what the file lacks, and holds the import until it is checked", async () => {
  const first = seen({ unknown_values: [{ field: "criticality", value: "Tier 1", count: 3, meaning: null }], missing_values: { review_months: 2 } });
  const requests = stubApi({ [`POST ${base}/preview`]: [[200, first], [200, seen({ fingerprint: "f2" })]] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.change(await screen.findByLabelText("“Tier 1” in Criticality (3 rows)"), { target: { value: "critical" } });
  fireEvent.change(screen.getByLabelText("Months between reviews (missing in 2 rows)"), { target: { value: "12" } });
  expect((screen.getByRole("button", { name: "Import 1 row" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("You changed something. Update the preview before importing.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Update the preview" }));
  await waitFor(() => expect(requests.length).toBe(2));
  expect(await sent(requests, 1)).toMatchObject({ values: { criticality: { "Tier 1": "critical" } }, defaults: { review_months: "12" }, columns: { name: 0, criticality: 1 } });
  expect(((await screen.findByLabelText("Months between reviews", { selector: "input" })) as HTMLInputElement).value).toBe("12");
});

it("recognises the columns again when the sheet changes", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.change(await screen.findByLabelText("Sheet"), { target: { value: "Otra" } });
  fireEvent.click(screen.getByRole("button", { name: "Update the preview" }));
  await waitFor(() => expect(requests.length).toBe(2));
  expect(await sent(requests, 1)).toEqual({ sheet: "Otra", defaults: {} });
});

it("asks for the key column when no heading is known", async () => {
  stubApi({ [`POST ${base}/preview`]: [200, seen({ columns: {}, rows: [], counts: { new: 0, change: 0, same: 0, skipped: 0, error: 0 } })] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  expect(await screen.findByText(/We do not know which column holds “Supplier name”/)).toBeTruthy();
  const column = screen.getByLabelText("Supplier name");
  expect(column.closest("details")!.open).toBe(true);
  expect(within(column).getByRole("option", { name: "C: no heading, for example “x”" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Import/ })).toBeNull();
});

it("offers to check the file again when the data changed in between", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [409, { detail: { code: "import.changed" } }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Import 1 row" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Nothing was imported");
  fireEvent.click(screen.getByRole("button", { name: "Check the file again" }));
  await waitFor(() => expect(requests.map((r) => new URL(r.url).pathname.split("/").at(-1))).toEqual(["preview", "apply", "preview"]));
});

it("refuses other files before sending them, in the reader's language", async () => {
  const requests = stubApi({});
  renderWithProviders(<ImportView org={org()} target={{ kind: "register", framework: "synthetic" }} />);
  fireEvent.change(screen.getByLabelText("Excel or CSV file"), { target: { files: [sheet("old.xls")] } });
  expect((await screen.findByRole("alert")).textContent).toContain("Only .xlsx and .csv files can be imported.");
  expect(requests).toEqual([]);
  expect(screen.getByRole("link", { name: /Download the template/ }).getAttribute("href")).toBe("/api/v1/orgs/primary/frameworks/synthetic/import/template.xlsx");
});

it("gives an auditor no way to import", () => {
  renderWithProviders(<ImportView org={org("auditor")} target={{ kind: "suppliers" }} />);
  expect(screen.queryByLabelText("Excel or CSV file")).toBeNull();
});

it("brings assets into one analysis and says which row is still needed", async () => {
  const assets = "/api/v1/orgs/primary/risk-analyses/a1/assets/import";
  stubApi({ [`POST ${assets}/preview`]: [200, seen()], [`POST ${assets}/apply`]: [422, { detail: { code: "import.rows_needed" } }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "assets", analysis: "a1" }} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Import assets");
  expect(screen.getByRole("link", { name: "See the risk analysis" }).getAttribute("href")).toBe("/app/risk-analysis?org=primary&id=a1");
  expect(screen.getByRole("link", { name: /template/ }).getAttribute("href")).toBe(`${assets}/template.xlsx`);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Import 1 row" }));
  expect(await screen.findByText(/A ticked row depends on another one that is not ticked/)).toBeTruthy();
});

it("sends one import on a double click", async () => {
  const requests = stubApi({ [`POST ${base}/preview`]: [200, seen()], [`POST ${base}/apply`]: [200, { added: 1, changed: 0 }] });
  renderWithProviders(<ImportView org={org()} target={{ kind: "suppliers" }} />);
  choose();
  const submit = await screen.findByRole("button", { name: "Import 1 row" });
  act(() => { submit.click(); submit.click(); });
  expect(await screen.findByText(/^1 row was added/)).toBeTruthy();
  expect(requests.filter((r) => r.url.endsWith("/apply")).length).toBe(1);
});
