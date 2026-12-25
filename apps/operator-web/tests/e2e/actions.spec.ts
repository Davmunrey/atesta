import { type Page, expect, test } from "@playwright/test";
import { everyView, signIn } from "./staff";

/** Screens 6 to 8 (#490): admin actions against the real operator API and its rules. */
const NAME = "Test organization 09";

async function open(page: Page, email: string) {
  await signIn(page, email, `/?q=${encodeURIComponent(NAME)}`);
  await page.getByRole("link", { name: NAME }).click();
  await expect(page.getByRole("heading", { level: 1, name: NAME })).toBeVisible();
}

async function act(page: Page, panel: string, action: string, { reason = "E2E test", name = false } = {}) {
  const region = page.getByRole("region", { name: panel });
  await region.getByRole("button", { name: action }).click();
  const form = region.getByRole("form", { name: action });
  await form.getByLabel("Internal reason").fill(reason);
  if (name) await form.getByLabel(`Type “${NAME}” to confirm`).fill(NAME);
  return form;
}

test("an admin suspends and reactivates, starts the closure and requests erasure; a second admin approves it", async ({ page }) => {
  await open(page, "admin@atesta.test");
  const suspend = await act(page, "Suspension", "Suspend the organization", { name: true });
  await suspend.getByLabel("Reason the organization will see").selectOption("contract_ended");
  await everyView(page, "suspend form");
  await suspend.getByRole("button", { name: "Suspend the organization" }).click();
  await expect(page.getByRole("region", { name: "Overview" }).getByText("Contract ended")).toBeVisible();
  await (await act(page, "Suspension", "Reactivate the organization")).getByRole("button", { name: "Reactivate the organization" }).click();
  await expect(page.getByRole("region", { name: "Suspension" }).getByRole("button", { name: "Suspend the organization" })).toBeVisible();

  await (await act(page, "Export and closure", "Ask the owners to export")).getByRole("button", { name: "Ask the owners to export" }).click();
  await expect(page.getByText("The owners have been emailed.")).toBeVisible();
  await (await act(page, "Export and closure", "Start the closure", { name: true })).getByRole("button", { name: "Start the closure" }).click();
  await expect(page.getByRole("region", { name: "Export and closure" }).getByText(/Grulla started the closure/)).toBeVisible();
  await (await act(page, "Erasure", "Request erasure", { name: true })).getByRole("button", { name: "Request erasure" }).click();
  const erasure = page.getByRole("region", { name: "Erasure" });
  await expect(erasure.getByText("Waiting for approval")).toBeVisible();
  await expect(erasure.getByText(/You requested it on/)).toBeVisible();
  await everyView(page, "erasure pending, requested by me");

  // The requester is refused (two admins exist), with the API's own message.
  await (await act(page, "Erasure", "Approve the erasure", { name: true })).getByRole("button", { name: "Approve the erasure" }).click();
  await expect(erasure.getByRole("alert")).toHaveText("Another admin must approve the erasure you requested.");

  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("link", { name: "Sign out" }).click();
  await open(page, "second-admin@atesta.test");
  await expect(erasure.getByText(/by another admin/)).toBeVisible();
  await (await act(page, "Erasure", "Approve the erasure", { name: true })).getByRole("button", { name: "Approve the erasure" }).click();
  await expect(erasure.getByText("Approved, waiting for the date")).toBeVisible();
  await everyView(page, "erasure approved");
});
