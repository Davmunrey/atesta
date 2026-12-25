import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

test("the monthly report reads well on a phone and a laptop, and prints clean", async ({ page, browserName }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`report-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización del informe");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización del informe");
  await page.getByRole("link", { name: "Informe mensual" }).first().click();
  await expect(page.getByRole("heading", { name: /^Hecho en / })).toBeVisible();
  await expect(page.getByText("Es el estado de hoy; la variación compara con el cierre del mes anterior.")).toBeVisible();
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `report ${width}`).toBe(true);
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `report ${width}`).toEqual([]);
  }
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([/^Organización del informe/, "Lo esencial", "Estado de los marcos", /^Hecho en /, "Lo que vence", "Firma"]);
  await page.getByLabel("Versión").selectOption("short");
  await expect(page.getByRole("heading", { name: "Riesgos, acciones y objetivos" })).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id)).toEqual([]);
  if (browserName === "chromium") { // the only engine that Playwright can print from
    const paper = await page.pdf({ format: "A4", margin: { top: "12mm", bottom: "12mm", left: "15mm", right: "15mm" } });
    expect(paper.toString("latin1").match(/\/Type\s*\/Page\b/g)).toHaveLength(1);
  }
  await expect(page.locator(".notices")).toBeVisible(); // the trial's end, for whoever manages the account
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".notices")).toBeHidden(); // never on the paper management signs
  await expect(page.getByRole("button", { name: "Imprimir o guardar en PDF" })).toBeHidden();
});
