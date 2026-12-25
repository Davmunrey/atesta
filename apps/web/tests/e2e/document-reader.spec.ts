import { type Page, expect, test } from "@playwright/test";
import { expectPolished } from "@atesta/ui/e2e-polish";

// Reading a document through the real API and its isolated process (document-reading spec).

/** A one-page PDF with these lines, written by hand: invented text, no library. */
function pdf(lines: string[]): Buffer {
  const text = lines.map((line) => `(${line.replace(/[()\\]/g, "\\$&")}) Tj T*`).join("\n");
  const content = Buffer.from(`BT /F1 11 Tf 16 TL 60 780 Td\n${text}\nET`, "latin1");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${content.length} >>\nstream\n${content.toString("latin1")}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
  ];
  let body = "%PDF-1.4\n";
  const offsets = objects.map((object, i) => { const at = body.length; body += `${i + 1} 0 obj\n${object}\nendobj\n`; return at; });
  const table = offsets.map((at) => `${String(at).padStart(10, "0")} 00000 n \n`).join("");
  body += `xref\n0 6\n0000000000 65535 f \n${table}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${body.length}\n%%EOF`;
  return Buffer.from(body, "latin1");
}
const file = (name: string, lines: string[]) => ({ name, mimeType: "application/pdf", buffer: pdf(lines) });

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(() => scrollTo(0, 0)); // reading moves the page down; the sticky bar would cover the breadcrumbs
    await expectPolished(page, `${where} ${width}`);
  }
}

test("a certificate and a policy are read, checked and recorded, through the real API", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`reader-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización que lee");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización que lee");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByText(/^Prueba de 14 días/)).toBeVisible(); // it moves the page down: a click under way would miss
  await page.getByRole("button", { name: "Nuevo proveedor" }).click();
  await page.getByRole("link", { name: "Leer un contrato o certificado" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Leer un documento");
  await page.getByLabel("Documento", { exact: true }).setInputFiles(file("certificado.pdf", [
    "CERTIFICADO", "Norma: ISO/IEC 27001:2022", "Entidad de certificación: Certifica Ejemplo, S.A.", "Organización certificada: Nube Ejemplo, S.L.",
    "Alcance: Alojamiento de correo y archivos para empresas.", "Fecha de emisión: 1 de marzo de 2026", "Fecha de caducidad: 28 de febrero de 2029",
  ]));
  await expect(page.getByText(/^Parece un certificado\. Hemos encontrado 6 de 6 datos/)).toBeVisible();
  await page.getByRole("button", { name: "Registrar un proveedor nuevo" }).click();
  await expect(page.getByLabel("Nombre del proveedor")).toHaveValue("Nube Ejemplo, S.L.");
  await page.getByLabel("Servicio que presta").fill("Correo y archivos");
  await page.getByLabel("Criticidad").selectOption("critical");
  await page.getByRole("button", { name: "Añadir proveedor" }).click();
  await expect(page.getByLabel("Qué cubre (opcional)")).toHaveValue("Alojamiento de correo y archivos para empresas");
  await expect(page.getByText(/^Página 1: «.*28 de febrero de 2029/)).toBeVisible();
  await expectSound(page, "certificate");
  await page.getByRole("button", { name: "Añadir a Nube Ejemplo, S.L." }).click();
  await expect(page.getByText("Nube Ejemplo, S.L. ya tiene registrado «ISO/IEC 27001:2022».")).toBeFocused();
  await expectSound(page, "recorded");
  await page.getByRole("link", { name: "Ver Nube Ejemplo, S.L." }).click();
  await expect(page.getByText("ISO/IEC 27001:2022").first()).toBeVisible();

  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "Nueva política" }).click();
  await page.getByRole("link", { name: "Leer una política aprobada" }).click();
  await page.getByLabel("Documento", { exact: true }).setInputFiles(file("politica.pdf", [
    "Política de seguridad de la información", "Versión: 2.1", "Aprobado por: Ana Ejemplo Pérez", "Fecha de aprobación: 04/05/2026", "1. Objeto", "Esta política protege la información.",
  ]));
  await expect(page.getByLabel("Versión")).toHaveValue("2.1");
  await page.getByLabel("Enlace al documento").fill("https://example.test/politica");
  await expectSound(page, "policy");
  await page.getByRole("button", { name: "Registrar la aprobación" }).click();
  await expect(page.getByText("Se ha registrado la versión 2.1 de «Política de seguridad de la información» como aprobada.")).toBeVisible();
});
