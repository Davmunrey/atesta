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

test("a service is recorded, approved, tested and asks for approval again when its plan changes, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`continuity-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización continua");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización continua");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/continuity?org=${org}`);
  await expect(page.getByText("Aún no hay servicios registrados.")).toBeVisible();
  await page.getByLabel("Servicio", { exact: true }).fill("Tienda en línea");
  await page.getByLabel("Para qué sirve").fill("Vender a clientes");
  for (const [label, value] of [["A las 4 horas", "low"], ["Al cabo de 1 día", "moderate"], ["A los 3 días", "severe"], ["Tras 1 semana", "severe"]] as const) await page.getByLabel(label).selectOption(value);
  await page.getByLabel("Interrupción máxima tolerada", { exact: true }).fill("24");
  await page.getByLabel("Tiempo de recuperación objetivo", { exact: true }).fill("8");
  await page.getByLabel("Pérdida de datos máxima", { exact: true }).fill("2");
  await page.getByLabel("Qué se hace si se detiene").fill("Restaurar la copia en el servidor alternativo.");
  await page.getByLabel("Quién dirige el plan").fill("Marta Ejemplo");
  await expectSound(page, "continuity");
  await page.getByRole("button", { name: "Registrar servicio" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Tienda en línea");

  await page.getByLabel("Quién lo aprueba").fill("Dirección");
  await page.getByRole("button", { name: "Registrar aprobación" }).click();
  await expect(page.getByText(/^Aprobado por Dirección/)).toBeVisible();

  await page.getByLabel("Tipo de prueba").selectOption("restore");
  await page.getByLabel("Resultado").selectOption("with_problems");
  await page.getByLabel("Tiempo de recuperación medido", { exact: true }).fill("10");
  await page.getByLabel("Pérdida de datos medida", { exact: true }).fill("1");
  await page.getByLabel("Qué se probó").fill("Restauración de la copia del lunes.");
  await page.getByLabel("Qué hay que mejorar").fill("Automatizar el arranque.");
  await page.getByRole("button", { name: "Registrar prueba" }).click();
  await expect(page.getByText("Fuera del objetivo")).toBeVisible();
  await expect(page.getByText("Dentro del objetivo")).toBeVisible();
  await expectSound(page, "service");

  await page.getByRole("button", { name: "Cambiar" }).click();
  await page.getByLabel("Qué se hace si se detiene").fill("Otro plan.");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("El análisis o el plan ha cambiado desde la última aprobación.")).toBeVisible();
  await page.goto(`/app/continuity?org=${org}`);
  await expect(page.getByText("1 servicio sin aprobar y 1 servicio con problemas en la última prueba.")).toBeVisible();
});
