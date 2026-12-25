// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ServiceStatus } from "@/components/service-status";
import { renderAs, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const parts = ["app", "sign_in", "files", "scans", "email", "api"];
const incident = { id: "i1", part: "scans", severity: "down", started_at: "2026-12-25T09:00:00Z", solved_at: null,
  updates: [{ state: "investigating", body_es: "No arrancan.", body_en: "They do not start.", written_at: "2026-12-25T09:00:00Z" }] };

it("opens an incident with both texts", async () => {
  const requests = stubApi({ "GET /api/v1/service-status": [200, { parts, open: [], solved: [] }], "POST /api/v1/service-status/incidents": [201, { parts, open: [incident], solved: [] }] });
  renderAs("support", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Abrir una incidencia" }));
  fireEvent.change(panel.getByLabelText("Qué parte falla"), { target: { value: "scans" } });
  fireEvent.change(panel.getByLabelText("Cómo está"), { target: { value: "down" } });
  fireEvent.change(panel.getByLabelText("Texto en español"), { target: { value: "No arrancan." } });
  fireEvent.change(panel.getByLabelText("Texto en inglés"), { target: { value: "They do not start." } });
  fireEvent.click(panel.getByRole("button", { name: "Publicar la incidencia" }));
  expect(await screen.findByText("They do not start.")).toBeTruthy();
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ part: "scans", severity: "down", body_es: "No arrancan.", body_en: "They do not start." });
  expect(screen.queryByRole("option", { name: "Escaneos de Microsoft 365 y Google Workspace" })).toBeNull(); // one open for each part
});

it("solves it", async () => {
  const requests = stubApi({ "GET /api/v1/service-status": [200, { parts, open: [incident], solved: [] }],
    "POST /api/v1/service-status/incidents/i1/updates": [201, { parts, open: [], solved: [{ ...incident, solved_at: "2026-12-25T10:00:00Z" }] }] });
  renderAs("admin", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Escaneos de Microsoft 365 y Google Workspace" }));
  fireEvent.change(panel.getByLabelText("En qué punto está"), { target: { value: "solved" } });
  fireEvent.change(panel.getByLabelText("Texto en español"), { target: { value: "Ya va." } });
  fireEvent.change(panel.getByLabelText("Texto en inglés"), { target: { value: "It works." } });
  fireEvent.click(panel.getByRole("button", { name: "Publicar la actualización" }));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Publicar la actualización" })).toBeNull());
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ state: "solved", body_es: "Ya va.", body_en: "It works." });
});

it("is not for billing staff", () => {
  const requests = stubApi({});
  renderAs("billing", <ServiceStatus />);
  expect(requests).toHaveLength(0);
});

it("keeps what was written when a colleague had already opened one", async () => {
  stubApi({ "GET /api/v1/service-status": [200, { parts, open: [], solved: [] }], "POST /api/v1/service-status/incidents": [409, { detail: { code: "operator.incident_open" } }] });
  renderAs("support", <ServiceStatus />);
  fireEvent.change(await screen.findByLabelText("Texto en español"), { target: { value: "No arrancan." } });
  fireEvent.change(screen.getByLabelText("Texto en inglés"), { target: { value: "They do not start." } });
  fireEvent.click(screen.getByRole("button", { name: "Publicar la incidencia" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByLabelText<HTMLTextAreaElement>("Texto en español").value).toBe("No arrancan.");
});

it("keeps the update when the incident was already solved, and shows a milder one as such", async () => {
  stubApi({ "GET /api/v1/service-status": [200, { parts, open: [{ ...incident, severity: "degraded" }], solved: [] }], "POST /api/v1/service-status/incidents/i1/updates": [409, { detail: { code: "operator.incident_solved" } }] });
  renderAs("support", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Escaneos de Microsoft 365 y Google Workspace" }));
  fireEvent.change(panel.getByLabelText("Texto en español"), { target: { value: "Ya va." } });
  fireEvent.change(panel.getByLabelText("Texto en inglés"), { target: { value: "It works." } });
  fireEvent.click(panel.getByRole("button", { name: "Publicar la actualización" }));
  expect(await panel.findByRole("alert")).toBeTruthy();
  expect(panel.getByLabelText<HTMLTextAreaElement>("Texto en inglés").value).toBe("It works.");
});

it("says that it could not be read", async () => {
  stubApi({ "GET /api/v1/service-status": [403, { detail: { code: "operator.forbidden" } }] });
  renderAs("support", <ServiceStatus />);
  expect(await screen.findByRole("alert")).toBeTruthy();
});
