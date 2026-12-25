import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${width}`).toEqual([]);
    const names = await new AxeBuilder({ page }).withRules(["landmark-unique"]).analyze();
    expect(names.violations.map((v) => v.id), `${where} ${width}`).toEqual([]);
  }
}

test("an objective is set and measured, and a management review is held and approved, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`governance-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización gobernada");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización gobernada");
  const org = new URL(page.url()).searchParams.get("org")!;
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(new Date());

  await page.goto(`/app/governance?org=${org}`);
  await expect(page.getByText("Aún no hay objetivos.")).toBeVisible();
  await page.getByRole("button", { name: "Fijar un objetivo" }).click();
  await page.getByLabel("Qué quieres conseguir").fill("Contener antes los incidentes");
  await page.getByLabel("Indicador").fill("Horas hasta contener");
  await page.getByLabel("La meta es").selectOption("at_most");
  await page.getByLabel("Meta", { exact: true }).fill("8");
  await page.getByLabel("Unidad").fill("horas");
  await page.getByLabel("Fecha").fill("2099-06-30");
  await expectSound(page, "governance");
  await page.getByRole("button", { name: "Guardar objetivo" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Contener antes los incidentes");
  await page.getByRole("button", { name: "Anotar valor" }).click();
  await page.getByLabel("Valor (horas)").fill("6.5");
  await page.getByRole("button", { name: "Anotar valor" }).click();
  await expect(page.getByText("En la meta")).toBeVisible();
  await expectSound(page, "objective");

  await page.goto(`/app/governance?org=${org}`);
  await page.getByRole("button", { name: "Preparar revisión por la dirección" }).click();
  await page.getByLabel("Fecha").fill(today);
  await page.getByRole("button", { name: "Crear", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Revisión por la dirección \d{4}$/);
  await expect(page.getByText("6,5 horas")).toBeVisible(); // the figures come from the records
  await expect(page.getByText("Antes escribe los asistentes y qué se trató.")).toBeVisible();
  await page.getByRole("button", { name: "Escribir el acta" }).click();
  await page.getByLabel("Asistentes").fill("Marta Ejemplo\nLuis Ejemplo");
  await page.getByLabel("Qué se trató").fill("Se revisan las cifras.");
  await expectSound(page, "minutes form");
  await page.getByRole("button", { name: "Guardar acta" }).click();
  await page.getByRole("button", { name: "Anotar decisión" }).click();
  await page.getByLabel("Decisión", { exact: true }).fill("Contratar una prueba de restauración");
  await page.getByRole("button", { name: "Anotar decisión" }).click();
  await expect(page.getByRole("button", { name: "Abrir acción correctora «Contratar una prueba de restauración»" })).toBeVisible();
  await page.getByLabel("Quién la aprueba").fill("Marta Ejemplo");
  await page.getByRole("button", { name: "Aprobar el acta" }).click();
  await expect(page.getByText(/^Aprobada el /)).toBeVisible();
  await expect(page.getByText(/Cifras fijadas al aprobar el acta/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Editar el acta" })).toHaveCount(0);
  await expectSound(page, "approved review");

  await page.goto(`/app/report?org=${org}`);
  await expect(page.getByText("Actas aprobadas")).toBeVisible();
  await expect(page.getByText("6,5 horas")).toBeVisible();
  await expectSound(page, "report");
});
