import { expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

test("a person with two organizations sees them as a portfolio", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`portfolio-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  for (const name of ["Cliente Uno S.L.", "Cliente Dos S.L."]) {
    if (name === "Cliente Dos S.L.") await page.goto("/app/new");
    await page.getByLabel("Organization name").fill(name);
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  }
  // Issue 228: the table comes from one request, not two per organization.
  const calls: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname === "/api/v1/portfolio" || /\/(readiness|routines\/due)$/.test(pathname)) calls.push(pathname);
  });
  await page.goto("/app");
  await expect(page.getByRole("heading", { name: "Your organizations" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Portfolio summary" })).toContainText("2 organizations");
  const table = page.getByRole("table");
  await expect(table.getByRole("link", { name: "Cliente Uno S.L." })).toBeVisible();
  await expect(table.getByRole("link", { name: "Cliente Dos S.L." })).toBeVisible();
  await expect(table.getByText("Loading…")).toHaveCount(0);
  await expect(table.getByText("Not started")).toHaveCount(2); // read by the API, each in its own context
  expect(calls).toEqual(["/api/v1/portfolio"]);
  for (const [width, colorScheme] of [[375, "light"], [1280, "light"], [1280, "dark"]] as const) {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `portfolio ${width} ${colorScheme}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `portfolio ${width} ${colorScheme}`).toEqual([]);
  }
  await page.emulateMedia({ colorScheme: "light" });
  await table.getByRole("link", { name: "Cliente Dos S.L." }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Cliente Dos S.L.");
});

test("a consultancy makes a token for each client at once, and each opens only its own (#582)", async ({ page, playwright }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`tokens-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Cliente Uno S.L.");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Cliente Uno S.L.");
  const headers = { Origin: "https://localhost:3000" };
  expect((await page.request.post("/api/v1/orgs", { headers, data: { name: "Cliente Dos S.L." } })).ok()).toBe(true);
  await page.goto("/app");
  await page.getByRole("link", { name: "API tokens for your clients" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("API tokens for your clients");
  const look = async (where: string) => {
    for (const [width, colorScheme] of [[375, "dark"], [1280, "light"]] as const) {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
      await settled(page);
      expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
    }
  };
  await page.getByLabel("Name", { exact: true }).fill("Reports");
  await page.getByRole("button", { name: "Tick read-only" }).click();
  await page.getByRole("button", { name: "Select all" }).click();
  await look("form");
  await page.getByRole("button", { name: "Create 2 tokens, one per client" }).click();
  const list = page.getByRole("textbox", { name: "Tokens created" });
  await expect(list).toHaveValue(/grulla_.*\n.*grulla_/);
  await look("tokens");
  const made = (await list.inputValue()).split("\n").map((line) => line.split("\t") as [string, string]);
  const anyone = await playwright.request.newContext({ baseURL: "https://localhost:3000", ignoreHTTPSErrors: true });
  const { memberships } = (await (await page.request.get("/api/v1/me")).json()) as { memberships: { organization_id: string; organization_name: string }[] };
  expect(made.map(([client]) => client).sort()).toEqual(["Cliente Dos S.L.", "Cliente Uno S.L."]);
  for (const [client, token] of made) {
    expect((await anyone.get("/api/v1/key", { headers: { Authorization: `Bearer ${token}` } })).status()).toBe(200);
    const org = memberships.find((m) => m.organization_name === client)!.organization_id;
    const kept = (await (await page.request.get(`/api/v1/orgs/${org}/api-tokens`)).json()) as { prefix: string }[];
    expect(kept.map((k) => k.prefix)).toEqual([token.slice(0, 12)]); // its own, and no other client's
  }
  await anyone.dispose();
  // Back would lose them: it asks first, and stays if the person says so.
  page.once("dialog", (d) => void d.dismiss());
  await page.evaluate(() => history.back());
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("API tokens for your clients");
  await expect(list).toHaveValue(/grulla_/);
  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the list" }).click();
  expect((await saved).suggestedFilename()).toMatch(/^api-tokens-.*\.csv$/);
  await page.goBack(); // saved: one press leaves, without a question
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your organizations");
});
