import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import type { Answers, AuthorityReport } from "../../src/lib/api/authority-reports";
import { offer, report, set } from "../fixtures/authority-report";

async function expectSound(page: Page, where: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const width of [375, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
      await settled(page);
      const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${width} ${colorScheme}`).toEqual([]);
    }
  }
}

// The e2e database has no catalog, so the report is an invented one; the incident is real.
// test_authority_reports.py covers the API.
test("an incident's report is prepared, filled in and returned in the authority's workbook", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`report-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con incidente");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con incidente");
  const org = new URL(page.url()).searchParams.get("org")!;

  let held: AuthorityReport | null = null;
  const base = "**/api/v1/orgs/*/frameworks/synthetic/reports";
  await page.route("**/api/v1/orgs/*/authority-reports", (route) => route.fulfill({ json: { offers: [offer], records: held ? [held] : [] } }));
  await page.route(base, (route) => route.fulfill({ json: set }));
  await page.route(`${base}/records`, (route) => {
    const { incident_id } = route.request().postDataJSON() as { incident_id: string };
    held = { ...report, incident_id };
    return route.fulfill({ status: 201, json: held });
  });
  await page.route(`${base}/records/rep1`, (route) => {
    if (route.request().method() === "PUT") {
      const body = route.request().postDataJSON() as { version: number; answers: Answers };
      held = { ...held!, answers: body.answers, version: body.version + 1, missing: 0, missing_fields: [] };
    }
    return route.fulfill({ json: held });
  });
  await page.route(`${base}/records/rep1/workbook`, (route) => route.fulfill({ contentType: "application/octet-stream", body: "filled" }));

  await page.goto(`/app/incidents?org=${org}`);
  await page.getByRole("button", { name: "Record an incident" }).click();
  await page.getByLabel("Short description").fill("Caída del portal");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await page.getByRole("button", { name: "Prepare the report" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic report");
  await page.getByLabel("1.1 Type of report").selectOption({ label: "Final report" });
  await expectSound(page, "report");

  await page.getByLabel("1.2 Name").fill("Banco Sintético");
  await page.getByLabel("Attack").check();
  await page.getByRole("button", { name: /^Save/ }).last().click();
  await expect(page.getByText("Saved.").first()).toBeVisible();
  await page.getByLabel("Blank template").setInputFiles({ name: "Plantilla.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from("blank") });
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Fill in and download" }).click()]);
  expect(download.suggestedFilename()).toBe("Plantilla_first.xlsx");

  await page.reload();
  await expect(page.getByLabel("1.2 Name")).toHaveValue("Banco Sintético");
  await page.getByRole("link", { name: "Caída del portal" }).click();
  await expect(page.getByRole("link", { name: "Open the report" })).toBeVisible();
});
