import { type ChildProcess, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { type AddressInfo, createServer, type Server } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";

// The browser tests' stand-in for CloudFront (packages/ui/scripts/serve.mjs).
let api: Server | undefined;
let web: ChildProcess | undefined;
let dir: string | undefined;
afterEach(() => { web?.kill(); api?.close(); if (dir) rmSync(dir, { recursive: true, force: true }); });

const listening = (server: Server) => new Promise<number>((done) => { server.listen(0, "127.0.0.1", () => { done((server.address() as AddressInfo).port); }); });

it("does not lose a request when the API ends an idle connection", async () => {
  // Answers the first request of a connection, and drops the connection when a second one arrives on it.
  api = createServer((socket) => {
    let asked = 0;
    socket.on("error", () => undefined);
    socket.on("data", () => { if (asked++ > 0) socket.resetAndDestroy(); else socket.write("HTTP/1.1 204 No Content\r\n\r\n"); });
  });
  const origin = `http://127.0.0.1:${await listening(api)}`;
  const free = createServer();
  const port = await listening(free);
  await new Promise((done) => { free.close(done); });
  dir = mkdtempSync(join(tmpdir(), "atesta-serve-"));
  mkdirSync(join(dir, "out"));
  writeFileSync(join(dir, "out/index.html"), "home");
  writeFileSync(join(dir, "csp-policy.json"), JSON.stringify({ policy: "default-src 'self'" }));
  web = spawn(process.execPath, [resolve("../../packages/ui/scripts/serve.mjs")], { cwd: dir, env: { ...process.env, PORT: String(port), API_ORIGIN: origin } });
  const at = `http://127.0.0.1:${port}`;
  await vi.waitFor(async () => { expect((await fetch(at)).status).toBe(200); }, { timeout: 5000 });
  expect((await fetch(`${at}/api/v1/me`)).status).toBe(204);
  expect((await fetch(`${at}/api/v1/me`, { method: "DELETE" })).status).toBe(204);
});
