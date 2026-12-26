// @vitest-environment jsdom
import { focusManager } from "@tanstack/react-query";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectionsView } from "@/components/connections-view";
import { renderWithProviders, stubApi } from "./render";

/** Evidence uploaded by hand from services without a connector (manual-evidence-guides spec, issue 766). */
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = (role: "admin" | "member" = "admin") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";
const last = { evidence_id: "e1", uploaded_on: "2026-09-01", renew_on: "2026-12-01", overdue: true };
const guides = (over: object = {}, enabled = true) => ({
  file_uploads: { enabled, max_bytes: 25 * 1024 * 1024, extensions: ["csv", "pdf", "png"] },
  services: [{ key: "zendesk", name: "Zendesk", category: "support", read_on: "2026-12-26", documents: [
    { id: "team_members", title: "Team members and their roles", control_key: "ctl.access_review", control_title: "Access review", every_months: 3,
      steps: ["Open Admin Center.", "Export the team members."], documentation: "https://support.zendesk.com/team", needs: "An administrator", last: null, ...over },
    { id: "audit_log", title: "Changes in the audit log", control_key: "ctl.activity_logging_review", control_title: "Activity logging review", every_months: 6,
      steps: ["Open the audit log."], documentation: "https://support.zendesk.com/log", needs: null, last: null },
  ] }],
});
const connectors = { enabled: true, items: [{ key: "sentry", name: "Sentry", category: "monitoring", checks: 1, tested_on: null }] };
const routes = (over: object = {}, enabled = true): Record<string, [number, unknown]> => ({
  [`GET ${base}/connections`]: [200, []], [`GET ${base}/connectors`]: [200, connectors], [`GET ${base}/evidence-by-hand`]: [200, guides(over, enabled)],
});
const file = () => new File([new Uint8Array(12)], "export.csv", { type: "text/csv" });

async function open(name: string) {
  fireEvent.click(await screen.findByRole("button", { name }));
  return screen.getByRole("dialog");
}

it("finds a service without a connector, marked as evidence uploaded by hand", async () => {
  stubApi(routes());
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open("Add a connection");
  await within(panel).findByRole("button", { name: /Zendesk/ });
  fireEvent.change(within(panel).getByRole("searchbox"), { target: { value: "zend" } });
  expect(within(panel).getAllByRole("listitem").map((i) => i.textContent)).toEqual(["ZendeskSupport · Evidence uploaded by hand"]);
});

it("says what to export, for which control and how often, and uploads it as that control's evidence", async () => {
  const requests = stubApi({ ...routes(), [`POST ${base}/controls/ctl.access_review/evidence/files`]: [201, {}] });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open("Add a connection");
  fireEvent.click(await within(panel).findByRole("button", { name: /Zendesk/ }));
  expect(within(panel).getByText("Export the team members.")).toBeTruthy();
  expect(within(panel).getByText("Supports the control “Access review”. We suggest uploading it again every 3 months.")).toBeTruthy();
  expect(within(panel).getByText("What it takes: An administrator.")).toBeTruthy();
  expect(within(panel).getByText(/It never approves a control by itself/)).toBeTruthy();
  expect(within(panel).getByRole("link", { name: /Team members and their roles/ }).getAttribute("href")).toBe("https://support.zendesk.com/team");
  expect(within(panel).queryByLabelText(/key|token/i)).toBeNull();
  fireEvent.click(within(panel).getByRole("button", { name: "Upload file: Team members and their roles" }));
  expect((within(panel).getByLabelText("Evidence name") as HTMLInputElement).value).toBe("Zendesk: Team members and their roles");
  fireEvent.change(within(panel).getByLabelText("File"), { target: { files: [file()] } });
  fireEvent.click(within(panel).getByRole("button", { name: "Upload file" }));
  expect(await within(panel).findByText("File uploaded. The review is decided separately.")).toBeTruthy();
  const sent = await requests.find((r) => r.method === "POST")!.formData();
  expect(sent.get("guide")).toBe("zendesk.team_members");
});

it("lists what was uploaded, apart from the connections, and opens its steps to do it again", async () => {
  stubApi(routes({ last }));
  renderWithProviders(<ConnectionsView org={org("member")} />);
  const table = await screen.findByRole("group", { name: "Evidence uploaded by hand" });
  expect(within(table).getByText("1 Dec 2026").closest(".badge")).toBeTruthy();
  expect(screen.getByText(/No connections yet/)).toBeTruthy();
  fireEvent.click(within(table).getByRole("button", { name: "Upload again: Zendesk: Team members and their roles" }));
  const panel = screen.getByRole("dialog", { name: "Upload evidence by hand" });
  expect(within(panel).getByText("Export the team members.").closest("details")!.open).toBe(true);
  expect(within(panel).getByText("Open the audit log.").closest("details")!.open).toBe(false);
});

it("stops the reminders only after asking", async () => {
  const requests = stubApi({ ...routes({ last }), [`GET ${base}/evidence-by-hand`]: [[200, guides({ last })], [200, guides()]] as never,
    [`DELETE ${base}/evidence-by-hand/zendesk/team_members`]: [204, null] });
  renderWithProviders(<ConnectionsView org={org()} />);
  fireEvent.click(await screen.findByRole("button", { name: /^Stop reminders: Zendesk/ }));
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Stop reminders" }));
  expect(await screen.findByText(/Grulla will no longer remind you about “Zendesk/)).toBeTruthy();
  expect(screen.queryByRole("group", { name: "Evidence uploaded by hand" })).toBeNull();
});

it("offers a member the evidence by hand and no connection", async () => {
  const requests = stubApi(routes());
  renderWithProviders(<ConnectionsView org={org("member")} />);
  const panel = await open("Upload evidence by hand");
  expect((await within(panel).findAllByRole("listitem")).map((i) => i.textContent)).toEqual(["ZendeskSupport · Evidence uploaded by hand"]);
  expect(requests.some((r) => r.url.endsWith("/connectors"))).toBe(false);
});

it("says when files cannot be uploaded", async () => {
  stubApi(routes({}, false));
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open("Add a connection");
  fireEvent.click(await within(panel).findByRole("button", { name: /Zendesk/ }));
  expect(within(panel).getAllByText("Files cannot be uploaded in this environment yet.")).toHaveLength(2);
  expect(within(panel).queryByRole("button", { name: /^Upload file/ })).toBeNull();
});

it("keeps the form when a refresh in the background fails", async () => {
  const requests = stubApi({ ...routes(), [`GET ${base}/evidence-by-hand`]: [[200, guides()], [500, {}]] as never });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open("Add a connection");
  fireEvent.click(await within(panel).findByRole("button", { name: /Zendesk/ }));
  fireEvent.click(within(panel).getByRole("button", { name: "Upload file: Team members and their roles" }));
  fireEvent.change(within(panel).getByLabelText("Evidence name"), { target: { value: "Half typed" } });
  focusManager.setFocused(false);
  focusManager.setFocused(true); // back from the vendor's own page
  await waitFor(() => expect(requests.filter((r) => r.url.endsWith("/evidence-by-hand")).length).toBeGreaterThan(1));
  await new Promise((done) => setTimeout(done, 50));
  expect((within(panel).getByLabelText("Evidence name") as HTMLInputElement).value).toBe("Half typed");
  focusManager.setFocused(undefined);
});
