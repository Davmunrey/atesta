import { expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** "Service status" (#721) against the real operator API: support opens an incident and solves it. */
test("support publishes an incident, then solves it", async ({ page }) => {
  await signIn(page, "support@atesta.test");
  await page.getByRole("navigation", { name: "Portal sections" }).getByRole("link", { name: "Service status" }).click();
  const form = page.getByRole("region", { name: "Open an incident" });
  await form.getByLabel("Which part is affected").selectOption({ label: "Emails and notifications" });
  await form.getByLabel("What customers read").fill("Emails are late.");
  await everyView(page, "service status");
  await form.getByRole("button", { name: "Publish the incident" }).click();
  const incident = page.getByRole("region", { name: "Emails and notifications" });
  await expect(incident.getByText("Emails are late.")).toBeVisible();
  await everyView(page, "an open incident");
  await incident.getByLabel("Status").selectOption({ label: "Solved" });
  await incident.getByLabel("What customers read").fill("They are on time again.");
  await incident.getByRole("button", { name: "Publish the update" }).click();
  await expect(page.getByRole("region", { name: "Solved in the last 30 days" }).getByText("They are on time again.")).toBeVisible();
  await expect(incident).toHaveCount(0);
});
