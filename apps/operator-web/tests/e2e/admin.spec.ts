import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** Screens 9 to 11 (#491) against the real operator API: team, operations log, erased organizations. */
test("an admin changes a role with a reason, then finds it in the operations log", async ({ page }) => {
  await signIn(page, "admin@atesta.test");
  await page.getByRole("navigation", { name: "Portal sections" }).getByRole("link", { name: "Team" }).click();
  const team = page.getByRole("region", { name: "Team members" });
  await expect(team.getByRole("row", { name: /admin@atesta.test/ }).getByText("You")).toBeVisible();
  await expect(team.getByRole("row", { name: /former@atesta.test/ }).getByText("Disabled")).toBeVisible();
  await everyView(page, "team");
  await team.getByRole("row", { name: /rotating@atesta.test/ }).getByRole("button", { name: "Manage" }).click();
  await page.getByRole("button", { name: "Change rotating@atesta.test's role" }).click();
  const form = page.getByRole("form", { name: "Change rotating@atesta.test's role" });
  await form.getByLabel("New role").selectOption("billing");
  await form.getByLabel("Internal reason").fill("Covers billing this week");
  await everyView(page, "team, changing a role");
  await form.getByRole("button", { name: "Change the role" }).click();
  await expect(team.getByRole("row", { name: /rotating@atesta.test/ }).getByRole("cell", { name: "Billing" })).toBeVisible();

  await page.getByRole("link", { name: "Operations log" }).click();
  await page.getByLabel("Action").selectOption("staff.role_changed");
  const log = page.getByRole("region", { name: "Operations" });
  const row = log.getByRole("row", { name: /Changed a team member's role/ }).first();
  await expect(row.getByText("Covers billing this week")).toBeVisible();
  await expect(row.getByText("admin@atesta.test")).toBeVisible();
  await everyView(page, "operations log");

  await page.getByRole("link", { name: "Erased organizations" }).click();
  const receipts = page.getByRole("region", { name: "Erasure receipts" });
  await expect(receipts.getByRole("row")).toHaveCount(2);
  await expect(receipts.getByText("4", { exact: true })).toBeVisible();
  await everyView(page, "erased organizations");
});
