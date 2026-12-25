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

test("an audit is planned, finds something, is concluded and asks for its corrective action, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`audits-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización auditada");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización auditada");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/audits?org=${org}`);
  await expect(page.getByText("No audits planned yet.")).toBeVisible();
  await page.getByRole("button", { name: "Plan an audit" }).click();
  await page.getByLabel("Audit name").fill("Control de accesos");
  await page.getByLabel("What is audited", { exact: true }).fill("Altas y bajas");
  await page.getByLabel("Planned date").fill("2099-01-15");
  await page.getByLabel("What it is audited against").fill("Política de accesos");
  await expectSound(page, "audits");
  await page.getByRole("button", { name: "Plan audit" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Control de accesos");

  await page.getByRole("button", { name: "Record a finding" }).click();
  await page.getByLabel("Kind").selectOption("major");
  await page.getByLabel("What was found").fill("Cuentas sin baja");
  await page.getByLabel("Evidence that supports it").fill("Tres cuentas de antiguos empleados.");
  await page.getByRole("button", { name: "Record finding" }).click();
  await expect(page.getByText("Tres cuentas de antiguos empleados.")).toBeVisible();
  await expectSound(page, "audit");

  await page.getByRole("button", { name: "Finish the audit" }).click();
  await page.getByLabel("Who audited").fill("Marta Ejemplo");
  await page.getByLabel("Why they are independent").fill("No administra los sistemas.");
  await page.getByLabel("Conclusion", { exact: true }).fill("Las bajas llegan tarde.");
  await page.getByRole("dialog").getByRole("button", { name: "Finish the audit" }).click();
  await expect(page.getByText(/^Finished on /)).toBeVisible();
  await expect(page.getByRole("button", { name: "Record a finding" })).toHaveCount(0);

  await page.getByRole("button", { name: "Open corrective action “Cuentas sin baja”" }).click();
  await expect(page.getByLabel("Framework where it is corrected")).toBeVisible(); // this stack has no catalog: audits.test.tsx and the API tests open the action
  await expectSound(page, "corrective action");

  await page.goto(`/app/audits?org=${org}`);
  await expect(page.getByText("1 nonconformity with no corrective action.")).toBeVisible();
});
