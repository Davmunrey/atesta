import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { framework } from "../fixtures/framework";

/** The ENS journey with only the keyboard (keyboard-and-screen-reader spec, #626). Synthetic pack. */
const requirements = framework.requirements.filter((r) => r.in_current_catalog);
const detail = { ...framework, snapshot: null, requirements };
const base = "**/api/v1/orgs/*/frameworks/synthetic_alpha";

async function open(page: Page) {
  const state = {
    framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2",
    axes: { tier: { keys: [], levels: ["LOW", "MID", "HIGH"] } }, groups_es: [], term_labels: [], profiles: [], scope_guide: null,
    scope: { axis_values: { tier: "LOW" }, decided_by: "u", decided_at: "2026-11-22T10:00:00Z" }, review: null,
    items: requirements.map((r) => ({ code: r.code, title_es: r.title_es!, title_en: null, selection_basis: null,
      proposal: { decision: "applies", rule: "aplica", level: "LOW" }, assessment: null as null | Record<string, unknown>, assignment: null })),
  };
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`keyboard-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.keyboard.press("Enter");
  await page.getByLabel("Nombre de la organización").fill("Organización de ejemplo");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de ejemplo");
  await page.route(base, (route) => route.fulfill({ json: detail }));
  await page.route(`${base}/register`, (route) => route.fulfill({ json: state }));
  await page.route(`${base}/scope`, (route) => route.fulfill({ status: 201, json: state.scope }));
  await page.route(`${base}/register/*`, (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: [] });
    const code = decodeURIComponent(new URL(route.request().url()).pathname.split("/").at(-1)!);
    const saved = { ...route.request().postDataJSON(), recorded_by: "u", recorded_at: "2026-11-22T10:05:00Z" };
    state.items = state.items.map((i) => (i.code === code ? { ...i, assessment: saved } : i));
    return route.fulfill({ status: 201, json: saved });
  });
  const org = new URL(page.url()).searchParams.get("org")!;
  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha`);
  await expect(page.locator("details.requirement-row").first()).toBeVisible();
  return org;
}

/** Enter on a control, reached as a keyboard user leaves it: focused, not clicked. */
async function enter(page: Page, control: ReturnType<Page["locator"]>) {
  await control.focus();
  await page.keyboard.press("Enter");
}

test("assessing a measure never loses the place, and says it was saved", async ({ page }) => {
  await open(page);
  const code = requirements[0]!.code;
  const row = page.locator(`details[id="req-${code}"]`);
  await enter(page, row.locator("summary").first());
  await enter(page, row.getByRole("button", { name: "Evaluar esta medida" }));
  await expect(row.getByRole("radio", { name: "Aplica", exact: true })).toBeFocused();
  await enter(page, row.getByRole("button", { name: "Cancelar" }));
  await expect(row.getByRole("button", { name: "Evaluar esta medida" })).toBeFocused();
  await page.keyboard.press("Enter");
  await row.getByLabel("Implantación", { exact: true }).selectOption("implemented");
  await enter(page, row.getByRole("button", { name: "Guardar", exact: true }));
  await expect(page.locator("[data-announcer]")).toHaveText(`${code}: evaluación guardada.`);
  await expect(row.locator(".assessment-card > div > [data-opens-form]")).toBeFocused();

  // The owner of the measure and the scope keep the place too.
  await enter(page, row.getByRole("button", { name: "Cambiar", exact: true }));
  await expect(row.getByLabel("Responsable")).toBeFocused();
  await enter(page, row.getByRole("button", { name: "Cancelar" }));
  await expect(row.getByRole("button", { name: "Cambiar", exact: true })).toBeFocused();
  const scope = page.getByRole("button", { name: /^Alcance/ });
  await enter(page, scope); // its detail opens at the side (less-text spec)
  await enter(page, page.getByRole("button", { name: "Cambiar alcance" }));
  await expect(page.getByLabel("tier")).toBeFocused();
  await enter(page, page.getByRole("button", { name: "Guardar alcance" }));
  await expect(page.locator("[data-announcer]")).toHaveText("Alcance guardado.");
  await expect(page.getByRole("button", { name: "Cambiar alcance" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(scope).toBeFocused();
});

test("a saved measure that leaves the list, a link to one and a new page all keep focus", async ({ page }) => {
  const org = await open(page);
  const code = requirements[0]!.code;
  const row = page.locator(`details[id="req-${code}"]`);
  await enter(page, page.getByRole("button", { name: /^Pendientes/ }));
  await enter(page, row.locator("summary").first());
  await enter(page, row.getByRole("button", { name: "Evaluar esta medida" }));
  await row.getByLabel("Implantación", { exact: true }).selectOption("implemented");
  await enter(page, row.getByRole("button", { name: "Guardar", exact: true }));
  await expect(row).toHaveCount(0);
  await expect(page.locator("#requirements-heading")).toBeFocused();

  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha#req-${encodeURIComponent(requirements[1]!.code)}`);
  await page.reload();
  await expect(page.locator(`details[id="req-${requirements[1]!.code}"] > summary`)).toBeFocused();

  await enter(page, page.getByRole("main").getByRole("link", { name: "Marcos", exact: true }));
  await page.waitForURL(/\/app\/frameworks/);
  await expect(page.getByRole("main")).toBeFocused();
  await expect(page).toHaveTitle("Marcos · Atesta");
  // A heading with two spaces together: the browser reads its title back with one, and the page must not hang on it.
  await page.evaluate(() => { document.querySelector("h1")!.textContent = "Marcos  y  más"; });
  await expect(page).toHaveTitle("Marcos y más · Atesta");
  await page.evaluate(() => { document.querySelector("h1")!.textContent = "Marcos"; });
  await expect(page).toHaveTitle("Marcos · Atesta");
  // What a screen reader says on arrival.
  expect(await page.evaluate(() => document.querySelector("next-route-announcer")?.shadowRoot?.textContent)).toBe("Marcos · Atesta");
});

test("axe finds nothing on the journey with every rule on", async ({ page }) => {
  const org = await open(page);
  for (const path of ["/app/org", "/app/frameworks", "/app/framework?framework=synthetic_alpha", "/app/my-work", "/app/incidents", "/app/suppliers", "/app/report", "/app/activity"]) {
    await page.goto(`${path}${path.includes("?") ? "&" : "?"}org=${org}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((v) => `${v.id} ${v.nodes[0]?.target}`), path).toEqual([]);
  }
});
