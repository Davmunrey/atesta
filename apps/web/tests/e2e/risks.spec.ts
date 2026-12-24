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

test("a risk above the limit gets a task and leaves the limit, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`risks-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con riesgos");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con riesgos");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByRole("heading", { name: "Registra el primer riesgo" })).toBeVisible();
  await page.getByLabel("Nombre del riesgo").fill("El cliente principal deja de pagar");
  await page.getByRole("form", { name: "Registrar riesgo" }).getByLabel("Categoría").selectOption("financial");
  await page.getByRole("button", { name: "Registrar riesgo" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("El cliente principal deja de pagar");
  const risk = page.url();
  await page.goto(`/app/risks?org=${org}`);
  await page.getByRole("button", { name: "Fijar el límite" }).click();
  const limit = page.getByRole("form", { name: "Límite aceptable" });
  await limit.getByLabel("Financiero").selectOption("M");
  await limit.getByLabel("Aprobado por").fill("Consejo");
  await limit.getByRole("button", { name: "Registrar el límite" }).click();
  await expect(page.getByText("Hasta Apreciable")).toBeVisible();
  await page.goto(risk);
  await expect(page.getByText("Sin valorar", { exact: true })).toBeVisible();

  const evaluate = async (impact: string, likelihood: string) => {
    await page.getByRole("button", { name: /^(Valorar el riesgo|Volver a valorar)$/ }).click();
    const form = page.getByRole("form", { name: "Valoración" });
    const before = form.getByRole("group", { name: /^Sin controles/ });
    const after = form.getByRole("group", { name: /^Con los controles/ });
    await before.getByLabel("Impacto").selectOption("MA");
    await before.getByLabel("Probabilidad").selectOption("A");
    await after.getByLabel("Impacto").selectOption(impact);
    await after.getByLabel("Probabilidad").selectOption(likelihood);
    await form.getByLabel("Tratamiento").selectOption("mitigate");
    await form.getByLabel("Próxima revisión").fill(new Date(Date.now() + 200 * 864e5).toISOString().slice(0, 10));
    await form.getByRole("button", { name: "Registrar valoración" }).click();
    await expect(form).toBeHidden();
  };
  await evaluate("A", "A");
  await expect(page.getByText("Supera el límite")).toBeVisible();
  await page.getByRole("button", { name: "Añadir tarea" }).click();
  await page.getByLabel("Qué hay que hacer").fill("Pedir un aval");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText(/Queda 1 tarea abierta/)).toBeVisible();
  await expectSound(page, "risk");
  await evaluate("B", "B");
  await expect(page.getByText("Dentro del límite")).toBeVisible();

  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByText("Todos los riesgos están valorados y sus revisiones están al día.")).toBeVisible();
  await expect(page.getByRole("button", { name: "1 riesgo" })).toBeVisible();
  await expectSound(page, "risks");
});
