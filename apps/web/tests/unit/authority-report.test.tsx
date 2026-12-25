// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthorityReportView } from "@/components/authority-report-view";
import { AuthorityReportsPanel } from "@/components/authority-reports-panel";
import { goTo } from "@/lib/navigation";
import { offer, report, set } from "../fixtures/authority-report";
import { renderWithProviders, stubApi } from "./render";

// Reports for an authority (incident-reports spec), on a small invented report.
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/frameworks/synthetic/reports";
const record = `${base}/records/rep1`;
const routes = (held = report) => ({ [`GET ${base}`]: [200, set] as [number, unknown], [`GET ${record}`]: [200, held] as [number, unknown] });
const view = (role: "owner" | "member" | "auditor" = "member", locale: "es" | "en" = "es") =>
  renderWithProviders(<AuthorityReportView org={org(role)} frameworkKey="synthetic" reportId="rep1" />, locale);
const group = (name: string) => screen.getByRole("region", { name });

it("opens what the stage asks for and says what is missing beside the field", async () => {
  stubApi(routes());
  view();
  expect((await screen.findAllByText(/Falta 1 dato/))[0]!.closest(".record-summary")).toBeTruthy();
  expect(group("Entidad").querySelector("details")!.open).toBe(true);
  expect(group("Causas").querySelector("details")!.open).toBe(false);
  expect(screen.getByLabelText("1.2 Nombre").getAttribute("aria-describedby")).toBeTruthy();
  expect(within(group("Entidad")).getByText("Falta para esta fase.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("1.1 Tipo de informe"), { target: { value: "last" } });
  expect(group("Causas").querySelector("details")!.open).toBe(true);
  expect(within(group("Causas")).getByText("Obligatorio si hay otros.")).toBeTruthy();
});

it("saves every answer over the version it read, and keeps the seconds nobody changed", async () => {
  const saved = { ...report, version: 4, missing: 0, missing_fields: [] };
  const requests = stubApi({ ...routes(), [`PUT ${record}`]: [200, saved] });
  view();
  fireEvent.change(await screen.findByLabelText("1.2 Nombre"), { target: { value: " Banco " } });
  fireEvent.click(screen.getByLabelText("Otros"));
  fireEvent.change(screen.getByLabelText("2.2 Cuáles"), { target: { value: "Fuego" } });
  fireEvent.change(screen.getByLabelText("Horas"), { target: { value: "5" } });
  expect((screen.getByRole("button", { name: "Rellenar y descargar" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getAllByRole("button", { name: /^Guardar/ })[0]!);
  expect((await screen.findAllByText("Guardado.")).length).toBe(2);
  expect(await requests.at(-1)!.json()).toEqual({ version: 3, answers: {
    "1.1": "first", "1.2": "Banco", "1.5": "2026-12-24T08:30:17Z", "2.1": ["other"], "2.2": "Fuego", "2.3": "000:05:00" } });
  expect((screen.getByRole("button", { name: "Rellenar y descargar" }) as HTMLButtonElement).disabled).toBe(false);
  expect(screen.getByText(/^No falta ningún dato obligatorio/)).toBeTruthy();
});

it("keeps what was typed when somebody else saved first", async () => {
  stubApi({ ...routes(), [`PUT ${record}`]: [409, { detail: { code: "compliance.report_changed" } }] });
  view();
  fireEvent.change(await screen.findByLabelText("1.2 Nombre"), { target: { value: "Banco" } });
  fireEvent.click(screen.getAllByRole("button", { name: /^Guardar/ })[0]!);
  expect((await screen.findAllByText(/^Otra persona ha guardado este informe/)).length).toBeGreaterThan(0);
  expect((screen.getByLabelText("1.2 Nombre") as HTMLInputElement).value).toBe("Banco");
  expect(screen.getAllByText("Hay cambios sin guardar.").length).toBe(2);
});

it("opens the closed group that holds an answer the browser refuses, and sends nothing", async () => {
  const requests = stubApi(routes());
  view();
  fireEvent.change(await screen.findByLabelText("2.5 Clientes afectados"), { target: { value: "101" } });
  fireEvent.click(screen.getAllByRole("button", { name: /^Guardar/ })[0]!);
  expect(group("Causas").querySelector("details")!.open).toBe(true);
  expect(requests.every((r) => r.method === "GET")).toBe(true);
});

it("returns the authority's workbook filled in", async () => {
  const requests = stubApi(routes());
  const stubbed = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    if (!request.url.endsWith("/workbook")) return stubbed(request);
    requests.push(request);
    return new Response("filled", { headers: { "content-type": "application/octet-stream" } });
  }));
  const saved: string[] = [];
  Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
  view("owner");
  const file = new File(["blank"], "Plantilla.xlsx");
  fireEvent.change(await screen.findByLabelText("Plantilla sin rellenar"), { target: { files: [file] } });
  fireEvent.submit(screen.getByLabelText("Plantilla sin rellenar").closest("form")!);
  expect(await screen.findByText(/^Excel descargado\./)).toBeTruthy();
  expect(saved).toEqual(["Plantilla_first.xlsx"]);
  expect(requests.at(-1)!.headers.get("content-type")).toBe("application/octet-stream");
});

it("shows an auditor the answers and nothing to change, in English too", async () => {
  stubApi(routes({ ...report, answers: { ...report.answers, "1.4": "EUR", "2.1": ["attack", "other"], "2.3": "001:02:03", "2.5": "2.4" } }));
  view("auditor", "en");
  expect(await screen.findByText("Attack and Other")).toBeTruthy();
  expect(screen.getByText("1 day, 2 hours, 3 minutes")).toBeTruthy();
  expect(screen.getByText("Euro (EUR)")).toBeTruthy();
  expect(screen.getByText("2.4%")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

const list = "/api/v1/orgs/primary/authority-reports";
const panel = (role: "member" | "auditor", incidentId: string | null) => renderWithProviders(<AuthorityReportsPanel org={org(role)} incidentId={incidentId} />);

it("starts the report of an incident once and then opens it", async () => {
  const requests = stubApi({ [`GET ${list}`]: [200, { offers: [offer], records: [] }], [`POST ${base}/records`]: [409, { detail: { code: "compliance.report_exists" } }] });
  panel("member", "inc1");
  const button = await screen.findByRole("button", { name: "Preparar el informe" });
  fireEvent.click(button);
  fireEvent.click(button);
  expect(await screen.findByText(/^Este incidente ya tiene su informe/)).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST").length).toBe(1);
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ report: "synthetic", incident_id: "inc1" });
  cleanup();
  stubApi({ [`GET ${list}`]: [200, { offers: [offer], records: [report] }] });
  panel("member", "inc1");
  expect((await screen.findByRole("link", { name: "Abrir el informe" })).getAttribute("href")).toBe("/app/authority-report?org=primary&framework=synthetic&id=rep1");
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("Falta 1 dato")).toBeTruthy();
});

it("opens the report it started without waiting for the list behind it", async () => {
  vi.mocked(goTo).mockClear();
  stubApi({ [`GET ${list}`]: [[200, { offers: [offer], records: [] }], [200, { offers: [offer], records: [report] }]], [`POST ${base}/records`]: [201, report] });
  const stubbed = globalThis.fetch;
  let lists = 0;
  vi.stubGlobal("fetch", vi.fn((request: Request) => request.method === "GET" && ++lists > 1 ? new Promise<Response>(() => {}) : stubbed(request)));
  panel("member", "inc1");
  fireEvent.click(await screen.findByRole("button", { name: "Preparar el informe" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/authority-report?org=primary&framework=synthetic&id=rep1"));
});

it("shows nothing where no framework asks for a report, and no button to whoever only reads", async () => {
  const requests = stubApi({ [`GET ${list}`]: [200, { offers: [offer], records: [] }] });
  const { container } = panel("auditor", null); // the offer is about incidents, not threats
  await vi.waitFor(() => expect(requests.length).toBe(1));
  expect(container.textContent).toBe("");
  cleanup();
  stubApi({ [`GET ${list}`]: [200, { offers: [offer], records: [] }] });
  panel("auditor", "inc1");
  expect(await screen.findByText("Nadie ha empezado este informe.")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
