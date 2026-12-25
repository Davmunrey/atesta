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

const csv = (name: string, lines: string[]) => ({ name, mimeType: "text/csv", buffer: Buffer.from(lines.join("\r\n"), "utf-8") });
const file = (page: Page) => page.getByLabel("Excel or CSV file");

// The self-assessment uses the same page; no pack is released here, so test_spreadsheet_import.py covers its rules.
test("a person brings suppliers from their own spreadsheet, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`import-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con hojas");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con hojas");
  const org = new URL(page.url()).searchParams.get("org")!;

  // A company's own sheet: a title above the headings, its own words, and one row that lacks its name.
  const heading = "Proveedor;Servicio;Criticidad;Datos personales;Meses entre revisiones";
  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("button", { name: "New supplier" }).click();
  await page.getByRole("link", { name: "Import from Excel" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Import suppliers");
  await file(page).setInputFiles(csv("proveedores.csv", [
    "Listado de proveedores;;;;", heading,
    "Nube Ejemplo;Correo;Crítica;Sí;12", "Gestoría Ejemplo;Nóminas;Tier 2;Sí;12", ";Limpieza;Baja;No;12",
  ]));
  await expect(page.getByText(/with the headings in row 2/)).toBeVisible();
  await page.getByLabel("“Tier 2” in Criticality (1 row)").selectOption({ label: "Important" });
  await page.getByLabel("It is a cloud service (missing in 2 rows)").selectOption({ label: "No" });
  await page.getByRole("button", { name: "Update the preview" }).click();
  await expect(page.getByRole("heading", { name: "Cannot be imported 1" })).toBeVisible();
  await expectSound(page, "import preview");
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByText("1 row with errors was not imported.")).toBeVisible();

  // The same register again: what is equal is left alone, what differs waits for a tick.
  await page.getByRole("button", { name: "Import another file" }).click();
  await file(page).setInputFiles(csv("proveedores.csv", [heading, "Nube Ejemplo;Correo;Crítica;Sí;12", "Gestoría Ejemplo;Nóminas;Baja;Sí;12"]));
  const change = page.getByLabel("Import row 3: Gestoría Ejemplo");
  await expect(change).not.toBeChecked();
  await expect(page.getByText("Criticality: Important → Low")).toBeVisible();
  await change.check();
  await page.getByRole("button", { name: "Import 1 row" }).click();
  await expect(page.getByRole("status").filter({ hasText: "1 changed" })).toBeVisible();
});
