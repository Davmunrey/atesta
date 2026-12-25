// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectionsView } from "@/components/connections-view";
import { renderWithProviders, stubApi } from "./render";

/** Applications connected with a read-only key (connector-definitions spec, issue 741). */
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = (role: "admin" | "member" = "admin") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";
const KEY = "s3cret-value";
const sentry = {
  key: "sentry", name: "Sentry", category: "monitoring", checks: 1, tested_on: null,
  setup_es: ["Crea una integración interna.", "Copia el token."], setup_en: ["Create an internal integration.", "Copy the token."],
  documentation: "https://docs.sentry.io/api/permissions/",
  account: [
    { id: "region", label_es: "Región de los datos", label_en: "Data region", multiline: false, choices: ["us", "de"] },
    { id: "organization", label_es: "Identificador de la organización", label_en: "Organization slug", multiline: false, choices: [] },
  ],
  credential: [{ id: "token", label_es: "Token de la integración", label_en: "Integration token", multiline: false, choices: [] }],
  reads: [{ id: "sentry_two_factor", title_es: "La organización exige el segundo factor", title_en: "The organization requires a second factor" }],
  limits: ["credential_kind_not_readable"],
};
const list = (enabled = true) => ({ enabled, items: [
  { key: "cloudflare", name: "Cloudflare", category: "network", checks: 4, tested_on: null },
  { key: "sentry", name: "Sentry", category: "monitoring", checks: 1, tested_on: null },
] });
const conn = (over: object) => ({
  id: "k1", provider: "sentry", provider_name: "Sentry", status: "pending_setup", display_name: "Errores", allowlist_version: "sentry-v1",
  created_at: "2026-12-25T10:00:00Z", verified_at: null, consented: false, tenant_id: null, google_subject_set: false, primary_domain: null, with_key: true, ...over,
});
const detail = (over: object, last: object | null = null) => ({
  ...conn(over), account: { region: "de", organization: "contoso" }, google_client_id: null, google_verifier_client_id: null,
  expected_access: { permissions: [], scan_scopes: [], verifier_scopes: [] }, last_verification: last,
});
const routes: Record<string, [number, unknown]> = { [`GET ${base}/connectors`]: [200, list()], [`GET ${base}/connectors/sentry`]: [200, sentry] };

async function open(name = "Añadir una conexión") {
  fireEvent.click(await screen.findByRole("button", { name }));
  return screen.getByRole("dialog");
}

it("finds a service by its name or its kind, without accents", async () => {
  stubApi({ [`GET ${base}/connections`]: [200, []], ...routes });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open();
  expect(await within(panel).findByRole("button", { name: /Cloudflare.*Red · 4 comprobaciones/ })).toBeTruthy();
  const search = within(panel).getByRole("searchbox", { name: "Buscar un servicio" });
  fireEvent.change(search, { target: { value: "SUPERVISION" } });
  expect(within(panel).getAllByRole("listitem").map((i) => i.textContent)).toEqual(["SentrySupervisión · 1 comprobación"]);
  fireEvent.change(search, { target: { value: "nada" } });
  expect(within(panel).getByText("Ningún servicio coincide con la búsqueda.")).toBeTruthy();
});

it("shows the steps, stores the key and asks for its verification", async () => {
  const requests = stubApi({
    [`GET ${base}/connections`]: [[200, []], [200, [conn({ status: "verifying" })]]], ...routes,
    [`POST ${base}/connectors/sentry/connections`]: [201, conn({})],
    [`POST ${base}/connections/k1/verify`]: [202, { id: "s1" }],
  });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open();
  fireEvent.click(await within(panel).findByRole("button", { name: /Sentry/ }));
  expect(await within(panel).findByText("Crea una integración interna.")).toBeTruthy();
  expect(within(panel).getByRole("link", { name: /Ayuda oficial de Sentry/ }).getAttribute("href")).toBe(sentry.documentation);
  expect(within(panel).getByText(/aún no la hemos probado con una cuenta real/)).toBeTruthy();
  expect(within(panel).getByText(/no permite comprobar desde fuera qué tipo de clave es/)).toBeTruthy();
  const token = within(panel).getByLabelText("Token de la integración") as HTMLInputElement;
  expect(token.type).toBe("password");
  fireEvent.change(within(panel).getByRole("combobox", { name: "Región de los datos" }), { target: { value: "de" } });
  fireEvent.change(within(panel).getByRole("textbox", { name: "Identificador de la organización" }), { target: { value: " contoso " } });
  fireEvent.change(token, { target: { value: KEY } });
  fireEvent.click(within(panel).getByRole("button", { name: "Conectar" }));
  expect(await screen.findByText("Comprobando la clave y haciendo la primera lectura.")).toBeTruthy();
  const posts = requests.filter((r) => r.method === "POST");
  expect(posts.map((r) => new URL(r.url).pathname)).toEqual([`${base}/connectors/sentry/connections`, `${base}/connections/k1/verify`]);
  expect(await posts[0]!.clone().json()).toEqual({ account: { region: "de", organization: "contoso" }, credential: { token: KEY } });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.body.innerHTML).not.toContain(KEY);
});

it("takes a private key of several lines as it is", async () => {
  const requests = stubApi({
    [`GET ${base}/connections`]: [200, []], [`GET ${base}/connectors`]: [200, list()],
    [`GET ${base}/connectors/sentry`]: [200, { ...sentry, account: [], credential: [{ ...sentry.credential[0], multiline: true }] }],
    [`POST ${base}/connectors/sentry/connections`]: [201, conn({})], [`POST ${base}/connections/k1/verify`]: [202, { id: "s1" }],
  });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open();
  fireEvent.click(await within(panel).findByRole("button", { name: /Sentry/ }));
  const key = await within(panel).findByLabelText("Token de la integración");
  fireEvent.change(key, { target: { value: "BEGIN\nabc\nEND\n" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Conectar" }));
  await vi.waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect((await requests.find((r) => r.method === "POST")!.clone().json()).credential).toEqual({ token: "BEGIN\nabc\nEND" });
});

it("keeps the form open with what was typed when the values are refused", async () => {
  stubApi({
    [`GET ${base}/connections`]: [200, []], ...routes,
    [`POST ${base}/connectors/sentry/connections`]: [422, { detail: { code: "connections.connector_values_invalid", fields: ["organization"] } }],
  });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open();
  fireEvent.click(await within(panel).findByRole("button", { name: /Sentry/ }));
  const slug = await within(panel).findByRole("textbox", { name: "Identificador de la organización" }) as HTMLInputElement;
  fireEvent.change(slug, { target: { value: "bad slug" } });
  fireEvent.change(within(panel).getByLabelText("Token de la integración"), { target: { value: KEY } });
  fireEvent.click(within(panel).getByRole("button", { name: "Conectar" }));
  expect((await within(panel).findByRole("alert")).textContent).toMatch(/formato que usa este servicio/);
  expect(slug.value).toBe("bad slug");
});

it("offers only the guided services where keys cannot be stored, and says so", async () => {
  stubApi({ [`GET ${base}/connections`]: [200, []], [`GET ${base}/connectors`]: [200, list(false)] });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open();
  expect(await within(panel).findByText("En este entorno aún no se pueden conectar servicios con una clave.")).toBeTruthy();
  expect(within(panel).getAllByRole("listitem")).toHaveLength(2);
});

it.each([
  ["pending_setup", ["Verificar Errores", "Cambiar la clave de Errores", "Desconectar Errores"]],
  ["verifying", ["Desconectar Errores"]],
  ["active", ["Escanear ahora Errores", "Cambiar la clave de Errores", "Desconectar Errores"]],
  ["revoked", ["Verificar Errores", "Cambiar la clave de Errores", "Desconectar Errores"]],
] as const)("in %s an application offers its own actions", async (status, actions) => {
  stubApi({ [`GET ${base}/connections`]: [200, [conn({ status })]], [`GET ${base}/scans`]: [200, { items: [], total: 0, limit: 1, offset: 0 }] });
  renderWithProviders(<ConnectionsView org={org()} />);
  const row = await screen.findByRole("row", { name: /Errores/ });
  expect(within(row).getByText("Sentry")).toBeTruthy();
  expect(within(row).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(actions);
});

it.each([
  ["scanning.tenant_mismatch", /La clave es de otra cuenta/],
  ["scanning.engine_failed", /no respondió como se esperaba/],
] as const)("says why a verification that ended in %s left it waiting", async (error_code, text) => {
  stubApi({ [`GET ${base}/connections`]: [200, [conn({})]], [`GET ${base}/scans`]: [200, { items: [{ error_code }], total: 1, limit: 1, offset: 0 }] });
  renderWithProviders(<ConnectionsView org={org()} />);
  expect(await screen.findByText(text)).toBeTruthy();
});

it("replaces the key of a verified account without asking again which account it is", async () => {
  const requests = stubApi({
    [`GET ${base}/connections`]: [200, [conn({ status: "active", tenant_id: "42" })]], ...routes,
    [`GET ${base}/connections/k1`]: [200, detail({ status: "active", tenant_id: "42" })],
    [`PUT ${base}/connections/k1/key`]: [200, conn({ tenant_id: "42" })],
  });
  renderWithProviders(<ConnectionsView org={org()} />);
  const panel = await open("Cambiar la clave de Errores");
  const token = await within(panel).findByLabelText("Token de la integración");
  expect(within(panel).queryByRole("textbox", { name: "Identificador de la organización" })).toBeNull();
  fireEvent.change(token, { target: { value: KEY } });
  fireEvent.click(within(panel).getByRole("button", { name: "Guardar clave" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "PUT")) throw new Error("no PUT"); });
  expect(await requests.find((r) => r.method === "PUT")!.clone().json()).toEqual({ account: { region: "de", organization: "contoso" }, credential: { token: KEY } });
});

it("lists what is read and what the last check found, and says to revoke the key", async () => {
  stubApi({
    [`GET ${base}/connections`]: [200, [conn({ status: "over_privileged", tenant_id: "42" })]], ...routes,
    [`GET ${base}/connections/k1`]: [200, detail({ status: "over_privileged" }, { missing: [], extra: ["org:write"], limits: [] })],
  });
  renderWithProviders(<ConnectionsView org={org()} />);
  const details = (await screen.findByText("Qué lee Atesta")).closest("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  expect(await screen.findByText("org:write")).toBeTruthy();
  expect(screen.getByText("La organización exige el segundo factor")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Desconectar Errores" }));
  expect(screen.getByText(/borra la clave. Revócala también en Sentry/)).toBeTruthy();
});

it("reads in English", async () => {
  stubApi({ [`GET ${base}/connections`]: [200, []], ...routes });
  renderWithProviders(<ConnectionsView org={org()} />, "en");
  const panel = await open("Add a connection");
  fireEvent.click(await within(panel).findByRole("button", { name: /Sentry.*Monitoring · 1 check/ }));
  expect(await within(panel).findByText("Create an internal integration.")).toBeTruthy();
  expect(within(panel).getByLabelText("Integration token")).toBeTruthy();
  expect(within(panel).getByText("The organization requires a second factor")).toBeTruthy();
});
