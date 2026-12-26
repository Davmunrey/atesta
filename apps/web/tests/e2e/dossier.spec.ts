import { expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults, dossier } from "./fixtures";

test("the auditor dossier reads well on a phone and a laptop", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`dossier-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización del dossier");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización del dossier");
  const org = new URL(page.url()).searchParams.get("org")!;
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/dossier?*", (route) => route.fulfill({ json: dossier }));
  await page.goto(`/app/dossier?org=${org}&framework=synthetic_alpha`);
  await expect(page.getByRole("heading", { name: "Management summary" })).toBeVisible();
  await expect(page.getByText("1 policy not approved")).toBeVisible();
  for (const [width, colorScheme] of [[375, "light"], [1280, "light"], [1280, "dark"]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `dossier ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `dossier ${width}`).toEqual([]);
  }
  for (const format of ["docx", "xlsx", "md", "csv"]) {
    await page.getByLabel("Format", { exact: true }).selectOption(format);
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download", exact: true }).click()]);
    expect(file.suggestedFilename()).toBe(`auditor-dossier-synthetic-framework-organizacion-del-dossier-2026-11-23.${format}`);
  }
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".sidenav")).toBeHidden();
  await expect(page.getByRole("button", { name: "Print or save as PDF" })).toBeHidden();
});
