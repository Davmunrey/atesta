// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FormView } from "@/components/form-view";
import type { FormRecord } from "@/lib/api/forms";
import { blocked, form, row } from "../fixtures/official-form";
import { actions, renderWithProviders, stubApi } from "./render";

// Official forms (official-forms spec), on a small invented form.
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/frameworks/synthetic/form";
const routes = (record: FormRecord) => ({ [`GET ${base}`]: [200, form] as [number, unknown], [`GET ${base}/rows`]: [200, record] as [number, unknown] });
const view = (role: "owner" | "member" | "auditor", table: string | null = null) =>
  renderWithProviders(<FormView org={org(role)} frameworkKey="synthetic" tableCode={table} />);

it("lists the templates with their state and refuses the file while something blocks it", async () => {
  stubApi(routes(blocked));
  view("member");
  expect((await screen.findByText(/item prevents the file from being created/)).closest(".record-summary")!.textContent)
    .toBe("Needs action 1 item prevents the file from being created and 1 item the authority would flag.");
  const table = screen.getByRole("region", { name: "State of each template" });
  expect(within(table).getByRole("link", { name: "Providers" }).getAttribute("href")).toBe("/app/form?org=primary&framework=synthetic&table=T.01");
  expect(within(table).getByText("1 blocks the file").closest(".badge")?.getAttribute("data-severity")).toBe("overdue");
  expect((screen.getByRole("button", { name: "Download the file" }) as HTMLButtonElement).disabled).toBe(true);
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
  expect(await screen.findByText(/^No mandatory data is missing among what Grulla checks/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Download the file" }));
  expect(await screen.findByText(/^File downloaded\./)).toBeTruthy();
  expect(saved).toEqual(["CODE.IND.zip"]);
  expect(await requests.at(-1)!.json()).toEqual({ reference_date: "2025-12-31", level: "individual" });
});

it("brings in suppliers and says when there is nothing new", async () => {
  stubApi({ ...routes({ rows: [], findings: [] }), [`POST ${base}/bring-in`]: [[200, { ...blocked, suppliers: 1, contracts: 2 }], [200, { ...blocked, suppliers: 0, contracts: 0 }]] });
  view("member");
  fireEvent.click(await screen.findByRole("button", { name: "Add from the supplier register" }));
  expect(await screen.findByText("Added 1 supplier and 2 contracts.")).toBeTruthy();
  expect(screen.getByText("1 blocks the file")).toBeTruthy(); // the record it answered with
  fireEvent.click(screen.getByRole("button", { name: "Add from the supplier register" }));
  expect(await screen.findByText("There are no new suppliers or contracts.")).toBeTruthy();
});

it("edits a row where it is, with its problem beside the field", async () => {
  const requests = stubApi({ ...routes(blocked), [`PUT ${base}/rows/r1`]: [200, { rows: [{ ...row, values: { ...row.values, c1: "ES1" }, shown: { ...row.shown, c1: "ES1" } }], findings: [] }] });
  view("member", "T.01");
  fireEvent.click(await screen.findByRole("button", { name: "Edit “Nube Ejemplo”" }));
  const edit = document.querySelector<HTMLElement>(".official-form-edit")!;
  const code = within(edit).getByLabelText("Code");
  expect(code.getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById(code.getAttribute("aria-describedby")!)!.textContent).toBe("This is missing.");
  expect(within(edit).getByRole("option", { name: "Spain (ES)" })).toBeTruthy();
  expect(within(edit).getByRole("option", { name: "clearing" }).getAttribute("lang")).toBeNull();
  fireEvent.change(code, { target: { value: "ES1" } });
  fireEvent.change(within(edit).getByLabelText("Parent"), { target: { value: "self" } });
  fireEvent.click(within(edit).getByRole("button", { name: "Save" }));
  expect(await screen.findByText("ES1 · Nube Ejemplo", { selector: ".policy-row span" })).toBeTruthy();
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ version: 3, values: { c1: "ES1", c2: "Nube Ejemplo", c4: "self", c5: "x:1" } });
});

it("does not ask for what it copies, and asks before removing", async () => {
  const requests = stubApi({ ...routes(blocked), [`DELETE ${base}/rows/r1`]: [409, { detail: { code: "compliance.form_row_in_use" } }] });
  view("member", "T.02");
  const provider = await screen.findByLabelText("Provider");
  expect(within(provider).getByRole("option", { name: "Nube Ejemplo" })).toBeTruthy();
  expect(screen.queryByLabelText("Country of the provider")).toBeNull();
  expect(screen.getByText("Mandatory depending on what you state in other fields")).toBeTruthy();
  cleanup();
  view("member", "T.01");
  fireEvent.click(await screen.findByRole("button", { name: "Remove “Nube Ejemplo”" }));
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Remove" })).getByRole("button", { name: "Remove" }));
  expect(await screen.findByText("Other rows point to this one. Change or remove them first.")).toBeTruthy();
});

it("lets an auditor read the rows and nothing else", async () => {
  stubApi(routes(blocked));
  view("auditor", "T.01");
  expect(await screen.findByRole("heading", { level: 1, name: "Providers" })).toBeTruthy();
  expect(screen.getByText("Added from a supplier")).toBeTruthy();
  expect(actions()).toEqual([]);
  cleanup();
  view("auditor");
  await waitFor(() => expect(screen.getByRole("region", { name: "State of each template" })).toBeTruthy());
  expect(actions()).toEqual([]);
});
