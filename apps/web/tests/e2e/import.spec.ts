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
  }
}

const csv = (name: string, lines: string[]) => ({ name, mimeType: "text/csv", buffer: Buffer.from(lines.join("\r\n"), "utf-8") });
const file = (page: Page) => page.getByLabel("Fichero de Excel o CSV");

// The self-assessment uses the same page; no pack is released here, so test_spreadsheet_import.py covers its rules.
test("a person brings suppliers from their own spreadsheet, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`import-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con hojas");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con hojas");
  const org = new URL(page.url()).searchParams.get("org")!;

  // A company's own sheet: a title above the headings, its own words, and one row that lacks its name.
  const heading = "Proveedor;Servicio;Criticidad;Datos personales;Meses entre revisiones";
  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("link", { name: "Importar desde Excel" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Importar proveedores");
  await file(page).setInputFiles(csv("proveedores.csv", [
    "Listado de proveedores;;;;", heading,
    "Nube Ejemplo;Correo;Crítica;Sí;12", "Gestoría Ejemplo;Nóminas;Tier 2;Sí;12", ";Limpieza;Baja;No;12",
  ]));
  await expect(page.getByText(/con los títulos en la fila 2/)).toBeVisible();
  await page.getByLabel("«Tier 2» en Criticidad (1 fila)").selectOption({ label: "Importante" });
  await page.getByLabel("Es un servicio en la nube (falta en 2 filas)").selectOption({ label: "No" });
  await page.getByRole("button", { name: "Actualizar la vista previa" }).click();
  await expect(page.getByRole("heading", { name: "No se pueden importar 1" })).toBeVisible();
  await expectSound(page, "import preview");
  await page.getByRole("button", { name: "Importar 2 filas" }).click();
  await expect(page.getByText("Queda 1 fila con errores sin importar.")).toBeVisible();

  // The same register again: what is equal is left alone, what differs waits for a tick.
  await page.getByRole("button", { name: "Importar otro fichero" }).click();
  await file(page).setInputFiles(csv("proveedores.csv", [heading, "Nube Ejemplo;Correo;Crítica;Sí;12", "Gestoría Ejemplo;Nóminas;Baja;Sí;12"]));
  const change = page.getByLabel("Importar la fila 3: Gestoría Ejemplo");
  await expect(change).not.toBeChecked();
  await expect(page.getByText("Criticidad: Importante → Baja")).toBeVisible();
  await change.check();
  await page.getByRole("button", { name: "Importar 1 fila" }).click();
  await expect(page.getByRole("status").filter({ hasText: "ha cambiado 1" })).toBeVisible();
});
