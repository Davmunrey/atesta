import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

async function expectSound(page: Page, where: string) {
  for (const colorScheme of ["light", "dark"] as const) for (const width of [375, 1280]) {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${colorScheme} ${width}`).toEqual([]);
  }
}

// The real API throughout. A CSV, so the test needs no workbook: filling one in is tested on the API.
test("a client's questionnaire is brought in, answered, sent and reused for the next client", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`questionnaire-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización preguntada");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización preguntada");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/client-questionnaires?org=${org}`);
  await expect(page.getByText("Todavía no hay cuestionarios.")).toBeVisible();
  await page.getByRole("button", { name: "Traer un cuestionario" }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel("Cliente", { exact: true }).fill("Cliente SA");
  await panel.getByLabel("Nombre del cuestionario").fill("Alta de proveedor");
  await panel.getByLabel("Archivo del cliente").setInputFiles({ name: "preguntas.csv", mimeType: "text/csv",
    buffer: Buffer.from("Nº;Pregunta;Respuesta\n1;¿Realizan copias de seguridad?;\n2;¿Tienen seguro de responsabilidad civil?;Sí\n3;¿Cuántos empleados tienen?;\n") });
  await expect(panel.getByRole("button", { name: "Traer 3 preguntas" })).toBeVisible();
  await expectSound(page, "bring");
  await panel.getByRole("button", { name: "Traer 3 preguntas" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Alta de proveedor");

  await page.getByRole("button", { name: "Aceptarla" }).click();
  await expect(page.getByText("Respondidas: 1 de 3")).toBeVisible();
  await page.getByText("¿Realizan copias de seguridad?").click();
  await page.getByLabel("Sí", { exact: true }).check();
  await page.getByLabel("Texto para el cliente").fill("Cada noche, con una prueba al mes.");
  await expectSound(page, "answer");
  await page.getByRole("button", { name: "Guardar y seguir" }).click();
  // The next one without an answer opens by itself.
  await expect(page.getByText("Respondidas: 2 de 3")).toBeVisible();
  await expect(page.locator("details[open]", { hasText: "¿Cuántos empleados tienen?" })).toBeVisible();
  await page.getByLabel("Texto para el cliente").fill("42");
  await page.getByRole("button", { name: "Guardar y seguir" }).click();
  await expect(page.getByText("Respondidas: 3 de 3")).toBeVisible();

  await page.getByRole("button", { name: "Devolver al cliente" }).click();
  await expectSound(page, "give back");
  await panel.getByRole("button", { name: "Marcar como enviado" }).click();
  await expect(page.getByText(/Enviado el /)).toBeVisible();

  await page.goto(`/app/client-questionnaires?org=${org}`);
  await expect(page.getByRole("region", { name: "Cuestionarios de clientes" })).toContainText("3 de 3");
  await expectSound(page, "list");
  await page.getByRole("button", { name: "Traer un cuestionario" }).click();
  await panel.getByLabel("Cliente", { exact: true }).fill("Otra SL");
  await panel.getByLabel("Nombre del cuestionario").fill("Seguridad");
  await panel.getByLabel("Pegar las preguntas").check();
  await panel.getByLabel("Preguntas", { exact: true }).fill("¿Realizan copias de seguridad?");
  await panel.getByRole("button", { name: "Traer", exact: true }).click();
  await expect(page.getByText("1 pregunta es idéntica a otra que ya respondiste.")).toBeVisible();
  await page.getByText("¿Realizan copias de seguridad?").click();
  await expect(page.getByLabel("Texto para el cliente")).toHaveValue("Cada noche, con una prueba al mes.");
  await expect(page.getByText(/Es lo que respondiste a Cliente SA/)).toBeVisible();
});
