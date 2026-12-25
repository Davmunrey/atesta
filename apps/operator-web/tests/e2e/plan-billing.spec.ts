import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** Screens 4 and 5 (#489): the real operator API checks the plan and the billing formats. */
test("billing staff change a plan and correct billing details the API refused", async ({ page }) => {
  await signIn(page, "billing@atesta.test", "/?q=Test%20organization%2007");
  await page.getByRole("link", { name: "Test organization 07" }).click();
  await page.getByRole("link", { name: "Change the plan" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Change the plan" })).toBeVisible();
  await page.getByLabel("Plan", { exact: true }).selectOption("starter");
  const preview = page.getByRole("region", { name: "What changes" });
  await expect(preview.getByText("no limit → 1 connection")).toBeVisible();
  await expect(preview.getByText("ENS · RD 311/2022 (down to BÁSICA only)")).toBeVisible();
  await expect(preview.getByText("NIS2", { exact: true })).toBeVisible();
  await page.getByLabel("Trust center").check();
  await page.getByLabel("Internal reason").fill("Contract signed on 25 November");
  await everyView(page, "plan editor");
  await page.getByRole("button", { name: "Save the plan" }).click();
  const plan = page.getByRole("region", { name: "Plan" });
  await expect(plan.getByText("Starter", { exact: true })).toBeVisible();
  await expect(plan.getByText("Trust center")).toBeVisible();

  await page.getByRole("region", { name: "Billing details" }).getByRole("link", { name: "Edit" }).click();
  await page.getByLabel("Legal name").fill("Organization de Prueba Siete S.L.");
  await page.getByLabel("Tax ID").fill("123");
  await page.getByLabel("Address", { exact: true }).fill("Calle Real 7");
  await page.getByLabel("Postal code").fill("45001");
  await page.getByLabel("City").fill("Toledo");
  await page.getByLabel("Province or region").fill("Toledo");
  await page.getByLabel("Country").fill("es");
  await page.getByLabel("Billing email").fill("facturas@prueba7.example");
  await page.getByLabel("Internal reason").fill("New billing details");
  await page.getByRole("button", { name: "Save the billing details" }).click();
  await expect(page.getByLabel("Tax ID")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByLabel("Tax ID")).toBeFocused();
  await everyView(page, "billing form with a refused field");
  await page.getByLabel("Tax ID").fill("B-8765432-1");
  await page.getByRole("button", { name: "Save the billing details" }).click();
  const billing = page.getByRole("region", { name: "Billing details" });
  await expect(billing.getByText("Complete")).toBeVisible();
  await expect(billing.getByText("Calle Real 7, 45001, Toledo, Toledo, ES")).toBeVisible();
});

test("support has no plan or billing actions", async ({ page }) => {
  await signIn(page, "support@atesta.test", "/?q=Cl%C3%ADnica");
  await page.getByRole("link", { name: "Clínica Norte S.L." }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Clínica Norte S.L." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Change the plan" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Edit" })).toHaveCount(0);
});
