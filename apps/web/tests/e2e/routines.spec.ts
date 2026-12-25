import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function createOrganization(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`routines-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con rutinas");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con rutinas");
  return new URL(page.url()).searchParams.get("org")!;
}

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

test("an access review is decided and closed, and a policy approved, through the real API", async ({ page }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/access-reviews?org=${org}`);
  await page.getByRole("button", { name: "Nueva revisión", exact: true }).click();
  await page.getByLabel("Nombre de la revisión").fill("Administradores Q4");
  await page.getByLabel("Sistema revisado").fill("Microsoft 365");
  await page.getByLabel("Cuentas", { exact: true }).fill("ana@example.test, Global admin\nbecario@example.test");
  await expect(page.getByText("2 cuentas listas")).toBeVisible();
  await expectSound(page, "access reviews");
  await page.getByRole("button", { name: "Empezar la revisión" }).click();
  await page.getByRole("link", { name: "Administradores Q4" }).click();
  await expect(page.getByRole("button", { name: "Cerrar y registrar" })).toBeDisabled();
  await page.getByRole("group", { name: "Decisión para ana@example.test" }).getByRole("button", { name: "Mantener" }).click();
  await page.getByRole("group", { name: "Decisión para becario@example.test" }).getByRole("button", { name: "Retirar" }).click();
  await expect(page.getByText("2 de 2 cuentas decididas")).toBeVisible();
  await expectSound(page, "access review");
  await page.getByRole("button", { name: "Cerrar y registrar" }).click();
  await expect(page.getByText(/^Cerrada el /)).toBeVisible();

  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "Nueva política", exact: true }).click();
  await page.getByLabel("En otro sitio, con un enlace").check();
  await page.getByLabel("Nombre de la política").fill("Política de seguridad");
  await page.getByLabel("Enlace al documento (https)").fill("https://example.test/politica.pdf");
  await page.getByRole("button", { name: "Añadir política" }).click();
  await expect(page.getByRole("region", { name: "Registro de políticas" }).getByText("Sin aprobar")).toBeVisible();
  await page.getByRole("button", { name: "Registrar aprobación" }).click();
  await page.getByLabel("Versión", { exact: true }).fill("1.0");
  await page.getByLabel("Aprobada por").fill("Comité de seguridad");
  await page.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(page.getByText(/^Versión 1.0, aprobada por Comité de seguridad/)).toBeVisible();
  await expectSound(page, "policies");
});

test("a policy goes from a template to an approved version, then changes and is retired", async ({ page }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "Usar plantilla «Política de control de acceso»" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Política de control de acceso");
  await expect(page.getByText("Se aplica a todas las cuentas y sistemas de Organización con rutinas")).toBeVisible();
  await expect(page.getByText("Completa los datos que faltan antes de aprobar.")).toBeVisible();
  await expectSound(page, "policy with gaps");
  const gaps = page.getByRole("region", { name: /Faltan \d+ datos por completar/ });
  for (const field of await gaps.getByRole("textbox").all()) await field.fill("Marta Gil");
  await gaps.getByRole("button", { name: "Completar el texto" }).click();
  await expect(gaps).toBeHidden();

  await page.getByRole("button", { name: "Aprobar", exact: true }).click();
  await page.getByLabel("Aprobada por").fill("Dirección");
  await page.getByLabel(/He leído este texto/).check();
  await page.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(page.getByText("En vigor")).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Descargar texto" }).click()]);
  const bytes = readFileSync(await file.path());
  await expect(page.getByText(`SHA-256 ${createHash("sha256").update(bytes).digest("hex")}`)).toBeVisible();

  await page.getByRole("button", { name: "Editar" }).click();
  const area = page.getByLabel("Texto de la política");
  await area.fill(`${await area.inputValue()}\n## Anexo\n\nTexto nuevo.\n`);
  await expectSound(page, "policy editor");
  await page.getByRole("button", { name: "Guardar texto" }).click();
  await expect(page.getByText(/^La versión 1.0 sigue en vigor/)).toBeVisible();
  await page.getByRole("button", { name: "Ver qué cambia" }).click();
  await expect(page.getByRole("region", { name: "Cambios desde la versión 1.0" }).getByText("Texto nuevo.")).toBeVisible();
  await expectSound(page, "policy changes");

  await page.getByRole("button", { name: "Retirar la política" }).click();
  await page.getByLabel("Motivo").fill("La sustituye otra");
  await page.getByRole("button", { name: "Retirar", exact: true }).click();
  await expect(page.getByText(/Motivo: La sustituye otra/)).toBeVisible();
  await page.goto(`/app/policies?org=${org}`);
  await expect(page.getByText("Aún no hay políticas registradas.")).toBeVisible();
  await expect(page.getByText("Retiradas (1)")).toBeVisible();
});

test("a training link is confirmed without an account, and an incident is recorded and closed", async ({ page, browser }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/training-campaigns?org=${org}`);
  await page.getByRole("button", { name: "Nueva formación", exact: true }).click();
  await page.getByLabel("Nombre de la formación").fill("Phishing 2026");
  await page.getByLabel("Enlace al material (https)").fill("https://example.test/phishing.pdf");
  await page.getByLabel("Fecha de cierre").fill(new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Crear y obtener el enlace" }).click();
  const link = await page.getByLabel("Enlace de la formación").inputValue();
  expect(link).toMatch(/\/training#token=[\w-]{20,}$/);
  await expectSound(page, "training");

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(link.replace(/^https?:\/\/[^/]+/, ""));
  await expect(guest.getByRole("heading", { name: "Phishing 2026" })).toBeVisible();
  expect(new URL(guest.url()).hash).toBe("");
  await expectSound(guest, "training link");
  await guest.getByLabel("Nombre y apellidos").fill("Ana Pérez");
  await guest.getByLabel("Correo electrónico").fill("ana@example.test");
  await guest.getByLabel("He leído el material").check();
  await guest.getByRole("button", { name: "Confirmar" }).click();
  await expect(guest.getByText("Gracias. Tu confirmación ha quedado registrada.")).toBeVisible();
  await guest.context().close();

  await page.reload();
  await page.getByRole("link", { name: "Phishing 2026" }).click();
  await expect(page.getByRole("cell", { name: "ana@example.test" })).toBeVisible();
  await page.getByRole("button", { name: "Cerrar y registrar" }).click();
  await expect(page.getByText(/^Cerrada el /)).toBeVisible();

  await page.goto(`/app/incidents?org=${org}`);
  await page.getByRole("button", { name: "Registrar un incidente", exact: true }).click();
  await page.getByLabel("Descripción breve").fill("Correo de phishing con enlace pulsado");
  await page.getByLabel("Afecta a datos personales").check();
  await expectSound(page, "incidents");
  await page.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Correo de phishing con enlace pulsado");
  await page.getByLabel("Nueva anotación").fill("Contraseña cambiada y sesiones revocadas.");
  await page.getByRole("button", { name: "Añadir la anotación" }).click();
  await expect(page.getByText("Contraseña cambiada y sesiones revocadas.")).toBeVisible();
  await expectSound(page, "incident");
  // No pack here runs a clock, so closing needs no confirmation (console-unification spec; unit-tested with one).
  await page.getByRole("button", { name: "Cerrar el incidente" }).click();
  await expect(page.getByText("Incidente cerrado. La evidencia se ha registrado en el control de gestión de incidentes.")).toBeVisible();
});
