import { expect, test } from "@playwright/test";
import { dossier } from "./fixtures";
import { expectPolished } from "@atesta/ui/e2e-polish";

/**
 * Public pages (ui-polish spec, #301): the public side meets the console's bar at a phone and a
 * laptop width, under light and dark emulation. Public pages are light only (landing-legal spec,
 * L4), so dark emulation must still render the light theme. Each page shares one header.
 */
const PAGES = ["/", "/producto", "/ens", "/marcos/iso-27001", "/marcos/nis2", "/marcos/dora", "/marcos/rgpd", "/seguridad", "/consultoras", "/simulacro", "/auditores", "/ayuda", "/contacto", "/estado", "/verificar", "/diagnostico", "/cookies", "/aviso-legal", "/privacidad", "/invite", "/training", "/supplier-questionnaire", "/training#token=not-a-real-token", "/unsubscribe", "/signin", "/signin?error=mfa_required", "/no-such-page"];

// One test per width and theme, side by side: together they are the longest check of the suite.
test.describe.configure({ mode: "parallel" });
for (const colorScheme of ["light", "dark"] as const) for (const width of [375, 1280, 1440]) {
  test(`every public page shares one frame and is polished at ${width} px, ${colorScheme}`, async ({ page }) => {
    test.setTimeout(120_000);
    const csp: string[] = [];
    page.on("console", (m) => { if (m.text().includes("Content Security Policy")) csp.push(m.text()); });
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width, height: 900 });
    for (const path of PAGES) {
      const where = `${path} ${width} ${colorScheme}`;
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 }), where).toHaveCount(1);
      await expect(page.locator("[role=status]:text-matches('Cargando')"), where).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Volver al inicio de Atesta" }), where).toBeVisible();
      await expect(page.locator("main#content"), where).toHaveCount(1);
      const theme = await page.evaluate(() => {
        const surface = document.querySelector(".public-surface")!;
        return { scheme: getComputedStyle(surface).colorScheme, background: getComputedStyle(surface).backgroundColor };
      });
      expect(theme, where).toEqual({ scheme: "light", background: "rgb(246, 247, 249)" });
      await expectPolished(page, where);
    }
    expect(csp).toEqual([]);
  });
}

test("a malformed training link reads as an invalid link, not a form error", async ({ page }) => {
  await page.goto("/training#token=not-a-real-token");
  await expect(page.getByRole("heading", { level: 1, name: "Formación no disponible" })).toBeVisible();
  await expect(page.locator("main").getByRole("alert")).toHaveText("Este enlace de formación no es válido. Pide uno nuevo a quien te lo envió.");
});

test("the dossier print view is polished at 375 and 1280 px", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`public-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Nombre de la organización").fill("Organización impresa");
  await page.getByRole("button", { name: "Crear organización" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización impresa");
  const org = new URL(page.url()).searchParams.get("org")!;
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/dossier", (route) => route.fulfill({ json: dossier }));
  await page.goto(`/app/dossier?org=${org}&framework=synthetic_alpha`);
  await expect(page.getByRole("heading", { name: "Resumen para dirección" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await expectPolished(page, `dossier print ${width}`);
  }
});

test("the header menus work by keyboard and Escape returns focus (A3)", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/docs/api");
  const producto = page.getByRole("button", { name: "Producto" });
  await producto.focus();
  await page.keyboard.press("Enter");
  await expect(producto).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("link", { name: /Autoevaluación/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(producto).toHaveAttribute("aria-expanded", "false");
  await expect(producto).toBeFocused();
});

test("the header steps aside on scroll down and returns on scroll up, never under reduced motion (A3)", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/");
  const header = page.locator(".public-site-header");
  // Scroll in steps until the listener (attached after hydration) has seen the direction.
  await expect.poll(async () => { await page.mouse.wheel(0, 400); await page.waitForTimeout(150); return header.getAttribute("data-hidden"); }, { timeout: 10_000 }).toBe("true");
  await expect.poll(async () => { await page.mouse.wheel(0, -200); await page.waitForTimeout(150); return header.getAttribute("data-hidden"); }, { timeout: 10_000 }).toBe("false");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  for (let i = 0; i < 4; i++) { await page.mouse.wheel(0, 400); await page.waitForTimeout(150); }
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(800);
  await expect(header).toHaveAttribute("data-hidden", "false");
});

test("the self-diagnosis goes from five answers to a list, on a phone and a laptop (A7, #686)", async ({ page }) => {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/ens");
    await page.getByRole("link", { name: "Ver cuáles me tocan" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("¿Qué medidas del ENS te tocan?");
    const questions = page.getByRole("radiogroup");
    await expect(questions).toHaveCount(5);
    for (const question of await questions.all()) await question.getByRole("radio", { name: "BAJO" }).check();
    await page.getByRole("link", { name: "Ver las 52 medidas" }).click();
    const title = page.getByRole("heading", { level: 2, name: "Te tocan 52 medidas de 73" });
    await expect(title).toBeInViewport();
    // The sticky header does not cover it.
    const [header, box] = [await page.locator(".public-site-header").boundingBox(), await title.boundingBox()];
    expect(box!.y).toBeGreaterThanOrEqual(Math.max(0, header!.y + header!.height));
    await expect(page.locator(".diagnosis-list li")).toHaveCount(52);
    // ALTO has the longest rules of the table: none runs over its measure's code.
    for (const question of await questions.all()) await question.getByRole("radio", { name: "ALTO" }).check();
    await expect(page.locator(".diagnosis-list li")).toHaveCount(73);
    const clipped = await page.locator(".diagnosis-list a").evaluateAll((els) => els.filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent));
    expect(clipped).toEqual([]);
    await expectPolished(page, `/diagnostico answered ${width}`);
  }
});

// One test per width: fifteen registers with an axe pass each take WebKit about half a minute.
for (const width of [375, 1280]) test(`each register of the landing is polished at ${width} px (A7, #685)`, async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width, height: 800 });
  await page.goto("/");
  for (const tab of await page.locator(".breadth").getByRole("tab").all()) {
    await tab.click();
    await expect(page.locator(".breadth").getByRole("tabpanel")).toHaveCount(1);
    await expectPolished(page, `${await tab.textContent()} ${width}`);
  }
});

test("a visitor answers a sample rehearsal by keyboard, on a phone and a laptop (A9, #722)", async ({ page }) => {
  const writes: string[] = [];
  page.on("request", (request) => { if (request.method() !== "GET") writes.push(request.url()); });
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/simulacro");
    await page.getByRole("link", { name: "Probar un simulacro" }).click();
    const questions = page.locator("#probar").getByRole("group");
    await expect(questions).toHaveCount(4);
    await questions.nth(0).getByRole("radio", { name: "Lo puedo enseñar" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(questions.nth(0).getByRole("radio", { name: "Me falta" })).toBeChecked();
    await questions.nth(3).getByRole("radio", { name: "Lo puedo enseñar" }).check({ force: true });
    await expect(page.locator("#probar").getByRole("status")).toContainText("Respondidas 2 de 4. Te falta 1.");
    await expectPolished(page, `/simulacro answered ${width}`);
    // The button leaves with the answers: the keyboard goes back to the first question.
    await page.getByRole("button", { name: "Empezar de nuevo" }).focus();
    await page.keyboard.press("Enter");
    await expect(questions.nth(0).getByRole("radio").first()).toBeFocused();
    await expect(page.locator("#probar").getByRole("radio", { checked: true })).toHaveCount(0);
  }
  expect(writes).toEqual([]);
});

test("a visitor reaches each framework's page from the menu, by keyboard (A8, #707)", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  for (const [name, heading] of [["ENS", /73 medidas/], ["ISO 27001", /ISO.27001/], ["NIS2", /NIS2/], ["DORA", /DORA/], ["RGPD", /RGPD/]] as const) {
    await page.goto("/");
    await page.getByRole("button", { name: "Normas" }).focus();
    await page.keyboard.press("Enter");
    await page.locator(".public-site-header").getByRole("link", { name: new RegExp(`^${name.replace(" ", ".")}`) }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
  }
});

test("the public header keeps to one row at every width, in both languages (#686)", async ({ page }) => {
  await page.goto("/diagnostico");
  for (const language of ["Español", "English"]) {
    await page.setViewportSize({ width: 1440, height: 800 });
    await page.getByRole("button", { name: language }).first().click();
    for (const width of [375, 768, 1024, 1100, 1200, 1216, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      expect((await page.locator(".public-site-header").boundingBox())!.height, `${language} ${width}`).toBeLessThan(100);
    }
  }
});
