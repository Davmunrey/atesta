import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
    const names = await new AxeBuilder({ page }).withRules(["landmark-unique"]).analyze();
    expect(names.violations.map((v) => v.id), `${where} ${width}`).toEqual([]);
  }
}

/** A new organization with its owner signed in, and today's date in Spain. */
async function organization(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`governance-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización gobernada");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización gobernada");
  const org = new URL(page.url()).searchParams.get("org")!;
  return { org, today: new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(new Date()) };
}

// Two tests: Firefox needs over the minute a test has for all the accessibility checks together.
test("an objective is set and measured, through the real API", async ({ page }) => {
  const { org } = await organization(page);
  await page.goto(`/app/governance?org=${org}`);
  await expect(page.getByText("No objectives yet.")).toBeVisible();
  await page.getByRole("button", { name: "Set an objective" }).click();
  await page.getByLabel("What you want to achieve").fill("Contain incidents sooner");
  await page.getByLabel("Indicator").fill("Horas hasta contener");
  await page.getByLabel("The target is").selectOption("at_most");
  await page.getByLabel("Target", { exact: true }).fill("8");
  await page.getByLabel("Unit").fill("hours");
  await page.getByLabel("Date").fill("2099-06-30");
  await expectSound(page, "governance");
  await page.getByRole("button", { name: "Save objective" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Contain incidents sooner");
  await page.getByRole("button", { name: "Record value" }).click();
  await page.getByLabel("Value (hours)").fill("6.5");
  await page.getByRole("button", { name: "Record value" }).click();
  await expect(page.getByText("On target")).toBeVisible();
  await expectSound(page, "objective");
});

test("a management review is held and approved, and reaches the report, through the real API", async ({ page }) => {
  const { org, today } = await organization(page);
  const post = async (path: string, data: object) => {
    const response = await page.request.post(`/api/v1/orgs/${org}${path}`, { data, headers: { Origin: "https://localhost:3000" } });
    expect(response.status(), path).toBe(201);
    return response.json();
  };
  const objective = await post("/objectives", {
    title: "Contain incidents sooner", indicator: "Horas hasta contener", unit: "hours", direction: "at_most", target: 8, due_on: "2099-06-30",
  });
  await post(`/objectives/${objective.id}/measurements`, { value: 6.5, measured_on: today });
  await page.goto(`/app/governance?org=${org}`);
  await page.getByRole("button", { name: "Prepare a management review" }).click();
  await page.getByLabel("Date").fill(today);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Management review \d{4}$/);
  await expect(page.getByText("6.5 hours")).toBeVisible(); // the figures come from the records
  await expect(page.getByText("First write the attendees and what was discussed.")).toBeVisible();
  await page.getByRole("button", { name: "Write the minutes" }).click();
  await page.getByLabel("Attendees").fill("Marta Ejemplo\nLuis Ejemplo");
  await page.getByLabel("What was discussed").fill("Se revisan las cifras.");
  await expectSound(page, "minutes form");
  await page.getByRole("button", { name: "Save minutes" }).click();
  await expect(page.getByRole("button", { name: "Edit the minutes" })).toBeVisible(); // saved: its form closes and what is below moves up
  await page.getByRole("button", { name: "Record decision" }).click();
  await page.getByLabel("Decision", { exact: true }).fill("Contratar una prueba de restauración");
  await page.getByRole("button", { name: "Record decision" }).click();
  await expect(page.getByRole("button", { name: "Open corrective action “Contratar una prueba de restauración”" })).toBeVisible();
  await page.getByLabel("Who approves it").fill("Marta Ejemplo");
  await page.getByRole("button", { name: "Approve the minutes" }).click();
  await expect(page.getByText(/^Approved on /)).toBeVisible();
  await expect(page.getByText(/Figures fixed when the minutes were approved/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Edit the minutes" })).toHaveCount(0);
  await expectSound(page, "approved review");

  await page.goto(`/app/report?org=${org}`);
  await expect(page.getByText("Minutes approved")).toBeVisible();
  await expect(page.getByText("6.5 hours")).toBeVisible();
  await expectSound(page, "report");
});
