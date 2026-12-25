import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** Portal smoke (#487): the real operator API and Postgres, the fake staff pool, axe. */
test("signed out, the portal names itself and sends staff to their own pool", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("banner").getByText("Operations portal")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Operations portal" })).toBeVisible();
  await everyView(page, "sign-in");
  await page.getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/^http:\/\/localhost:9001\/oauth2\/authorize\?.*client_id=local-operator/);
});

test("an admin signs in, sees every section, and signs out", async ({ page }) => {
  await signIn(page, "admin@atesta.test");
  const nav = page.getByRole("navigation", { name: "Portal sections" });
  await expect(nav.getByRole("link")).toHaveText(["Organizations", "Messages", "Service status", "Erased organizations", "Team", "Operations log"]);
  await expect(page.getByRole("heading", { level: 1, name: "Organizations" })).toBeVisible();
  await everyView(page, "admin home");
  await page.getByRole("button", { name: "Account" }).click();
  await expect(page.getByText("Administration", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Sign out" }).click();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
});

test("support sees the organizations and the messages; an unknown staff account sees why it has no access", async ({ page }) => {
  await signIn(page, "support@atesta.test");
  await expect(page.getByRole("navigation", { name: "Portal sections" }).getByRole("link")).toHaveText(["Organizations", "Messages", "Service status"]);
  // Every API answer renews the session cookies, so one still on its way would sign support back
  // in after the cookies are cleared (issue 509). The list's rows mean the last one has arrived.
  await expect(page.getByRole("table").getByRole("row").nth(1)).toBeVisible();
  await page.context().clearCookies();
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).click();
  await page.locator("input[name=email]").fill("stranger@atesta.test");
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.getByRole("heading", { level: 1, name: "No access to the portal" })).toBeVisible();
  await everyView(page, "no access");
});

test("the site is in English; the policy CloudFront sends refuses framing and other origins", async ({ page }) => {
  const response = await page.goto("/");
  const csp = response!.headers()["content-security-policy"]!;
  expect(csp).toContain("frame-ancestors 'none'");
  expect(csp).toContain("connect-src 'self'");
  expect(csp).toMatch(/script-src 'self'(;|$)/);
  await expect(page.getByRole("banner").getByText("Operations portal")).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
});
