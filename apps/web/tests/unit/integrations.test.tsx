// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { IntegrationsView } from "@/components/integrations-view";
import { SCOPES } from "@/lib/api/tokens";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary/api-tokens";
const TOKEN = "atesta_" + "k".repeat(43);
const row = (over: object) => ({
  id: "t1", name: "GitHub Actions", prefix: "atesta_kkkkk", scopes: ["evidence:write"], rate_limit_per_minute: 60, read_only: false, created_by_email: "ana@example.com",
  created_at: "2026-11-01T10:00:00Z", expires_at: "2099-01-30T10:00:00Z", last_used_at: null, revoked_at: null, ...over,
});

it("shows a new token once, with a curl example, and never lists it again", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, []], [200, [row({})]]],
    [`POST ${base}`]: [201, { ...row({}), token: TOKEN }],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Nuevo token" }));
  fireEvent.change(await screen.findByLabelText("Nombre"), { target: { value: "GitHub Actions" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Registrar evidencias" }));
  fireEvent.click(screen.getByRole("button", { name: "Crear el token" }));
  expect(await screen.findByDisplayValue(TOKEN)).toBeTruthy();
  expect((screen.getByLabelText("Ejemplo de uso") as HTMLTextAreaElement).value).toContain(`Authorization: Bearer ${TOKEN}`);
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ name: "GitHub Actions", expires_in_days: 90, scopes: ["evidence:write"], rate_limit_per_minute: 60 });
  const table = await screen.findByRole("table");
  expect(within(table).queryByText(TOKEN)).toBeNull();
  expect(within(table).getByText("atesta_kkkkk…")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Cerrar" }));
  fireEvent.click(screen.getByRole("button", { name: "Nuevo token" }));
  expect(screen.queryByDisplayValue(TOKEN)).toBeNull(); // forgotten once closed
  expect((screen.getByLabelText("Nombre") as HTMLInputElement).value).toBe("");
});

it("shows revoked and expired tokens, and revokes an active one", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [200, [
      row({}),
      row({ id: "t2", name: "Copias", revoked_at: "2026-11-10T10:00:00Z" }),
      row({ id: "t3", name: "Escáner", expires_at: "2026-11-02T10:00:00Z", last_used_at: "2026-11-01T12:00:00Z" }),
    ]],
    [`DELETE ${base}/t1`]: [204, null],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("Revocado el 10 nov 2026")).toBeTruthy();
  expect(screen.getByText("Caducó el 2 nov 2026")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Revocar el token/ })).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Revocar el token GitHub Actions" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "DELETE")) throw new Error("no DELETE"); });
});

it("reads in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [row({})]] });
  renderWithProviders(<IntegrationsView org={owner} />, "en");
  expect(await screen.findByText("Active until Jan 30, 2099")).toBeTruthy();
  // Only in the token's row: the last use is not a headline figure (console-unification spec).
  expect(screen.getAllByText("Never")).toHaveLength(1);
  expect(screen.getByText("At least one token is active.")).toBeTruthy();
});

it("asks for at least one permission and offers a read-only preset", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [200, []],
    [`POST ${base}`]: [201, { ...row({ scopes: ["compliance:read", "incidents:read"], read_only: true, rate_limit_per_minute: 30 }), token: TOKEN }],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Nuevo token" }));
  fireEvent.change(await screen.findByLabelText("Nombre"), { target: { value: "Agente" } });
  for (const box of screen.getAllByRole("checkbox")) expect((box as HTMLInputElement).checked).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Crear el token" }));
  expect(await screen.findByText("Elige al menos un permiso.")).toBeTruthy();
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Marcar solo lectura" }));
  expect(screen.getByRole("group", { name: "Leer" })).toBeTruthy();
  const write = within(screen.getByRole("group", { name: "Escribir" })).getAllByRole("checkbox") as HTMLInputElement[];
  expect(write.every((box) => !box.checked)).toBe(true);
  fireEvent.change(screen.getByLabelText("Límite de peticiones"), { target: { value: "30" } });
  fireEvent.click(screen.getByRole("button", { name: "Crear el token" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST")) throw new Error("no POST"); });
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ name: "Agente", expires_in_days: 90, scopes: [...SCOPES.read], rate_limit_per_minute: 30 });
});

it("lists each token's permissions and limit, and shows its usage on demand", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [200, [row({ scopes: ["compliance:read", "incidents:read"], read_only: true, rate_limit_per_minute: 30 })]],
    [`GET ${base}/t1/usage`]: [200, { last_24h: 2, recent: [
      { at: "2026-11-20T10:00:00Z", method: "GET", route: "/api/v1/frameworks", scope: "compliance:read" },
      { at: "2026-11-20T09:00:00Z", method: "GET", route: "/api/v1/key", scope: null },
    ] }],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("Solo lectura")).toBeTruthy();
  expect(screen.getByText(/Leer el cumplimiento · Leer los incidentes · 30 por minuto/)).toBeTruthy();
  expect(requests.some((r) => r.url.endsWith("/usage"))).toBe(false);
  fireEvent.click(screen.getByText("Ver el uso de GitHub Actions"));
  expect(await screen.findByText("2 peticiones en las últimas 24 horas")).toBeTruthy();
  expect(screen.getByText("GET /api/v1/frameworks")).toBeTruthy();
  const log = screen.getByText("GET /api/v1/frameworks").closest("ol")!;
  const [first, second] = within(log).getAllByRole("listitem").map((item) => item.textContent ?? "");
  expect(first).toContain("Leer el cumplimiento");
  expect(second).toMatch(/GET \/api\/v1\/key · Ninguno$/);
});

it("names permissions in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [row({ scopes: ["evidence:write", "assessment:propose"] })]] });
  renderWithProviders(<IntegrationsView org={owner} />, "en");
  expect(await screen.findByText(/Record evidence · Propose self-assessments · 60 per minute/)).toBeTruthy();
});

const clients = "/api/v1/orgs/primary/agent-clients";
const grants = "/api/v1/orgs/primary/agent-grants";
const grant = row({ id: "g1", kind: "oauth", client_id: "client-1", name: "Synthetic Agent", prefix: "oauth_12345", scopes: ["compliance:read"], read_only: true });

it("offers to authorize an agent only when a client is approved", async () => {
  stubApi({ [`GET ${base}`]: [200, []], [`GET ${clients}`]: [200, []] });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("Aún no hay tokens.")).toBeTruthy();
  expect(screen.queryByText(/[Aa]utorizar un agente/)).toBeNull();
});

it("authorizes an agent for the person signed in and lists it apart from keys", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, [row({})]], [200, [grant, row({})]]],
    [`GET ${clients}`]: [200, [{ client_id: "client-1", name: "Synthetic Agent" }]],
    [`POST ${grants}`]: [201, grant],
    [`DELETE ${base}/g1`]: [204, null],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Autorizar un agente de IA" }));
  const panel = within(await screen.findByRole("dialog", { name: "Autorizar un agente de IA" }));
  expect(panel.getByText(/solo para ti.*dejas de ser administrador/)).toBeTruthy();
  for (const box of panel.getAllByRole("checkbox")) expect((box as HTMLInputElement).checked).toBe(false);
  fireEvent.click(panel.getByRole("button", { name: "Autorizar el agente" }));
  expect(await panel.findByText("Elige al menos un permiso.")).toBeTruthy();
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(panel.getByRole("checkbox", { name: /^Leer el estado del cumplimiento/ }));
  fireEvent.click(panel.getByRole("button", { name: "Autorizar el agente" }));
  expect(await panel.findByText(/^Agente autorizado/)).toBeTruthy();
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ client_id: "client-1", expires_in_days: 90, scopes: ["compliance:read"], rate_limit_per_minute: 60 });
  const line = (await screen.findByRole("button", { name: "Revocar la autorización de Synthetic Agent" })).closest("tr")!;
  expect(within(line).getByText("Agente con inicio de sesión")).toBeTruthy();
  expect(within(line).getByText(/Autorizado por ana@example.com/)).toBeTruthy();
  expect(screen.getAllByText("Agente con inicio de sesión")).toHaveLength(1); // the key is not marked
  fireEvent.click(within(line).getByRole("button", { name: "Revocar la autorización de Synthetic Agent" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "DELETE" && r.url.endsWith("/g1"))) throw new Error("no DELETE"); });
});

it.each([
  ["es", 409, "identity.agent_grant_exists", /Ya tienes una autorización activa/],
  ["en", 409, "identity.agent_grant_exists", /You already have an active authorization/],
  ["es", 422, "identity.agent_client_unknown", /no está en la lista de agentes aprobados/],
  ["en", 422, "identity.agent_client_unknown", /not on the list of approved agents/],
  ["es", 409, "identity.agent_oauth_off", /todavía no está disponible/],
  ["en", 409, "identity.agent_oauth_off", /not available yet/],
] as const)("explains a refused authorization (%s, %s %s)", async (locale, status, code, text) => {
  stubApi({
    [`GET ${base}`]: [200, []],
    [`GET ${clients}`]: [200, [{ client_id: "client-1", name: "Synthetic Agent" }]],
    [`POST ${grants}`]: [status, { detail: { code } }],
  });
  renderWithProviders(<IntegrationsView org={owner} />, locale);
  fireEvent.click(await screen.findByRole("button", { name: locale === "es" ? "Autorizar un agente de IA" : "Authorize an AI agent" }));
  const panel = within(await screen.findByRole("dialog", { name: locale === "es" ? "Autorizar un agente de IA" : "Authorize an AI agent" }));
  fireEvent.click(panel.getAllByRole("checkbox")[0]!);
  fireEvent.click(panel.getByRole("button", { name: locale === "es" ? "Autorizar el agente" : "Authorize the agent" }));
  expect(await panel.findByText(text)).toBeTruthy();
});
