import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import fixture from "../fixtures/verifiable-copy.json" with { type: "json" };
import { axeFaults, dossier } from "./fixtures";

// A dossier leaves the console and someone with no account checks it (verifiable-dossier spec, #726).
// This database records no catalog, so the copy is the committed one; the verify flows issue a real one.
async function expectSound(page: Page, where: string, themes: readonly ("light" | "dark")[] = ["light"]) {
  for (const width of [375, 1280]) for (const colorScheme of themes) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width} ${colorScheme}`).toEqual([]);
  }
}

test("a copy is issued, then checked by someone with no account, and a changed one is caught", async ({ page, browser }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`copies-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización de la copia");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de la copia");
  const org = new URL(page.url()).searchParams.get("org")!;
  const issued: object[] = [];
  const summary = { issued_at: "2026-12-25T09:30:00Z", contents: "complete", sha256: "ab".repeat(32) };
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/dossier", (route) => route.fulfill({ json: dossier }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/dossier/copies", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { available: true, copies: issued } });
    issued.push(summary);
    return route.fulfill({ status: 201, json: { ...summary, file: fixture.complete } });
  });
  await page.goto(`/app/dossier?org=${org}&framework=synthetic_alpha`);
  await page.getByRole("button", { name: "Copia verificable" }).click();
  await expect(page.getByText("Ninguna todavía.")).toBeVisible();
  await expectSound(page, "choose", ["light", "dark"]);
  await page.getByRole("radio", { name: /Dossier completo/ }).check();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Crear y descargar" }).click()]);
  expect(download.suggestedFilename()).toBe("dossier-verificable-synthetic-framework-organizacion-de-la-copia-2026-12-25.json");
  await expect(page.getByRole("group", { name: /Copia descargada/ })).toBeFocused();
  await expect(page.locator(".copies-issued li")).toHaveCount(1);
  await expectSound(page, "ready", ["light", "dark"]);
  const file = readFileSync(await download.path(), "utf8");

  const reader = await (await browser.newContext({ ignoreHTTPSErrors: true, locale: "es-ES" })).newPage();
  const sent: string[] = [];
  reader.on("request", (r) => { if (!["GET", "HEAD"].includes(r.method()) || r.postData() || r.url().includes("/api/")) sent.push(`${r.method()} ${new URL(r.url()).pathname} ${r.postData() ?? ""}`.trim()); });
  await reader.route("**/api/v1/dossier-copy-keys", (route) => route.fulfill({ json: { keys: fixture.keys } }));
  await reader.goto("/verificar");
  const check = (name: string, content: string) => reader.locator("input[type=file]").first().setInputFiles({ name, mimeType: "application/json", buffer: Buffer.from(content) });
  await check("copia.json", file);
  await expect(reader.getByText("Auténtica", { exact: true })).toBeVisible();
  await expect(reader.getByText("Organización de prueba S.L.").first()).toBeVisible();
  await expect(reader.getByRole("heading", { name: "Resumen para dirección" })).toBeVisible();
  await expectSound(reader, "authentic");
  await reader.locator("input[type=file]").nth(1).setInputFiles({ name: "otro-nombre.pdf", mimeType: "application/pdf", buffer: Buffer.from(fixture.document) });
  await expect(reader.getByText("Es el mismo documento")).toBeVisible();
  await reader.locator("input[type=file]").nth(1).setInputFiles({ name: "acta.pdf", mimeType: "application/pdf", buffer: Buffer.from("other") });
  await expect(reader.getByText("No está en esta copia")).toBeVisible();

  const copy = JSON.parse(file) as { payload: string };
  const payload = Buffer.from(copy.payload, "base64url").toString().replace("Organización de prueba", "Organización probada");
  await check("cambiada.json", JSON.stringify({ ...copy, payload: Buffer.from(payload).toString("base64url") }));
  await expect(reader.getByText("Este archivo no es el que emitió Atesta.")).toBeVisible();
  await expect(reader.getByText("Contenido firmado")).toHaveCount(0);
  await expectSound(reader, "changed");
  expect(new Set(sent)).toEqual(new Set(["GET /api/v1/dossier-copy-keys"]));
  await reader.context().close();
});
