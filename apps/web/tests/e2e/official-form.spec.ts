import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { blocked, form, row } from "../fixtures/official-form";

async function expectSound(page: Page, where: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const width of [375, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
      await settled(page);
      const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${width} ${colorScheme}`).toEqual([]);
    }
  }
}

// The e2e database has no catalog, so the form is an invented one; test_forms.py covers the API.
test("a blocked form is corrected in its template and then downloaded", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`form-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización con formulario");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con formulario");
  const org = new URL(page.url()).searchParams.get("org")!;

  let record = blocked;
  const base = "**/api/v1/orgs/*/frameworks/synthetic/form";
  await page.route(base, (route) => route.fulfill({ json: form }));
  await page.route(`${base}/rows`, (route) => route.fulfill({ json: record }));
  await page.route(`${base}/rows/r1`, (route) => {
    const { values } = route.request().postDataJSON() as { values: Record<string, string> };
    record = { rows: [{ ...row, values, shown: values }], findings: [] };
    return route.fulfill({ json: record });
  });
  await page.route(`${base}/package`, (route) => route.fulfill({ contentType: "application/zip", headers: { "content-disposition": 'attachment; filename="ES1.zip"' }, body: "zip" }));

  await page.goto(`/app/form?org=${org}&framework=synthetic`);
  await expect(page.getByRole("button", { name: "Descargar el archivo" })).toBeDisabled();
  await expectSound(page, "form");
  await page.getByRole("link", { name: "Proveedores", exact: true }).and(page.locator("td a")).click();
  await page.getByRole("button", { name: "Editar «Nube Ejemplo»" }).click();
  await expectSound(page, "template");
  const edit = page.locator(".official-form-edit");
  await edit.getByLabel("Código").fill("ES1");
  await edit.getByLabel("País").selectOption({ label: "España (ES)" });
  await edit.getByRole("button", { name: "Guardar" }).click();
  await expect(page.locator(".policy-row").getByText("ES1 · Nube Ejemplo", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Registro sintético" }).click();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Descargar el archivo" }).click()]);
  expect(download.suggestedFilename()).toBe("ES1.zip");
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic register");
});
