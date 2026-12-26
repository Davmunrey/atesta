// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PausedNotice } from "@/components/leaving";
import { SettingsView } from "@/components/settings-view";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };

it("is for owners only", () => {
  stubApi({});
  renderWithProviders(<SettingsView org={{ ...org, role: "admin" }} />);
  expect(screen.getByText(/Only the organization's owners can see its settings/)).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Download export" })).toBeNull();
});

it("links the export download", () => {
  stubApi({});
  renderWithProviders(<SettingsView org={org} />);
  expect(screen.getByRole("link", { name: "Download export" }).getAttribute("href")).toBe("/api/v1/orgs/primary/export");
  expect(screen.getByRole("link", { name: "Download the files" }).getAttribute("href")).toBe("/api/v1/orgs/primary/export/files");
});

it("asks for the exact name before requesting closure", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/closure": [202, { requested_at: "2026-11-23T10:00:00Z", erase_after: "2026-12-23T10:00:00Z" }] });
  renderWithProviders(<SettingsView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Close the organization" }));
  const panel = within(screen.getByRole("dialog", { name: "Close and erase" }));
  expect(panel.getByText(/Closing the organization erases its data and files 30 days later/)).toBeTruthy();
  expect(panel.getByText(/Encrypted copies of the database .* within 8 weeks/)).toBeTruthy(); // #877
  const close = panel.getByRole("button", { name: "Close the organization" }) as HTMLButtonElement;
  const input = screen.getByLabelText("Type “Synthetic Team” to confirm");
  fireEvent.change(input, { target: { value: "synthetic team" } });
  expect(close.disabled).toBe(true);
  fireEvent.change(input, { target: { value: "Synthetic Team" } });
  expect(close.disabled).toBe(false);
  fireEvent.click(close);
  const post = await vi.waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });
  expect(await post.json()).toEqual({ confirm_name: "Synthetic Team" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); // and it does not come back if the closure is cancelled
  fireEvent.click(screen.getByRole("button", { name: "Close the organization" }));
  expect((screen.getByLabelText("Type “Synthetic Team” to confirm") as HTMLInputElement).value).toBe("");
});

it("shows the erase date and lets the owner cancel", async () => {
  const requests = stubApi({ "DELETE /api/v1/orgs/primary/closure": [204, null] });
  renderWithProviders(<SettingsView org={{ ...org, closure_erase_after: "2026-12-23T10:00:00Z" }} />);
  expect(screen.getByText("Closure requested: the data and files will be erased on 23 December 2026.").getAttribute("role")).toBe("status");
  fireEvent.click(screen.getByRole("button", { name: "Cancel the closure" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "DELETE")) throw new Error("no delete"); });
});

it("lets the owner choose the language of the organization's email", async () => {
  const requests = stubApi({ "PUT /api/v1/orgs/primary/locale": [200, { locale: "en" }] });
  renderWithProviders(<SettingsView org={{ ...org, organization_locale: "es" }} />);
  const select = screen.getByLabelText("Language of what you send out") as HTMLSelectElement;
  expect(select.value).toBe("es");
  fireEvent.change(select, { target: { value: "en" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "PUT")) throw new Error("no PUT"); });
  expect(await requests.find((r) => r.method === "PUT")!.clone().json()).toEqual({ locale: "en" });
  expect(await screen.findByText("Saved. What you send out will be in English.")).toBeTruthy();
});

const readiness = [{ key: "ens", name: "ENS", assessed: 3, followed: true }, { key: "dora", name: "DORA", assessed: 0, followed: true }];
const connection = { id: "c1", provider: "m365", status: "active", display_name: "Microsoft 365" };

it("lists what to take with you, and how to remove the access of what is connected", async () => {
  stubApi({ "GET /api/v1/orgs/primary/readiness": [200, readiness], "GET /api/v1/orgs/primary/connections": [200, [connection]] });
  renderWithProviders(<SettingsView org={org} />);
  const take = within(screen.getByRole("region", { name: /Take your data with you/ }));
  expect((await take.findByRole("link", { name: "Open the ENS dossier" })).getAttribute("href")).toBe("/app/dossier?org=primary&framework=ens");
  expect(take.queryByText("DORA dossier")).toBeNull(); // nothing recorded on it
  expect(await take.findByText("Remove Grulla's access in Microsoft 365")).toBeTruthy();
  expect(take.queryByText("Remove Grulla's access in Google Workspace")).toBeNull();
});

it("says what a pause does before it starts, and ends it with one press", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/pause": [200, { paused_at: "2026-11-23T10:00:00Z" }], "DELETE /api/v1/orgs/primary/pause": [204, null] });
  const { unmount } = renderWithProviders(<SettingsView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Pause the organization" }));
  const panel = within(screen.getByRole("dialog", { name: "Take a break" }));
  expect(panel.getByText(/not even about an incident's deadlines/)).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Pause the organization" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "POST")) throw new Error("no post"); });
  unmount();
  renderWithProviders(<SettingsView org={{ ...org, paused_at: "2026-11-23T10:00:00Z" }} />);
  expect(screen.getByText("Paused since 23 November 2026.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Resume" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "DELETE")) throw new Error("no delete"); });
});

it("tells everyone why nothing can be changed, and only an owner can resume it from there", () => {
  stubApi({});
  const paused = { ...org, paused_at: "2026-11-23T10:00:00Z" };
  const { unmount } = renderWithProviders(<PausedNotice org={paused} />);
  expect(screen.getByRole("button", { name: "Resume" })).toBeTruthy();
  unmount();
  renderWithProviders(<PausedNotice org={{ ...paused, role: "member" }} />);
  expect(screen.getByText(/An owner can resume it/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Resume" })).toBeNull();
});
