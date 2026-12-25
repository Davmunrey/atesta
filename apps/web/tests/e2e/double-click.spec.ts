import { type Page, expect, test } from "@playwright/test";

/** A double click on a form that creates something creates one, not two: the second click can arrive
 *  before React disables the button. Real API, so a second record would be a real one. */
async function sent(page: Page, path: RegExp, button: string) {
  const posts: string[] = [];
  const count = (request: { method: () => string; url: () => string }) => {
    if (request.method() === "POST" && path.test(new URL(request.url()).pathname)) posts.push(request.url());
  };
  page.on("request", count);
  const answered = page.waitForResponse((r) => r.request().method() === "POST" && path.test(new URL(r.url()).pathname));
  // Both clicks in one task, as a slow computer delivers them.
  await page.getByRole("button", { name: button, exact: true }).evaluate((el: HTMLButtonElement) => { el.click(); el.click(); });
  expect((await answered).status()).toBeLessThan(300);
  await page.waitForLoadState("networkidle");
  page.off("request", count);
  return posts.length;
}

test("a double click on a form creates one record", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`double-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  const requests: Record<string, number> = {};
  await page.getByLabel("Nombre de la organización").fill("Organización de un clic");
  requests.organization = await sent(page, /\/orgs$/, "Crear organización");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de un clic");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/access-reviews?org=${org}`);
  await page.getByRole("button", { name: "Nueva revisión" }).click();
  await page.getByLabel("Nombre de la revisión").fill("Administradores");
  await page.getByLabel("Sistema revisado").fill("Microsoft 365");
  await page.getByLabel("Cuentas", { exact: true }).fill("ana@example.test, Global admin");
  requests.accessReview = await sent(page, /\/access-reviews$/, "Empezar la revisión");

  await page.goto(`/app/training-campaigns?org=${org}`);
  await page.getByRole("button", { name: "Nueva formación" }).click();
  await page.getByLabel("Nombre de la formación").fill("Phishing");
  await page.getByLabel("Enlace al material (https)").fill("https://example.test/phishing.pdf");
  await page.getByLabel("Fecha de cierre").fill(new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10));
  requests.training = await sent(page, /\/training[\w-]*$/, "Crear y obtener el enlace");

  await page.goto(`/app/incidents?org=${org}`);
  await page.getByRole("button", { name: "Registrar un incidente" }).click();
  await page.getByLabel("Descripción breve").fill("Correo de phishing");
  requests.incident = await sent(page, /\/incidents$/, "Registrar");

  await page.goto(`/app/invitations?org=${org}`);
  await page.getByLabel("Correo electrónico").fill("ana@example.test");
  requests.invitation = await sent(page, /\/invitations$/, "Invitar");

  await page.goto(`/app/integrations?org=${org}`);
  await page.getByRole("button", { name: "Nuevo token" }).click();
  await page.getByLabel("Nombre").first().fill("GitHub Actions");
  await page.getByRole("dialog", { name: "Nuevo token" }).getByRole("checkbox", { name: "Registrar evidencias" }).check();
  requests.token = await sent(page, /\/api-tokens$/, "Crear el token");

  expect(requests).toEqual({ organization: 1, accessReview: 1, training: 1, incident: 1, invitation: 1, token: 1 });
});
