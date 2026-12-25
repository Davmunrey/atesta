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
  await page.getByLabel("Organization name").fill("Organización que lee");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización que lee");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("button", { name: "New supplier" }).click();
  await page.getByRole("link", { name: "Read a contract or certificate" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Read a document");
  await page.getByLabel("Document", { exact: true }).setInputFiles(file("certificado.pdf", [
    "CERTIFICADO", "Norma: ISO/IEC 27001:2022", "Entidad de certificación: Certifica Ejemplo, S.A.", "Organización certificada: Nube Ejemplo, S.L.",
    "Alcance: Alojamiento de correo y archivos para empresas.", "Fecha de emisión: 1 de marzo de 2026", "Fecha de caducidad: 28 de febrero de 2029",
  ]));
  await expect(page.getByText(/^It looks like a certificate\. We found 6 of 6 items/)).toBeVisible();
  await page.getByRole("button", { name: "Record a new supplier" }).click();
  await expect(page.getByLabel("Supplier name")).toHaveValue("Nube Ejemplo, S.L.");
  await page.getByLabel("Service it provides").fill("Correo y archivos");
  await page.getByLabel("Criticality").selectOption("critical");
  await page.getByRole("button", { name: "Add supplier" }).click();
  await expect(page.getByLabel("What it covers (optional)")).toHaveValue("Alojamiento de correo y archivos para empresas");
  await expect(page.getByText(/^Page 1: “.*28 de febrero de 2029/)).toBeVisible();
  await expectSound(page, "certificate");
  await page.getByRole("button", { name: "Add to Nube Ejemplo, S.L." }).click();
  await expect(page.getByText("Nube Ejemplo, S.L. now has “ISO/IEC 27001:2022” recorded.")).toBeFocused();
  await expectSound(page, "recorded");
  await page.getByRole("link", { name: "See Nube Ejemplo, S.L." }).click();
  await expect(page.getByText("ISO/IEC 27001:2022").first()).toBeVisible();

  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "New policy" }).click();
  await page.getByRole("link", { name: "Read an approved policy" }).click();
  await page.getByLabel("Document", { exact: true }).setInputFiles(file("politica.pdf", [
    "Política de seguridad de la información", "Versión: 2.1", "Aprobado por: Ana Ejemplo Pérez", "Fecha de aprobación: 04/05/2026", "1. Objeto", "Esta política protege la información.",
  ]));
  await expect(page.getByLabel("Version")).toHaveValue("2.1");
  await page.getByLabel("Link to the document").fill("https://example.test/politica");
  await expectSound(page, "policy");
  await page.getByRole("button", { name: "Record the approval" }).click();
  await expect(page.getByText("Version 2.1 of “Política de seguridad de la información” was recorded as approved.")).toBeVisible();
});
