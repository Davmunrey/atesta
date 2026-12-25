import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

/** The consultancy's brand (consultancy-brand spec): set from the portfolio, read on the report and
 *  removed in Settings, through the real API, which checks the picture that the browser made. */
async function check(page: Page, where: string) {
  for (const [width, colorScheme] of [[1280, "light"], [375, "dark"]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page); // a button just enabled is still fading in
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.map((v) => v.id), `${where} ${width}`).toEqual([]);
  }
  await page.setViewportSize({ width: 1280, height: 900 });
}

test("a consultancy puts its logo on two clients, and one of them removes it", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`brand-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  for (const name of ["Cliente Uno S.L.", "Cliente Dos S.L."]) {
    if (name === "Cliente Dos S.L.") await page.goto("/app/new");
    await page.getByLabel("Organization name").fill(name);
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  }
  await page.goto("/app");
  await page.getByRole("link", { name: "Your brand for your clients" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your brand for your clients");
  await page.getByLabel("Name", { exact: true }).fill("Consultora Norte");
  await page.getByLabel("Contact (optional)").fill("norte@example.test");
  // A picture larger than the limits: the browser has to fit it.
  const picture = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    Object.assign(canvas, { width: 1600, height: 500 });
    const c = canvas.getContext("2d")!;
    c.fillStyle = "#123a6b"; c.fillRect(0, 0, 1600, 500); c.fillStyle = "#fff"; c.font = "200px sans-serif"; c.fillText("NORTE", 200, 320);
    return canvas.toDataURL("image/jpeg").split(",")[1]!;
  });
  await page.getByLabel("Logo (optional)").setInputFiles({ name: "logo.jpg", mimeType: "image/jpeg", buffer: Buffer.from(picture, "base64") });
  await expect(page.getByRole("button", { name: "Remove the logo" })).toBeVisible();
  await page.getByRole("button", { name: "Select all" }).click();
  await check(page, "brand form");
  await page.getByRole("button", { name: "Apply to 2 clients" }).click();
  await expect(page.getByText("Saved for 2 clients.")).toBeVisible();

  await page.goto("/app");
  await page.getByRole("table").getByRole("link", { name: "Cliente Uno S.L." }).click();
  await page.getByRole("button", { name: "Audit", exact: true }).click();
  await page.getByRole("link", { name: "Monthly report" }).click();
  const cover = page.getByRole("region", { name: /Cliente Uno S\.L\. ·/ });
  await expect(cover.getByText("Consultora Norte")).toBeVisible();
  const logo = cover.locator("img");
  expect(await logo.evaluate((img: HTMLImageElement) => [img.naturalWidth, img.naturalHeight])).toEqual([800, 250]);
  await expect(page.getByRole("banner").getByText("Prepared with Consultora Norte")).toBeAttached();
  await check(page, "report");

  await page.getByRole("button", { name: "Records", exact: true }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await check(page, "settings");
  await page.getByRole("button", { name: "Remove Consultora Norte" }).click();
  await expect(page.getByText("Nobody: the documents carry only the Grulla name.")).toBeVisible();
  await expect(page.getByRole("banner").getByText(/Prepared with/)).toHaveCount(0);
});
