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

test("an audit is planned, finds something, is concluded and asks for its corrective action, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`audits-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización auditada");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización auditada");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/audits?org=${org}`);
  await expect(page.getByText("Aún no hay auditorías planificadas.")).toBeVisible();
  await page.getByRole("button", { name: "Planificar una auditoría" }).click();
  await page.getByLabel("Nombre de la auditoría").fill("Control de accesos");
  await page.getByLabel("Qué se audita", { exact: true }).fill("Altas y bajas");
  await page.getByLabel("Fecha prevista").fill("2099-01-15");
  await page.getByLabel("Contra qué se audita").fill("Política de accesos");
  await expectSound(page, "audits");
  await page.getByRole("button", { name: "Planificar auditoría" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Control de accesos");

  await page.getByRole("button", { name: "Anotar un hallazgo" }).click();
  await page.getByLabel("Tipo").selectOption("major");
  await page.getByLabel("Qué se encontró").fill("Cuentas sin baja");
  await page.getByLabel("Evidencia que lo demuestra").fill("Tres cuentas de antiguos empleados.");
  await page.getByRole("button", { name: "Anotar hallazgo" }).click();
  await expect(page.getByText("Tres cuentas de antiguos empleados.")).toBeVisible();
  await expectSound(page, "audit");

  await page.getByRole("button", { name: "Terminar la auditoría" }).click();
  await page.getByLabel("Quién ha auditado").fill("Marta Ejemplo");
  await page.getByLabel("Por qué es independiente").fill("No administra los sistemas.");
  await page.getByLabel("Conclusión", { exact: true }).fill("Las bajas llegan tarde.");
  await page.getByRole("dialog").getByRole("button", { name: "Terminar la auditoría" }).click();
  await expect(page.getByText(/^Terminada el /)).toBeVisible();
  await expect(page.getByRole("button", { name: "Anotar un hallazgo" })).toHaveCount(0);

  await page.getByRole("button", { name: "Abrir acción correctora «Cuentas sin baja»" }).click();
  await expect(page.getByLabel("Marco donde se corrige")).toBeVisible(); // this stack has no catalog: audits.test.tsx and the API tests open the action
  await expectSound(page, "corrective action");

  await page.goto(`/app/audits?org=${org}`);
  await expect(page.getByText("1 no conformidad sin acción correctora.")).toBeVisible();
});
