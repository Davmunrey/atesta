import { type Page, expect, test } from "@playwright/test";
import { axeFaults } from "./fixtures";
import { settled } from "@atesta/ui/e2e-polish";

/** A page that breaks, a slow or interrupted network, and a deleted account (launch-readiness and account-deletion specs). */
const email = (name: string) => `${name}-${Date.now()}@example.test`;

async function signUp(page: Page, address: string, organization?: string) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(address);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.getByRole("heading", { name: "Create your organization" })).toBeVisible();
  if (!organization) return;
  await page.getByLabel("Organization name").fill(organization);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.waitForURL(/\/app\/org\?org=/);
}
const open = (page: Page, path: string) => page.goto(`${path}?org=${new URL(page.url()).searchParams.get("org")}`);

test("a page that breaks keeps the menu, tells the team once and works again on retry", async ({ page }) => {
  await signUp(page, email("broken"), "Broken Page Ltd");
  const reports: unknown[] = [];
  page.on("request", (r) => { if (r.url().endsWith("/api/v1/page-faults")) reports.push(r.postDataJSON()); });
  const answered = page.waitForResponse((r) => r.url().endsWith("/api/v1/page-faults"));
  await page.route(/\/orgs\/[^/]+\/suppliers$/, (route) => route.fulfill({ json: { not: "a list" } }));
  await open(page, "/app/suppliers");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This page stopped working");
  await expect(page.getByRole("navigation", { name: "Organization sections" })).toBeVisible();
  expect((await answered).status()).toBe(204);
  expect(reports).toEqual([{ kind: "TypeError", route: "/app/suppliers" }]);
  await settled(page);
  expect(await axeFaults(page)).toEqual([]);

  await page.unroute(/\/orgs\/[^/]+\/suppliers$/);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Suppliers");
});

test("on a slow connection the console says that it is loading, then opens", async ({ page, context, browserName }) => {
  test.skip(browserName !== "chromium", "only Chromium can slow its network down");
  test.setTimeout(90_000);
  await signUp(page, email("slow"), "Slow Network Ltd");
  const devtools = await context.newCDPSession(page);
  await devtools.send("Network.enable");
  await devtools.send("Network.clearBrowserCache");
  // Lighthouse's "slow 4G": 150 ms of latency and 1.6 Mbit/s down, 750 kbit/s up.
  await devtools.send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: 1_600_000 / 8, uploadThroughput: 750_000 / 8 });
  await page.reload({ waitUntil: "commit" });
  await expect(page.getByRole("status").filter({ hasText: "Loading…" }).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.locator(".page-content")).toHaveAttribute("data-phase", "shown", { timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("a save during a cut says so, keeps what was typed and works when pressed again", async ({ page, context }) => {
  await signUp(page, email("cut"));
  await page.getByLabel("Organization name").fill("Cut Network Ltd");
  await context.setOffline(true);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Atesta could not be reached");
  await expect(page.getByLabel("Organization name")).toHaveValue("Cut Network Ltd");
  await context.setOffline(false);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.waitForURL(/\/app\/org\?org=/);
});

test("what is half typed survives a cut and a look at another window", async ({ page, context }) => {
  await signUp(page, email("typing"), "Half Typed Ltd");
  const org = new URL(page.url()).searchParams.get("org");
  await page.clock.install();
  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("button", { name: "New supplier", exact: true }).click();
  const name = page.getByLabel("Supplier name");
  await name.fill("Acme Cloud");
  await context.setOffline(true);
  await page.clock.fastForward(60_000); // what is on the page is now old enough to be asked for again
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await page.clock.runFor(10_000);
  await expect(name).toHaveValue("Acme Cloud");
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
  await context.setOffline(false);
});

test("a person leaves their organizations and deletes the account, and it no longer opens", async ({ page }) => {
  const address = email("goodbye");
  await signUp(page, address, "Goodbye Ltd");
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("link", { name: "Your account" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your account");
  await expect(page.getByRole("button", { name: "Delete account" })).toHaveCount(0); // its only owner
  await expect(page.getByText(/You belong to one organization/)).toBeVisible();
  await settled(page);
  expect(await axeFaults(page)).toEqual([]);

  await page.context().clearCookies();
  const alone = email("alone");
  await signUp(page, alone);
  await page.goto("/app/account");
  await page.getByRole("button", { name: "Delete account" }).click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("textbox").fill(alone);
  await settled(page);
  expect(await axeFaults(page)).toEqual([]);
  await panel.getByRole("button", { name: "Delete account" }).click();
  await page.waitForURL("/");
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(alone);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.locator("p[role=alert]")).toContainText("This account is being deleted");
  await expect(page.getByRole("link", { name: "Sign out" })).toBeVisible();
});
