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
  await page.getByLabel("Organization name").fill("Organización preguntada");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización preguntada");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/client-questionnaires?org=${org}`);
  await expect(page.getByText("No questionnaires yet.")).toBeVisible();
  await page.getByRole("button", { name: "Add a questionnaire" }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel("Client", { exact: true }).fill("Cliente SA");
  await panel.getByLabel("Questionnaire name").fill("Alta de proveedor");
  await panel.getByLabel("Client's file").setInputFiles({ name: "preguntas.csv", mimeType: "text/csv",
    buffer: Buffer.from("Nº;Pregunta;Respuesta\n1;¿Realizan copias de seguridad?;\n2;¿Tienen seguro de responsabilidad civil?;Sí\n3;¿Cuántos empleados tienen?;\n") });
  await expect(panel.getByRole("button", { name: "Add 3 questions" })).toBeVisible();
  await expectSound(page, "bring");
  await panel.getByRole("button", { name: "Add 3 questions" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Alta de proveedor");

  await page.getByRole("button", { name: "Accept it" }).click();
  await expect(page.getByText("Answered: 1 of 3")).toBeVisible();
  await page.getByText("¿Realizan copias de seguridad?").click();
  await page.getByLabel("Yes", { exact: true }).check();
  await page.getByLabel("Text for the client").fill("Cada noche, con una prueba al mes.");
  await expectSound(page, "answer");
  await page.getByRole("button", { name: "Save and continue" }).click();
  // The next one without an answer opens by itself.
  await expect(page.getByText("Answered: 2 of 3")).toBeVisible();
  await expect(page.locator("details[open]", { hasText: "¿Cuántos empleados tienen?" })).toBeVisible();
  await page.getByLabel("Text for the client").fill("42");
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(page.getByText("Answered: 3 of 3")).toBeVisible();

  await page.getByRole("button", { name: "Return it to the client" }).click();
  await expectSound(page, "give back");
  await panel.getByRole("button", { name: "Mark as sent" }).click();
  await expect(page.getByText(/Sent on /)).toBeVisible();

  await page.goto(`/app/client-questionnaires?org=${org}`);
  await expect(page.getByRole("region", { name: "Client questionnaires" })).toContainText("3 of 3");
  await expectSound(page, "list");
  await page.getByRole("button", { name: "Add a questionnaire" }).click();
  await panel.getByLabel("Client", { exact: true }).fill("Otra SL");
  await panel.getByLabel("Questionnaire name").fill("Security");
  await panel.getByLabel("Paste the questions").check();
  await panel.getByLabel("Questions", { exact: true }).fill("¿Realizan copias de seguridad?");
  await panel.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("1 question is identical to one you already answered.")).toBeVisible();
  await page.getByText("¿Realizan copias de seguridad?").click();
  await expect(page.getByLabel("Text for the client")).toHaveValue("Cada noche, con una prueba al mes.");
  await expect(page.getByText(/This is what you answered to Cliente SA/)).toBeVisible();
});
