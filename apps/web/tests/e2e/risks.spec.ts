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

test("a risk above the limit gets a task and leaves the limit, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`risks-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con risks");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con risks");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByText("No risks recorded yet.")).toBeVisible();
  await page.getByRole("button", { name: "New risk" }).click();
  await page.getByLabel("Risk name").fill("The main customer stops paying");
  await page.getByRole("form", { name: "Record risk" }).getByLabel("Category").selectOption("financial");
  await page.getByRole("button", { name: "Record risk" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("The main customer stops paying");
  const risk = page.url();
  await page.goto(`/app/risks?org=${org}`);
  await page.getByRole("button", { name: "Set the limit" }).click();
  const limit = page.getByRole("form", { name: "Acceptable limit" });
  await limit.getByLabel("Financial").selectOption("M");
  await limit.getByLabel("Approved by").fill("Consejo");
  await limit.getByRole("button", { name: "Record the limit" }).click();
  await expect(page.getByText("Up to Appreciable")).toBeVisible();
  await page.goto(risk);
  await expect(page.getByText("Not evaluated", { exact: true })).toBeVisible();

  const evaluate = async (impact: string, likelihood: string) => {
    await page.getByRole("button", { name: /^(Evaluate the risk|Evaluate again)$/ }).click();
    const form = page.getByRole("form", { name: "Evaluation" });
    const before = form.getByRole("group", { name: /^Without controls/ });
    const after = form.getByRole("group", { name: /^With the current controls/ });
    await before.getByLabel("Impact").selectOption("MA");
    await before.getByLabel("Likelihood").selectOption("A");
    await after.getByLabel("Impact").selectOption(impact);
    await after.getByLabel("Likelihood").selectOption(likelihood);
    await form.getByLabel("Treatment").selectOption("mitigate");
    await form.getByLabel("Next review").fill(new Date(Date.now() + 200 * 864e5).toISOString().slice(0, 10));
    await form.getByRole("button", { name: "Record evaluation" }).click();
    await expect(form).toBeHidden();
  };
  await evaluate("A", "A");
  await expect(page.getByText("Above the limit")).toBeVisible();
  await page.getByRole("button", { name: "Add task" }).click();
  await page.getByLabel("What has to be done").fill("Pedir un aval");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(/1 task is still open/)).toBeVisible();
  await expectSound(page, "risk");
  await evaluate("B", "B");
  await expect(page.getByText("Within the limit")).toBeVisible();

  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByText("All risks are evaluated and their reviews are up to date.")).toBeVisible();
  await expect(page.getByRole("button", { name: "1 risk" })).toBeVisible();
  // On a phone the map keeps only the cell that holds the risk (#753); on a computer, the whole map.
  const cells = page.locator(".risk-matrix td");
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(cells.filter({ visible: true })).toHaveCount(1);
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(cells.filter({ visible: true })).toHaveCount(await cells.count());
  await expectSound(page, "risks");
});
