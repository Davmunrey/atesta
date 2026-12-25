import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** "Messages" (#718) against the real operator API: support reads what a customer wrote and answers. */
test("support answers a customer's message", async ({ page }) => {
  await signIn(page, "support@atesta.test");
  await page.getByRole("navigation", { name: "Portal sections" }).getByRole("link", { name: "Messages" }).click();
  const row = page.getByRole("region", { name: "Conversations" }).getByRole("row", { name: /Clínica Norte/ });
  await expect(row.getByText("Waiting for an answer")).toBeVisible();
  await everyView(page, "messages");
  await row.getByRole("link").click();
  await expect(page.getByText("How do I export the dossier?")).toBeVisible();
  await everyView(page, "a conversation");
  await page.getByLabel("Your answer").fill("From the dossier page, with “Export”.");
  await page.getByRole("button", { name: "Send the answer" }).click();
  await expect(page.getByText("From the dossier page, with “Export”.")).toBeVisible();
  await expect(page.getByText("Answered")).toBeVisible();
});
