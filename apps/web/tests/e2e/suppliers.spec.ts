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

test("a supplier gets a contract and a review, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`suppliers-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con proveedores");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con proveedores");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByText("No suppliers recorded yet.")).toBeVisible();
  await page.getByRole("button", { name: "New supplier", exact: true }).click();
  await page.getByLabel("Supplier name").fill("Example Cloud");
  await page.getByLabel("Service it provides").fill("Correo y archivos");
  await page.getByLabel("Criticality").selectOption("critical");
  await page.getByLabel("It is a cloud service").check();
  await expectSound(page, "suppliers");
  await page.getByRole("button", { name: "Add supplier" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Example Cloud");
  await expect(page.getByText("Not reviewed", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Add a contract or certificate" }).click();
  await page.getByLabel("Document name").fill("Contract framework");
  await page.getByLabel("Incident notice").check();
  await page.getByRole("button", { name: "Add document" }).click();
  await expect(page.getByText("Clauses recorded: incident notice.")).toBeVisible();

  await page.getByRole("button", { name: "Record a review" }).click();
  await expectSound(page, "supplier review");
  await page.getByLabel("Outcome").selectOption("with_measures");
  await page.getByLabel("What happens if this supplier fails").fill("La plantilla se queda sin correo.");
  await page.getByLabel("Measures agreed").fill("Copia semanal fuera del proveedor.");
  await page.getByRole("button", { name: "Record the review" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByText(/^Review by /)).toBeVisible();
  await expectSound(page, "supplier");

  await page.getByRole("button", { name: "Edit the record" }).click();
  await page.getByLabel("Criticality").selectOption("important");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Changed: Criticality")).toBeVisible();

  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByText("Every supplier is reviewed and has no expired documents.")).toBeVisible();
  await expect(page.getByText("1 contract and 0 certificates in force")).toBeVisible();
});
