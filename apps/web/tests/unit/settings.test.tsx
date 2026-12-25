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
  expect(screen.getByText(/Solo la persona propietaria/)).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Descargar exportación" })).toBeNull();
});

it("links the export download", () => {
  stubApi({});
  renderWithProviders(<SettingsView org={org} />);
  expect(screen.getByRole("link", { name: "Descargar exportación" }).getAttribute("href")).toBe("/api/v1/orgs/primary/export");
  expect(screen.getByRole("link", { name: "Descargar los archivos" }).getAttribute("href")).toBe("/api/v1/orgs/primary/export/files");
});

it("asks for the exact name before requesting closure", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/closure": [202, { requested_at: "2026-11-23T10:00:00Z", erase_after: "2026-12-23T10:00:00Z" }] });
  renderWithProviders(<SettingsView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Cerrar la organización" }));
  const panel = within(screen.getByRole("dialog", { name: "Cerrar y borrar" }));
  expect(panel.getByText(/sus datos y archivos se borran 30 días después/)).toBeTruthy();
  const close = panel.getByRole("button", { name: "Cerrar la organización" }) as HTMLButtonElement;
  const input = screen.getByLabelText("Escribe «Synthetic Team» para confirmar");
  fireEvent.change(input, { target: { value: "synthetic team" } });
  expect(close.disabled).toBe(true);
  fireEvent.change(input, { target: { value: "Synthetic Team" } });
  expect(close.disabled).toBe(false);
  fireEvent.click(close);
  const post = await vi.waitFor(() => { const r = requests.find((q) => q.method === "POST"); if (!r) throw new Error("no post"); return r; });
  expect(await post.json()).toEqual({ confirm_name: "Synthetic Team" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); // and it does not come back if the closure is cancelled
  fireEvent.click(screen.getByRole("button", { name: "Cerrar la organización" }));
  expect((screen.getByLabelText("Escribe «Synthetic Team» para confirmar") as HTMLInputElement).value).toBe("");
});

it("shows the erase date and lets the owner cancel", async () => {
  const requests = stubApi({ "DELETE /api/v1/orgs/primary/closure": [204, null] });
  renderWithProviders(<SettingsView org={{ ...org, closure_erase_after: "2026-12-23T10:00:00Z" }} />);
  expect(screen.getByText("Cierre solicitado: los datos y archivos se borrarán el 23 de diciembre de 2026.").getAttribute("role")).toBe("status");
  fireEvent.click(screen.getByRole("button", { name: "Cancelar el cierre" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "DELETE")) throw new Error("no delete"); });
});

it("lets the owner choose the language of the organization's email", async () => {
  const requests = stubApi({ "PUT /api/v1/orgs/primary/locale": [200, { locale: "en" }] });
  renderWithProviders(<SettingsView org={{ ...org, organization_locale: "es" }} />);
  const select = screen.getByLabelText("Idioma de los avisos por email") as HTMLSelectElement;
  expect(select.value).toBe("es");
  fireEvent.change(select, { target: { value: "en" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar el idioma" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "PUT")) throw new Error("no PUT"); });
  expect(await requests.find((r) => r.method === "PUT")!.clone().json()).toEqual({ locale: "en" });
  expect(await screen.findByText("Guardado. Los avisos llegarán en English.")).toBeTruthy();
});

const readiness = [{ key: "ens", name: "ENS", assessed: 3, followed: true }, { key: "dora", name: "DORA", assessed: 0, followed: true }];
const connection = { id: "c1", provider: "m365", status: "active", display_name: "Microsoft 365" };

it("lists what to take with you, and how to remove the access of what is connected", async () => {
  stubApi({ "GET /api/v1/orgs/primary/readiness": [200, readiness], "GET /api/v1/orgs/primary/connections": [200, [connection]] });
  renderWithProviders(<SettingsView org={org} />);
  const take = within(screen.getByRole("region", { name: /Llevarte tus datos/ }));
  expect((await take.findByRole("link", { name: "Abrir el dossier de ENS" })).getAttribute("href")).toBe("/app/dossier?org=primary&framework=ens");
  expect(take.queryByText("Dossier de DORA")).toBeNull(); // nothing recorded on it
  expect(await take.findByText("Quitar el acceso de Atesta en Microsoft 365")).toBeTruthy();
  expect(take.queryByText("Quitar el acceso de Atesta en Google Workspace")).toBeNull();
});

it("says what a pause does before it starts, and ends it with one press", async () => {
  const requests = stubApi({ "POST /api/v1/orgs/primary/pause": [200, { paused_at: "2026-11-23T10:00:00Z" }], "DELETE /api/v1/orgs/primary/pause": [204, null] });
  const { unmount } = renderWithProviders(<SettingsView org={org} />);
  fireEvent.click(screen.getByRole("button", { name: "Pausar la organización" }));
  const panel = within(screen.getByRole("dialog", { name: "Hacer una pausa" }));
  expect(panel.getByText(/tampoco los de los plazos de un incidente/)).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Pausar la organización" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "POST")) throw new Error("no post"); });
  unmount();
  renderWithProviders(<SettingsView org={{ ...org, paused_at: "2026-11-23T10:00:00Z" }} />);
  expect(screen.getByText("En pausa desde el 23 de noviembre de 2026.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Reanudar" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "DELETE")) throw new Error("no delete"); });
});

it("tells everyone why nothing can be changed, and only an owner can resume it from there", () => {
  stubApi({});
  const paused = { ...org, paused_at: "2026-11-23T10:00:00Z" };
  const { unmount } = renderWithProviders(<PausedNotice org={paused} />);
  expect(screen.getByRole("button", { name: "Reanudar" })).toBeTruthy();
  unmount();
  renderWithProviders(<PausedNotice org={{ ...paused, role: "member" }} />);
  expect(screen.getByText(/La reanuda una persona propietaria/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Reanudar" })).toBeNull();
});
