import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

// Privacy registers through the real API (privacy-register spec).
async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${width}`).toEqual([]);
  }
}

test("an organization keeps its processing record, a processor, an assessment, a request and a breach", async ({ page }) => {
  test.slow();
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`privacy-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con datos");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con datos");
  const org = new URL(page.url()).searchParams.get("org")!;
  const post = async (path: string, data: object) => {
    const response = await page.request.post(`/api/v1/orgs/${org}${path}`, { data, headers: { Origin: new URL(page.url()).origin } });
    expect(response.ok(), path).toBe(true);
    return response.json();
  };
  const supplier = await post("/suppliers", { name: "Gestoría Ejemplo", service: "Nóminas", criticality: "important", cloud: false, personal_data: true, review_months: 12 });
  await post(`/suppliers/${supplier.id}/documents`, { kind: "contract", title: "Contrato de encargo", starts_on: "2026-01-01", terms: [] });

  await page.goto(`/app/privacy?org=${org}`);
  await expect(page.getByText(/pendientes de revisión jurídica/)).toBeVisible();
  await expectSound(page, "privacy, empty");
  await page.getByRole("link", { name: "Nueva actividad de tratamiento" }).first().click();
  await page.getByLabel("Nombre", { exact: true }).fill("Nóminas");
  await page.getByLabel("Finalidad").fill("Pagar a la plantilla");
  await page.getByLabel("De quién son los datos").fill("Personas empleadas");
  await page.getByLabel("Qué datos").fill("Nombre y cuenta bancaria");
  await page.getByLabel("Base jurídica", { exact: true }).selectOption("art6_b");
  await page.getByLabel("Gestoría Ejemplo").check();
  await expectSound(page, "new activity");
  await page.getByRole("button", { name: "Registrar la actividad" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nóminas");
  await expect(page.getByText(/^Falta por registrar: /)).toContainText("el contrato de algún encargado");

  await page.getByRole("button", { name: "Comprobar", exact: true }).click();
  const criteria = page.getByRole("group", { name: /Lista de la AEPD/ }).getByRole("checkbox");
  await criteria.nth(0).check();
  await criteria.nth(1).check();
  await expect(page.getByText(/2 criterios de la lista de la AEPD/)).toBeVisible();
  await page.getByLabel("Tu decisión").selectOption({ label: "Hace falta una evaluación" });
  await page.getByLabel("Por qué").fill("Se cumplen dos criterios.");
  await expectSound(page, "screening");
  await page.getByRole("button", { name: "Guardar la comprobación" }).click();
  await page.getByRole("button", { name: "Escribir la evaluación" }).click();
  await page.getByLabel("Descripción del tratamiento y sus fines").fill("Nóminas mensuales.");
  await page.getByLabel("Necesidad y proporcionalidad").fill("Solo los datos que exige la ley.");
  await page.getByLabel("Riesgo para las personas").fill("Acceso ajeno a las cuentas bancarias");
  await page.getByLabel("Probabilidad").selectOption("medium");
  await page.getByLabel("Gravedad").selectOption("high");
  await page.getByLabel("Riesgo que queda").selectOption("high");
  await page.getByRole("button", { name: "Guardar la evaluación" }).click();
  await expect(page.getByText("Queda algún riesgo alto después de las medidas.")).toBeVisible();
  await page.getByLabel("Decisión", { exact: true }).selectOption("consult");
  await page.getByLabel("Motivos").fill("No podemos bajar el riesgo.");
  await page.getByRole("button", { name: "Registrar la decisión" }).click();
  await expect(page.getByText("Decisión registrada como evidencia.")).toBeVisible();
  await expectSound(page, "activity");

  await page.goto(`/app/supplier?org=${org}&id=${supplier.id}`);
  const personal = page.getByRole("region", { name: "Datos personales" });
  await personal.getByRole("button", { name: "Registrar" }).click();
  await personal.getByLabel("Contrato que lo cubre").selectOption({ label: "Contrato de encargo" });
  await personal.getByRole("checkbox").first().check();
  await expectSound(page, "supplier");
  await personal.getByRole("button", { name: "Guardar" }).click();
  await expect(personal.getByRole("button", { name: "Editar" })).toBeVisible();

  await page.goto(`/app/privacy?org=${org}`);
  await page.getByLabel("Referencia interna").fill("2026-001");
  await page.getByLabel("Derecho", { exact: true }).selectOption("erasure");
  await page.getByRole("button", { name: "Registrar la solicitud" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2026-001");
  await expect(page.getByText(/^Responder a más tardar el /).first()).toBeVisible();
  await expectSound(page, "request");
  await page.getByLabel("Resultado").selectOption("granted");
  await page.getByRole("button", { name: "Registrar la respuesta" }).click();
  await expect(page.getByText(/^Respondida el /).first()).toBeVisible();

  const incident = await post("/incidents", { title: "Correo a quien no era", aware_at: new Date().toISOString(), significant: false, personal_data: true });
  await page.goto(`/app/incident?org=${org}&id=${incident.id}`);
  await page.getByRole("button", { name: "Documentar la brecha" }).click();
  await page.getByLabel(/^Confidencialidad/).check();
  await page.getByLabel("Qué pasó", { exact: true }).fill("Se envió una nómina a otra persona.");
  await page.getByLabel("Riesgo para las personas").selectOption("unlikely");
  await page.getByLabel("Motivos de la valoración").fill("La persona la borró sin abrirla.");
  await expectSound(page, "breach form");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText(/están detenidos porque el riesgo se ha valorado como improbable/)).toBeVisible();
  await expectSound(page, "incident");

  await page.goto(`/app/privacy?org=${org}`);
  await page.getByRole("button", { name: "Confirmar el registro" }).click();
  await expect(page.getByText("Confirmación registrada como evidencia.")).toBeVisible();
  await expectSound(page, "privacy");
  await page.goto(`/app/privacy-register?org=${org}`);
  await expect(page.getByRole("heading", { name: "Nóminas" })).toBeVisible();
  await expectSound(page, "printable record");
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("button", { name: "Imprimir o guardar como PDF" })).toBeHidden();
});
