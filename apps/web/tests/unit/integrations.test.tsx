// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { IntegrationsView } from "@/components/integrations-view";
import { SCOPES } from "@/lib/api/tokens";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary/api-tokens";
const TOKEN = "grulla_" + "k".repeat(43);
const row = (over: object) => ({
  id: "t1", name: "GitHub Actions", prefix: "atesta_kkkkk", scopes: ["evidence:write"], rate_limit_per_minute: 60, read_only: false, created_by_email: "ana@example.com",
  created_at: "2026-11-01T10:00:00Z", expires_at: "2099-01-30T10:00:00Z", last_used_at: null, revoked_at: null, stopped: false, ...over,
});

it("shows a new token once, with a curl example, and never lists it again", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, []], [200, [row({})]]],
    [`POST ${base}`]: [201, { ...row({}), token: TOKEN }],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "New token" }));
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "GitHub Actions" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Record evidence" }));
  fireEvent.click(screen.getByRole("button", { name: "Create the token" }));
  expect(await screen.findByDisplayValue(TOKEN)).toBeTruthy();
  expect((screen.getByLabelText("Example") as HTMLTextAreaElement).value).toContain(`Authorization: Bearer ${TOKEN}`);
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ name: "GitHub Actions", expires_in_days: 90, scopes: ["evidence:write"], rate_limit_per_minute: 60 });
  const table = await screen.findByRole("table");
  expect(within(table).queryByText(TOKEN)).toBeNull();
  expect(within(table).getByText("atesta_kkkkk…")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: "New token" }));
  expect(screen.queryByDisplayValue(TOKEN)).toBeNull(); // forgotten once closed
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("");
});

it("shows revoked and expired tokens, and revokes an active one", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [200, [
      row({}),
      row({ id: "t2", name: "Copias", revoked_at: "2026-11-10T10:00:00Z" }),
      row({ id: "t3", name: "Escáner", expires_at: "2026-11-02T10:00:00Z", last_used_at: "2026-11-01T12:00:00Z" }),
      row({ id: "t4", name: "Backup", stopped: true }),
    ]],
    [`DELETE ${base}/t1`]: [204, null],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("Revoked on 10 Nov 2026")).toBeTruthy();
  expect(screen.getByText("Expired on 2 Nov 2026")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Revoke the token/ })).toHaveLength(3);
  expect(screen.getByText("Stopped: its creator can no longer administer the organization")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Revoke the token GitHub Actions" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "DELETE")) throw new Error("no DELETE"); });
});

it("reads in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [row({})]] });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("Active until 30 Jan 2099")).toBeTruthy();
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
  fireEvent.click(await screen.findByRole("button", { name: "New token" }));
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Agent" } });
  for (const box of screen.getAllByRole("checkbox")) expect((box as HTMLInputElement).checked).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Create the token" }));
  expect(await screen.findByText("Choose at least one permission.")).toBeTruthy();
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Tick read-only" }));
  expect(screen.getByRole("group", { name: "Read" })).toBeTruthy();
  const write = within(screen.getByRole("group", { name: "Write" })).getAllByRole("checkbox") as HTMLInputElement[];
  expect(write.every((box) => !box.checked)).toBe(true);
  fireEvent.change(screen.getByLabelText("Request limit"), { target: { value: "30" } });
  fireEvent.click(screen.getByRole("button", { name: "Create the token" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST")) throw new Error("no POST"); });
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ name: "Agent", expires_in_days: 90, scopes: [...SCOPES.read], rate_limit_per_minute: 30 });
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
  expect(await screen.findByText("Read-only")).toBeTruthy();
  expect(screen.getByText(/Read compliance · Read incidents · 30 per minute/)).toBeTruthy();
  expect(requests.some((r) => r.url.endsWith("/usage"))).toBe(false);
  fireEvent.click(screen.getByText("Show the usage of GitHub Actions"));
  expect(await screen.findByText("2 requests in the last 24 hours")).toBeTruthy();
  expect(screen.getByText("GET /api/v1/frameworks")).toBeTruthy();
  const log = screen.getByText("GET /api/v1/frameworks").closest("ol")!;
  const [first, second] = within(log).getAllByRole("listitem").map((item) => item.textContent ?? "");
  expect(first).toContain("Read compliance");
  expect(second).toMatch(/GET \/api\/v1\/key · None$/);
});

it("names permissions in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [row({ scopes: ["evidence:write", "assessment:propose"] })]] });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText(/Record evidence · Propose self-assessments · 60 per minute/)).toBeTruthy();
});

const clients = "/api/v1/orgs/primary/agent-clients";
const grants = "/api/v1/orgs/primary/agent-grants";
const grant = row({ id: "g1", kind: "oauth", client_id: "client-1", name: "Synthetic Agent", prefix: "oauth_12345", scopes: ["compliance:read"], read_only: true });

it("offers to authorize an agent only when a client is approved", async () => {
  stubApi({ [`GET ${base}`]: [200, []], [`GET ${clients}`]: [200, []] });
  renderWithProviders(<IntegrationsView org={owner} />);
  expect(await screen.findByText("No tokens yet.")).toBeTruthy();
  expect(screen.queryByText(/[Aa]uthorize an agent/)).toBeNull();
});

it("authorizes an agent for the person signed in and lists it apart from keys", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, [row({})]], [200, [grant, row({})]]],
    [`GET ${clients}`]: [200, [{ client_id: "client-1", name: "Synthetic Agent" }]],
    [`POST ${grants}`]: [201, grant],
    [`DELETE ${base}/g1`]: [204, null],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Authorize an AI agent" }));
  const panel = within(await screen.findByRole("dialog", { name: "Authorize an AI agent" }));
  expect(panel.getByText(/for you alone.*stop being an admin/)).toBeTruthy();
  for (const box of panel.getAllByRole("checkbox")) expect((box as HTMLInputElement).checked).toBe(false);
  fireEvent.click(panel.getByRole("button", { name: "Authorize the agent" }));
  expect(await panel.findByText("Choose at least one permission.")).toBeTruthy();
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(panel.getByRole("checkbox", { name: /^Read the compliance status/ }));
  fireEvent.click(panel.getByRole("button", { name: "Authorize the agent" }));
  expect(await panel.findByText(/^Agent authorized/)).toBeTruthy();
  const post = requests.find((r) => r.method === "POST")!;
  expect(await post.clone().json()).toEqual({ client_id: "client-1", expires_in_days: 90, scopes: ["compliance:read"], rate_limit_per_minute: 60 });
  const line = (await screen.findByRole("button", { name: "Revoke the authorization of Synthetic Agent" })).closest("tr")!;
  expect(within(line).getByText("Agent with sign-in")).toBeTruthy();
  expect(within(line).getByText(/Authorized by ana@example.com/)).toBeTruthy();
  expect(screen.getAllByText("Agent with sign-in")).toHaveLength(1); // the key is not marked
  fireEvent.click(within(line).getByRole("button", { name: "Revoke the authorization of Synthetic Agent" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "DELETE" && r.url.endsWith("/g1"))) throw new Error("no DELETE"); });
});

it.each([
  ["es", 409, "identity.agent_grant_exists", /You already have an active authorization/],
  ["en", 409, "identity.agent_grant_exists", /You already have an active authorization/],
  ["es", 422, "identity.agent_client_unknown", /That agent is not on the list of approved agents/],
  ["en", 422, "identity.agent_client_unknown", /not on the list of approved agents/],
  ["es", 409, "identity.agent_oauth_off", /Connecting agents with sign-in is not available yet/],
  ["en", 409, "identity.agent_oauth_off", /not available yet/],
] as const)("explains a refused authorization (%s, %s %s)", async (locale, status, code, text) => {
  stubApi({
    [`GET ${base}`]: [200, []],
    [`GET ${clients}`]: [200, [{ client_id: "client-1", name: "Synthetic Agent" }]],
    [`POST ${grants}`]: [status, { detail: { code } }],
  });
  renderWithProviders(<IntegrationsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Authorize an AI agent" }));
  const panel = within(await screen.findByRole("dialog", { name: "Authorize an AI agent" }));
  fireEvent.click(panel.getAllByRole("checkbox")[0]!);
  fireEvent.click(panel.getByRole("button", { name: "Authorize the agent" }));
  expect(await panel.findByText(text)).toBeTruthy();
});
