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

test("a supplier answers a questionnaire without an account, and a person evaluates it, through the real API", async ({ page, browser }) => {
  test.setTimeout(120_000);
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`assessments-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización que pregunta");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización que pregunta");
  const org = new URL(page.url()).searchParams.get("org")!;

  // Write it from the template and leave three questions, one of them open.
  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("link", { name: "Cuestionarios", exact: true }).click();
  await page.getByRole("link", { name: "Nuevo cuestionario" }).click();
  await page.getByRole("button", { name: "Plantilla en español" }).click();
  await expect(page.getByRole("heading", { name: "16 preguntas" })).toBeVisible();
  for (const n of [16, 15, 14, 13, 12, 11, 10, 9, 8, 6, 4, 2, 1]) {
    await page.getByRole("button", { name: new RegExp(`^Pregunta ${n} `) }).click();
    await page.getByRole("button", { name: `Quitar la pregunta ${n}`, exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "3 preguntas" })).toBeVisible();
  await expectSound(page, "questionnaire editor");
  await page.getByRole("button", { name: /^Pregunta 1 / }).click();
  await expectSound(page, "questionnaire editor, one question open");
  await page.getByRole("button", { name: "Guardar cuestionario" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Seguridad del servicio");

  // Send it.
  const today = Date.now();
  const response = await page.request.post(`/api/v1/orgs/${org}/suppliers`, { headers: { Origin: "https://localhost:3000" }, data: { name: "Nube Ejemplo", service: "Correo", criticality: "critical", cloud: true, personal_data: true, review_months: 12 } });
  const supplier = (await response.json()).id as string;
  await page.goto(`/app/supplier?org=${org}&id=${supplier}`);
  await page.getByRole("button", { name: "Enviar un cuestionario" }).click();
  await expectSound(page, "supplier, sending a questionnaire");
  await page.getByLabel("Fecha límite para responder").fill(new Date(today + 7 * 86_400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Crear enlace" }).click();
  const link = await page.getByLabel("Enlace para el proveedor").inputValue();
  expect(link).toMatch(/\/supplier-questionnaire#token=[\w-]{43}$/);
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape"); // Chromium lets a page refuse only the first
  await expect(page.getByLabel("Enlace para el proveedor")).toBeVisible(); // shown once: only its button takes it away
  await expectSound(page, "supplier with a link");
  await page.getByRole("dialog").getByRole("button", { name: "Cerrar" }).click();
  await expect(page.getByRole("button", { name: "Enviar un cuestionario" })).toBeFocused();

  // The supplier, in another browser with no session.
  const guest = await (await browser.newContext()).newPage();
  const seen: string[] = [];
  guest.on("request", (r) => seen.push(r.url() + (r.headers().referer ?? "")));
  await guest.goto(link.replace(/^https?:\/\/[^/]+/, ""));
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Seguridad del servicio");
  expect(new URL(guest.url()).hash).toBe("");
  await expect(guest.getByText(/^Organización que pregunta te pide/)).toBeVisible();
  await expectSound(guest, "supplier page");
  await expect(guest.getByRole("link", { name: "Solicitar acceso" })).toHaveCount(0);
  await guest.getByRole("group", { name: /segundo factor/ }).getByLabel("No", { exact: true }).check();
  await guest.getByRole("group", { name: /cifrados/ }).getByLabel("En parte").check();
  await guest.getByLabel("Nombre y apellidos").scrollIntoViewIfNeeded();
  await expect(guest.getByText("2 respondidas de 3")).toBeInViewport(); // the count stays while scrolling
  await guest.getByRole("button", { name: "Enviar respuestas" }).click(); // an explanation is missing: the browser stops it
  await expect(guest.getByLabel(/^Explica qué falta/)).toBeFocused();
  await guest.getByLabel(/^Explica qué falta/).fill("<b>Solo</b> en tránsito");
  await guest.reload();
  await expect(guest.getByLabel(/^Explica qué falta/)).toHaveValue("<b>Solo</b> en tránsito");
  await guest.getByRole("textbox", { name: /países/ }).fill("España");
  await guest.getByText("Añadir un comentario o un documento").first().click();
  await guest.getByLabel("Enlace (https)").first().fill("https://nube.example.test/plan.pdf");
  await guest.getByLabel("Nombre y apellidos").fill("Luis Gil");
  await guest.getByLabel("Correo electrónico").fill("luis@nube.example.test");
  await guest.getByRole("button", { name: "Enviar respuestas" }).click();
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Respuestas enviadas");
  await guest.reload();
  await expect(guest.getByText(/ya se respondió/)).toBeVisible();
  const token = link.split("token=")[1]!;
  expect(seen.filter((url) => url.includes(token))).toEqual([]);

  // Check, correct and evaluate.
  await page.reload();
  await page.getByRole("link", { name: "Seguridad del servicio" }).click();
  await expect(page.getByText("Exposición 4 × carencias 4 = 16 de 16")).toBeVisible(); // (3 + 1,5) of 6: 75 %
  await expect(page.getByText("<b>Solo</b> en tránsito")).toBeVisible();
  await expect(page.getByRole("link", { name: "Documento en nube.example.test" })).toBeVisible();
  await page.getByRole("button", { name: "Corregir Pregunta 1" }).click();
  await page.getByLabel("Valor que aceptas").selectOption("yes");
  await expect(page.getByText("Exposición 4 × carencias 2 = 8 de 16")).toBeVisible(); // 1,5 of 6: 25 %
  await expectSound(page, "assessment to evaluate");
  await page.getByLabel("Motivo").fill("Lo vimos funcionando.");
  await page.getByRole("button", { name: "Añadir pendiente Pregunta 2" }).click();
  await page.getByLabel("Qué falta").fill("Cifrado en reposo");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByLabel("Motivo")).toHaveValue("Lo vimos funcionando."); // adding it keeps the correction
  await page.getByLabel("Resultado").selectOption("with_measures");
  await page.getByLabel("Qué pasa si este proveedor falla").fill("Sin correo.");
  await page.getByLabel("Medidas acordadas").fill("Cifrar en marzo.");
  await page.getByRole("button", { name: "Registrar la evaluación" }).click();
  await expect(page.getByText("Evaluación registrada como revisión del proveedor y como evidencia.")).toBeVisible();
  await expect(page.getByText("Aceptado: Sí. Lo vimos funcionando.")).toBeVisible();
  await page.goto(`/app/supplier?org=${org}&id=${supplier}`);
  await expect(page.getByText("Riesgo alto").first()).toBeVisible();
  await expect(page.getByText("Cifrado en reposo")).toBeVisible();
  await expect(page.getByText("Impacto si falla: Sin correo.")).toBeVisible();

  // The risk register offers the supplier until a person records a risk that answers to it.
  await page.goto(`/app/risks?org=${org}`);
  await page.getByRole("button", { name: "Registrar riesgo de Nube Ejemplo" }).click();
  await expect(page.getByLabel("Nombre del riesgo")).toBeFocused();
  await expectSound(page, "risk register with a candidate");
  await page.getByLabel("Categoría").selectOption("operational");
  await page.getByRole("button", { name: "Registrar riesgo", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Riesgo del proveedor Nube Ejemplo");
  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByRole("region", { name: "Tabla de riesgos" })).toContainText("Nube Ejemplo");
  await expect(page.getByText("Proveedores con riesgo alto sin registrar")).toHaveCount(0);
});
