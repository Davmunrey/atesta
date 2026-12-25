import { expect, test } from "@playwright/test";
import { expectPolished, settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

test("an API token authenticates ingestion until it is revoked", async ({ page, request }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`tokens-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con integraciones");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con integraciones");
  await page.getByRole("button", { name: "Records", exact: true }).click();
  await page.getByRole("link", { name: "Integrations" }).first().click();
  await page.getByRole("button", { name: "New token" }).click();
  await page.getByLabel("Name").fill("GitHub Actions");
  await page.getByRole("button", { name: "Create the token" }).click();
  await expect(page.getByText("Choose at least one permission.")).toBeVisible(); // no scope by default
  await page.getByRole("dialog", { name: "New token" }).getByRole("checkbox", { name: "Record evidence" }).check();
  await page.getByRole("button", { name: "Create the token" }).click();
  const token = await page.getByLabel("API token").inputValue();
  expect(token).toMatch(/^atesta_[\w-]{40,}$/);
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `integrations ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `integrations ${width}`).toEqual([]);
  }

  const ingest = (bearer: string) => request.post("/api/v1/ingest/evidence", {
    headers: { Authorization: `Bearer ${bearer}` },
    data: { control: "ctl.not_in_this_catalog", title: "Restore test", statement: "Restore passed.", source: "e2e" },
  });
  const accepted = await ingest(token); // the token is accepted; this empty catalog has no such control
  expect((await accepted.json()).detail.code).toBe("evidence.control_not_found");
  expect((await ingest(`atesta_${"x".repeat(43)}`)).status()).toBe(401);

  await page.keyboard.press("Escape");
  await expect(page.getByLabel("API token")).toBeVisible(); // shown once: a stray key does not lose it
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Revoke the token GitHub Actions" }).click();
  await expect(page.getByText(/^Revoked on /)).toBeVisible();
  const revoked = await ingest(token);
  expect([revoked.status(), (await revoked.json()).detail.code]).toEqual([401, "identity.api_token_invalid"]);
});

test("an admin authorizes an agent with sign-in and revokes it", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`agents-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con agentes");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con agentes");
  await page.getByRole("button", { name: "Records", exact: true }).click();
  await page.getByRole("link", { name: "Integrations" }).first().click();
  await page.getByRole("button", { name: "Authorize an AI agent" }).click();
  const panel = page.getByRole("dialog", { name: "Authorize an AI agent" });
  const authorize = async () => {
    await panel.getByRole("button", { name: "Tick read-only" }).click();
    await panel.getByRole("button", { name: "Authorize the agent" }).click();
  };
  await expect(panel.getByLabel("Agent", { exact: true })).toHaveValue("e2e-agent");
  await authorize();
  await expect(panel.getByText("Agent authorized: Test agent.")).toBeVisible();
  await expect(page.getByText("Agent with sign-in")).toBeVisible();
  await authorize(); // one active authorization per person and agent
  await expect(panel.getByText(/You already have an active authorization/)).toBeVisible();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [375, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      await expectPolished(page, `agents ${width} ${colorScheme}`);
    }
  }
  await panel.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Revoke the authorization of Test agent" }).click();
  await expect(page.getByText(/^Revoked on /)).toBeVisible();
});

test("the polish check gives the same answer wherever the page is scrolled", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 900 });
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`scrolled-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con claves");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con claves");
  const org = new URL(page.url()).searchParams.get("org")!;
  await page.goto(`/app/processing-activity?org=${org}`);
  // A 24 px box, three quarters of it under the top bar: one scroll uncovers it (#656).
  const covered = await page.getByRole("checkbox").first().evaluate((box) => {
    const bar = document.querySelector(".topbar")!.getBoundingClientRect().height;
    const { top, height } = box.getBoundingClientRect();
    window.scrollTo({ top: window.scrollY + top + height * 0.75 - bar, behavior: "instant" });
    return { height: Math.round(height), under: bar - box.getBoundingClientRect().top };
  });
  expect(covered.height).toBe(24);
  expect(Math.abs(covered.under - 18), `${covered.under} px under the bar`).toBeLessThanOrEqual(1); // Safari scrolls by whole pixels
  await expectPolished(page, "activity 375, scrolled");
});
