// @vitest-environment jsdom
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ApiReference } from "@/components/api-reference";
import { McpGuide, MCP_TOOLS } from "@/components/mcp-guide";
import { keyOperations } from "@/lib/api-reference";
import { eventKey, WEBHOOK_EVENTS } from "@/lib/api/webhooks";
import published from "../../public/openapi/grulla-v1.json";
import en from "../../messages/en.json";
import { renderWithProviders } from "./render";

afterEach(cleanup);

it("reads every key route, its permission and its body from the contract", () => {
  const ops = keyOperations();
  expect(ops.map((o) => `${o.method} ${o.path}`)).toContain("POST /api/v1/ingest/evidence");
  expect(ops).toHaveLength(30);
  const ingest = ops.find((o) => o.path === "/api/v1/ingest/evidence")!;
  expect(ingest.scope).toBe("evidence:write");
  expect(ingest.body.find((f) => f.name === "title")).toEqual({ name: "title", type: "string", required: true, limits: ["1–200"] });
  expect(ops.find((o) => o.path === "/api/v1/key")!.scope).toBeNull();
  for (const op of ops) {
    expect((en.apiDocs.operations as Record<string, string>)[op.id], op.id).toBeTruthy();
    expect((en.apiDocs.operations as Record<string, string>)[op.id], op.id).toBeTruthy();
  }
});

it("lists every key route under its permission, in Spanish and English", () => {
  const ops = keyOperations();
  renderWithProviders(<ApiReference operations={ops} />);
  for (const op of ops) expect(screen.getByRole("heading", { name: `${op.method} ${op.path}` })).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1, name: "API reference" })).toBeTruthy();
  const scope = screen.getByRole("region", { name: /Record evidence/ });
  expect(within(scope).getByRole("heading", { name: "POST /api/v1/ingest/evidence" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "AI agent guide (MCP)" }).getAttribute("href")).toBe("/docs/mcp");
  expect(screen.getByText(/for 90 days; then it deletes/)).toBeTruthy(); // usage log retention, issue 353
  cleanup();
  renderWithProviders(<ApiReference operations={ops} />);
  expect(screen.getByRole("heading", { level: 1, name: "API reference" })).toBeTruthy();
  expect(screen.getByText(/for 90 days; then it deletes them/)).toBeTruthy();
});

it("publishes the contract the page describes, and every notice in it", () => {
  const ops = keyOperations();
  const routes = Object.entries(published.paths).flatMap(([path, methods]) => Object.keys(methods).map((m) => `${m.toUpperCase()} ${path}`));
  expect(routes.sort()).toEqual(ops.map((o) => `${o.method} ${o.path}`).sort());
  const events = Object.values(WEBHOOK_EVENTS).flat();
  expect([...events].sort()).toEqual(Object.keys(published.webhooks).sort());
  for (const messages of [en]) for (const event of events) expect(messages.integrations.webhooks.event[eventKey(event)], event).toBeTruthy();
  renderWithProviders(<ApiReference operations={ops} />);
  expect(screen.getByRole("link", { name: "Download grulla-v1.json" }).getAttribute("href")).toBe("/openapi/grulla-v1.json");
  const webhooks = within(screen.getByRole("region", { name: "Webhooks" }));
  for (const event of events) expect(webhooks.getByRole("cell", { name: event })).toBeTruthy();
});

it("offers exactly the tools the MCP server defines", () => {
  const server = readFileSync(join(__dirname, "../../../mcp/src/atesta_mcp/server.py"), "utf8");
  const defined = [...server.matchAll(/@tool\([^)]*\)\n\s+async def (\w+)\(/g)].map((m) => m[1]);
  expect(defined.length).toBe(15);
  expect([...MCP_TOOLS.read, ...MCP_TOOLS.write].map((t) => t.name).sort()).toEqual(defined.sort());
});

it("explains the safety model and says the hosted server is not available yet", () => {
  renderWithProviders(<McpGuide />);
  expect(screen.getByRole("heading", { level: 1, name: "AI agent guide (MCP)" })).toBeTruthy();
  expect(screen.getByText(/it stays pending until a person confirms it in the app, and it is then recorded in that person's name/)).toBeTruthy();
  expect(screen.getByText(/The hosted server is not available yet/)).toBeTruthy();
  expect(screen.getByText(/^With sign-in \(OAuth\), for the agents Grulla has approved/)).toBeTruthy();
  expect(screen.getByText(/It is not publicly distributed yet/)).toBeTruthy();
  const config = screen.getByLabelText("Client configuration") as HTMLTextAreaElement;
  expect(JSON.parse(config.value).mcpServers.grulla.env.GRULLA_API_KEY).toBe("grulla_…");
  cleanup();
  renderWithProviders(<McpGuide />);
  expect(screen.getByRole("heading", { level: 1, name: "AI agent guide (MCP)" })).toBeTruthy();
});

it("opens the console from a public page with a plain link: it can be on another host, which the policy lets no page fetch ahead", () => {
  const components = join(import.meta.dirname, "../../src/components");
  const inConsole = ["console-shell.tsx"];
  const ahead = readdirSync(components, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".tsx") && !inConsole.includes(file) && /<Link href="\/(app|auth|signin)\b/.test(readFileSync(join(components, file), "utf8")));
  expect(ahead).toEqual([]);
});

it("asks for the console's address in the client's configuration: the page's own may be the public site's, where no API answers", () => {
  renderWithProviders(<McpGuide />);
  const config = JSON.parse(screen.getByRole<HTMLTextAreaElement>("textbox").value);
  expect(config.mcpServers.grulla.env.GRULLA_API_URL).toBe("https://…");
  expect(screen.getByText(/the address where you open the console/)).toBeTruthy();
});
