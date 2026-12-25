import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { overview } from "../fixtures/overview";
import { settled } from "@atesta/ui/e2e-polish";

/** The guided start (guided-start spec): the real questions of catalog/start.yaml, keyboard only.
 *  The e2e database holds no packs, so the overview is synthetic and the proposal is stubbed. */
for (const [width, colorScheme] of [[1280, "light"], [375, "dark"]] as const) {
  test(`a new organization answers the questions and chooses its frameworks at ${width} px, ${colorScheme}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route("**/api/v1/orgs/*/overview", (route) => route.fulfill({ json: overview }));
    const chosen: unknown[] = [];
    await page.route("**/api/v1/orgs/*/start/frameworks", async (route) => {
      chosen.push(route.request().postDataJSON());
      await route.fulfill({ status: 201, json: { pending: false, following: ["synthetic_alpha"], reviewed: false, questions: [], proposals: [], to_find_out: [] } });
    });
    await page.goto("/app");
    await page.waitForURL(/localhost:9000/);
    await page.locator("input[name=email]").fill(`start-${crypto.randomUUID()}@example.test`);
    await page.locator("input[name=code]").fill("123456");
    await page.getByRole("button").click();
    await page.getByLabel("Organization name").fill("Empresa nueva de ejemplo");
    await page.getByRole("button", { name: "Create organization" }).click();
    const check = async (label: string) => {
      await settled(page);
      const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect(violations.map((v) => v.id), label).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), label).toBe(true);
    };

    const first = page.getByRole("heading", { name: "Do you work for the public sector?" });
    await expect(first).toBeVisible();
    await check("first question");
    await page.getByRole("radio", { name: "We sell services or solutions to it" }).press("Space");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "What does your company do?" })).toBeFocused();
    await page.getByRole("checkbox", { name: "Health" }).press("Space");
    await page.getByRole("button", { name: "Next" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Do you keep data about people?" })).toBeFocused();

    // What was answered survives a closed tab: it opens at the first question without an answer.
    await page.reload();
    await expect(page.getByRole("heading", { name: "Do you keep data about people?" })).toBeVisible();
    await page.getByRole("radio", { name: "I do not know" }).check();
    await page.getByRole("button", { name: "Next" }).click();
    await page.getByRole("checkbox", { name: "None" }).check();
    await page.getByRole("button", { name: "Next" }).click();

    await expect(page.getByText("Still to find out:")).toBeVisible();
    await page.getByRole("checkbox", { name: /^Synthetic Alpha/ }).check();
    await check("choice");
    await page.getByRole("button", { name: "Start with 1 framework" }).click();
    await expect(page.getByRole("region", { name: "Frameworks" })).toBeVisible();
    expect(chosen).toEqual([{ followed: ["synthetic_alpha"], audit_on: null, audit_framework: null }]);
  });
}
