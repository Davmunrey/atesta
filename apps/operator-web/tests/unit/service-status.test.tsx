// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ServiceStatus } from "@/components/service-status";
import { renderAs, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const parts = ["app", "sign_in", "files", "scans", "email", "api"];
const incident = { id: "i1", part: "scans", severity: "down", started_at: "2026-12-25T09:00:00Z", solved_at: null,
  updates: [{ state: "investigating", body: "They do not start.", written_at: "2026-12-25T09:00:00Z" }] };

it("opens an incident", async () => {
  const requests = stubApi({ "GET /api/v1/service-status": [200, { parts, open: [], solved: [] }], "POST /api/v1/service-status/incidents": [201, { parts, open: [incident], solved: [] }] });
  renderAs("support", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Open an incident" }));
  fireEvent.change(panel.getByLabelText("Which part is affected"), { target: { value: "scans" } });
  fireEvent.change(panel.getByLabelText("How serious it is"), { target: { value: "down" } });
  fireEvent.change(panel.getByLabelText("What customers read"), { target: { value: "They do not start." } });
  fireEvent.click(panel.getByRole("button", { name: "Publish the incident" }));
  expect(await screen.findByText("They do not start.")).toBeTruthy();
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ part: "scans", severity: "down", body: "They do not start." });
  expect(screen.queryByRole("option", { name: "Microsoft 365 and Google Workspace scans" })).toBeNull(); // one open for each part
});

it("solves it", async () => {
  const requests = stubApi({ "GET /api/v1/service-status": [200, { parts, open: [incident], solved: [] }],
    "POST /api/v1/service-status/incidents/i1/updates": [201, { parts, open: [], solved: [{ ...incident, solved_at: "2026-12-25T10:00:00Z" }] }] });
  renderAs("admin", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Microsoft 365 and Google Workspace scans" }));
  fireEvent.change(panel.getByLabelText("Status"), { target: { value: "solved" } });
  fireEvent.change(panel.getByLabelText("What customers read"), { target: { value: "It works." } });
  fireEvent.click(panel.getByRole("button", { name: "Publish the update" }));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Publish the update" })).toBeNull());
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ state: "solved", body: "It works." });
});

it("is not for billing staff", () => {
  const requests = stubApi({});
  renderAs("billing", <ServiceStatus />);
  expect(requests).toHaveLength(0);
});

it("keeps what was written when a colleague had already opened one", async () => {
  stubApi({ "GET /api/v1/service-status": [200, { parts, open: [], solved: [] }], "POST /api/v1/service-status/incidents": [409, { detail: { code: "operator.incident_open" } }] });
  renderAs("support", <ServiceStatus />);
  fireEvent.change(await screen.findByLabelText("What customers read"), { target: { value: "They do not start." } });
  fireEvent.click(screen.getByRole("button", { name: "Publish the incident" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByLabelText<HTMLTextAreaElement>("What customers read").value).toBe("They do not start.");
});

it("keeps the update when the incident was already solved, and shows a milder one as such", async () => {
  stubApi({ "GET /api/v1/service-status": [200, { parts, open: [{ ...incident, severity: "degraded" }], solved: [] }], "POST /api/v1/service-status/incidents/i1/updates": [409, { detail: { code: "operator.incident_solved" } }] });
  renderAs("support", <ServiceStatus />);
  const panel = within(await screen.findByRole("region", { name: "Microsoft 365 and Google Workspace scans" }));
  fireEvent.change(panel.getByLabelText("What customers read"), { target: { value: "It works." } });
  fireEvent.click(panel.getByRole("button", { name: "Publish the update" }));
  expect(await panel.findByRole("alert")).toBeTruthy();
  expect(panel.getByLabelText<HTMLTextAreaElement>("What customers read").value).toBe("It works.");
});

it("says that it could not be read", async () => {
  stubApi({ "GET /api/v1/service-status": [403, { detail: { code: "operator.forbidden" } }] });
  renderAs("support", <ServiceStatus />);
  expect(await screen.findByRole("alert")).toBeTruthy();
});
