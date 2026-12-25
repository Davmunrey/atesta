import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** Screens 2 and 3 (#488) against the seeded organizations (prepare_e2e_db.py --operator). */
test("staff find an organization by name, filter, page through the list and open it", async ({ page }) => {
  await signIn(page, "billing@atesta.test");
  const results = page.getByRole("region", { name: "Organizations found" });
  await expect(results.getByRole("row")).toHaveCount(51);
  await expect(page.getByRole("navigation", { name: "Pages" }).getByRole("status")).toHaveText("1–50 of 53");
  await everyView(page, "organization list");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page).toHaveURL(/\?page=2$/);
  await expect(results.getByRole("row")).toHaveCount(4);
  await page.getByLabel("Status").selectOption("suspended");
  await expect(results.getByRole("link")).toHaveText(["Clínica Norte S.L."]);
  await page.getByLabel("Status").selectOption("");
  await page.getByLabel("Name or identifier").fill("zzz");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No organization matches the search or the filters.")).toBeVisible();
  await everyView(page, "organization list empty");
  await page.getByRole("button", { name: "Clear the search and filters" }).click();
  await page.getByLabel("Name or identifier").fill("clínica");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await results.getByRole("link", { name: "Clínica Norte S.L." }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Clínica Norte S.L." })).toBeVisible();
  await expect(page.getByRole("region", { name: "Billing details" }).getByText("B12345678")).toBeVisible();
  await expect(page.getByRole("region", { name: "Overview" }).getByText("Payment pending")).toBeVisible();
  await everyView(page, "organization detail (billing)");
});

test("support reads the same organization without its tax ID, address or billing email", async ({ page }) => {
  await signIn(page, "support@atesta.test", "/?q=Cl%C3%ADnica");
  await page.getByRole("link", { name: "Clínica Norte S.L." }).click();
  const billing = page.getByRole("region", { name: "Billing details" });
  await expect(billing.getByText("Clínica Norte Sociedad Limitada")).toBeVisible();
  await expect(billing.getByText("B12345678")).toHaveCount(0);
  await expect(billing.getByText("Tax ID")).toHaveCount(0);
  await everyView(page, "organization detail (support)");
});
