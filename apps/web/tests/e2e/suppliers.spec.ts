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

test("a supplier gets a contract and a review, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`suppliers-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con proveedores");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con proveedores");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByText("Aún no hay proveedores registrados.")).toBeVisible();
  await page.getByRole("button", { name: "Nuevo proveedor", exact: true }).click();
  await page.getByLabel("Nombre del proveedor").fill("Nube Ejemplo");
  await page.getByLabel("Servicio que presta").fill("Correo y archivos");
  await page.getByLabel("Criticidad").selectOption("critical");
  await page.getByLabel("Es un servicio en la nube").check();
  await expectSound(page, "suppliers");
  await page.getByRole("button", { name: "Añadir proveedor" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nube Ejemplo");
  await expect(page.getByText("Sin revisar", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Añadir un contrato o certificado" }).click();
  await page.getByLabel("Nombre del documento").fill("Contrato marco");
  await page.getByLabel("Aviso de incidentes").check();
  await page.getByRole("button", { name: "Añadir documento" }).click();
  await expect(page.getByText("Cláusulas registradas: aviso de incidentes.")).toBeVisible();

  await page.getByRole("button", { name: "Registrar una revisión" }).click();
  await expectSound(page, "supplier review");
  await page.getByLabel("Resultado").selectOption("with_measures");
  await page.getByLabel("Qué pasa si este proveedor falla").fill("La plantilla se queda sin correo.");
  await page.getByLabel("Medidas acordadas").fill("Copia semanal fuera del proveedor.");
  await page.getByRole("button", { name: "Registrar la revisión" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByText(/^Revisar antes del /)).toBeVisible();
  await expectSound(page, "supplier");

  await page.getByRole("button", { name: "Editar la ficha" }).click();
  await page.getByLabel("Criticidad").selectOption("important");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Cambió: Criticidad")).toBeVisible();

  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByText("Todos los proveedores están revisados y sin documentos vencidos.")).toBeVisible();
  await expect(page.getByText("1 contrato y 0 certificados en vigor")).toBeVisible();
});
