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

const nothing = { title: null, count: null, on: null, record_kind: null, record_id: null, control_key: null, item: null };

// This stack has no catalog, so the rehearsal is a fixture; the API tests run it on real records.
test("a rehearsal is started, answered and turned into a task", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`rehearsal-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización ensayada");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización ensayada");
  const org = new URL(page.url()).searchParams.get("org")!;

  await page.goto(`/app/rehearsals?org=${org}`);
  await expect(page.getByText("Todavía no hay simulacros.")).toBeVisible(); // the real API
  await page.getByRole("button", { name: "Empezar un simulacro" }).click();
  await expect(page.getByRole("link", { name: "Elegir marco" })).toBeVisible();

  const question = { id: "q1", requirement_code: "org.1", kind: "no_evidence", detail: nothing, answer: null as string | null, answered_at: null, action: null as object | null };
  const guide = { ...question, id: "q2", kind: "expected", detail: { ...nothing, item: { es: "Acta de aprobación de la política", en: "Minutes", ref: { guide: "Guía sintética", edition: "2026-04", section: "3.1", page: 12 } } } };
  const summary = { id: "r1", framework_key: "synthetic", framework_name: "Marco sintético", started_at: "2026-12-25T10:00:00Z", repeats_id: null, measures: 1, raised: 1, requests: 1, unanswered: 2, missing: 0, actions_open: 0, actions_closed: 0 };
  const one = () => ({ ...summary, sample: [{ code: "org.1", title_es: "Política de seguridad", title_en: null, reason: "group", implementation: "implemented" }], questions: [question, guide], no_longer_raised: [], not_checked_again: 0 });
  let started: unknown;
  await page.route("**/audit-rehearsals**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/answer")) question.answer = request.postDataJSON().answer;
    if (path.endsWith("/action")) question.action = { id: "x1", status: "open", owner_user_id: null, due_on: null };
    if (path.endsWith("/audit-rehearsals") && request.method() === "GET")
      return route.fulfill({ json: { frameworks: [{ key: "synthetic", name: "Marco sintético", measures: 73, rehearsed: 0 }], rehearsals: started ? [summary] : [] } });
    if (path.endsWith("/audit-rehearsals")) started = request.postDataJSON();
    return route.fulfill({ status: request.method() === "POST" ? 201 : 200, json: one() });
  });
  await page.reload();
  await page.getByRole("button", { name: "Empezar un simulacro" }).click();
  await expect(page.getByLabel("10", { exact: true })).toBeChecked();
  await expectSound(page, "start");
  await page.getByRole("button", { name: "Elegir la muestra" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Simulacro del /);
  expect(started).toEqual({ framework_key: "synthetic", size: 10 });

  const asked = page.getByRole("group", { name: "Está declarada como implantada y no tiene ninguna evidencia." });
  await expectSound(page, "rehearsal");
  await asked.getByRole("button", { name: "Me falta" }).click();
  await asked.getByRole("button", { name: "Crear tarea" }).click();
  await expect(page.getByLabel("Qué hay que corregir")).toHaveValue("Aportar la evidencia de org.1");
  await expectSound(page, "task");
  await page.getByRole("dialog").getByRole("button", { name: "Crear tarea" }).click();
  await expect(page.getByRole("link", { name: "Tarea", exact: true })).toHaveAttribute("href", /\/app\/plan\?org=.*&task=x1$/);

  await page.goto(`/app/rehearsals?org=${org}`);
  await expect(page.getByRole("region", { name: "Simulacros" })).toBeVisible();
  await expectSound(page, "list");
});
