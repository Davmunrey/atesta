import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

test("a service is recorded, approved, tested and asks for approval again when its plan changes, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`continuity-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización continua");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización continua");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/continuity?org=${org}`);
  await expect(page.getByText("No services recorded yet.")).toBeVisible();
  await page.getByRole("button", { name: "Record a service" }).click();
  await page.getByLabel("Service", { exact: true }).fill("Tienda en línea");
  await page.getByLabel("What it is for").fill("Vender a clientes");
  for (const [label, value] of [["After 4 hours", "low"], ["After 1 day", "moderate"], ["After 3 days", "severe"], ["After 1 week", "severe"]] as const) await page.getByLabel(label).selectOption(value);
  await page.getByLabel("Longest tolerable interruption", { exact: true }).fill("24");
  await page.getByLabel("Recovery time objective", { exact: true }).fill("8");
  await page.getByLabel("Maximum data loss", { exact: true }).fill("2");
  await page.getByLabel("What to do if it stops").fill("Restaurar la copia en el servidor alternativo.");
  await page.getByLabel("Who leads the plan").fill("Marta Ejemplo");
  await expectSound(page, "continuity");
  await page.getByRole("button", { name: "Record service" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Tienda en línea");

  await page.getByLabel("Who approves it").fill("Management");
  await page.getByRole("button", { name: "Record approval" }).click();
  await expect(page.getByText(/^Approved by Management/)).toBeVisible();

  await page.getByRole("button", { name: "Record a test" }).click();
  await page.getByLabel("Kind of test").selectOption("restore");
  await page.getByLabel("Outcome").selectOption("with_problems");
  await page.getByLabel("Recovery time measured", { exact: true }).fill("10");
  await page.getByLabel("Data loss measured", { exact: true }).fill("1");
  await page.getByLabel("What was tested").fill("Restauración de la copia del lunes.");
  await page.getByLabel("What has to improve").fill("Automatizar el arranque.");
  await page.getByRole("button", { name: "Record test" }).click();
  await expect(page.getByText("Beyond the objective")).toBeVisible();
  await expect(page.getByText("Within the objective")).toBeVisible();
  await expectSound(page, "service");

  await page.getByRole("button", { name: "Change" }).click();
  await page.getByLabel("What to do if it stops").fill("Otro plan.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("The analysis or the plan has changed since the last approval.")).toBeVisible();
  await page.goto(`/app/continuity?org=${org}`);
  await expect(page.getByText("1 service not approved and 1 service with problems in its last test.")).toBeVisible();
});
