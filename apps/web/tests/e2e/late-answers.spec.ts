import { type Locator, type Page, expect, test } from "@playwright/test";

// What arrives after the page is drawn never moves what a person is about to press (#700).

async function signIn(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`late-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.getByLabel("Nombre de la organización")).toBeVisible();
}

async function organization(page: Page) {
  await signIn(page);
  const response = await page.request.post("/api/v1/orgs", { data: { name: "Organización puntual" }, headers: { Origin: "https://localhost:3000" } });
  return (await response.json()).id as string;
}

/** Holds back every request whose address matches, until the returned function is called. */
async function hold(page: Page, address: RegExp) {
  let release = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route(address, async (route) => { await gate; await route.continue(); });
  return release;
}

/** Presses, lets what was held arrive, and only then lets go: the click counts if nothing moved. */
async function pressWhile(page: Page, target: Locator, arrives: () => Promise<void>) {
  const before = (await target.boundingBox())!;
  await page.mouse.move(before.x + before.width / 2, before.y + before.height / 2);
  await page.mouse.down();
  await arrives();
  expect(Math.abs((await target.boundingBox())!.y - before.y)).toBeLessThan(1);
  await page.mouse.up();
}

test("the page is drawn once its notices are known, so the trial notice pushes nothing down", async ({ page }) => {
  const org = await organization(page);
  const release = await hold(page, /\/trial$/);
  await page.goto(`/app/suppliers?org=${org}`);
  await expect(page.getByRole("link", { name: "Informe mensual" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Nuevo proveedor" })).toHaveCount(0);
  release();
  await expect(page.getByRole("button", { name: "Nuevo proveedor" })).toBeVisible();
  await expect(page.getByText(/^Prueba de 14 días/)).toBeVisible();
});

test("the menu is shown once its entries are known, and the page does not wait for it", async ({ page }) => {
  const org = await organization(page);
  for (const answer of [/\/record-use$/, /\/audit-questions$/]) {
    const release = await hold(page, answer);
    await page.goto(`/app/suppliers?org=${org}`);
    const open = page.getByRole("button", { name: "Nuevo proveedor" });
    await expect(open).toBeVisible();
    await expect(page.getByRole("link", { name: "Informe mensual" })).toHaveCount(0);
    await pressWhile(page, open, async () => {
      release();
      await expect(page.getByRole("link", { name: "Informe mensual" })).toBeVisible();
      await expect(page.getByText(/^Más registros/)).toBeVisible();
    });
    await expect(page.getByRole("dialog", { name: "Nuevo proveedor" })).toBeVisible();
    await page.unrouteAll({ behavior: "ignoreErrors" });
  }
});

test("no change of page takes the first press: the console runs no transition, the public site's lets it through (#709)", async ({ page, browserName }) => {
  const transitions = () => page.evaluate(() => [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules]).filter((rule) => rule.cssText.startsWith("@view-transition")).length);
  /** Through a link: a browser runs no transition for an address that is typed. */
  const follow = async (href: string) => {
    await page.evaluate((to) => { const link = Object.assign(document.createElement("a"), { href: to }); document.body.append(link); link.click(); }, href);
    await page.waitForURL((url) => url.pathname === href.split("?")[0]);
  };
  const org = await organization(page);
  await page.goto(`/app/report?org=${org}`);
  await follow(`/app/suppliers?org=${org}`);
  await expect(page.getByRole("button", { name: "Nuevo proveedor" })).toBeVisible();
  expect(await transitions()).toBe(0);

  // Chromium runs about two of every three, so three visits.
  for (let visit = 0; visit < 3; visit += 1) {
    await page.goto("/seguridad");
    await follow("/ens");
    if (browserName === "chromium") expect(await transitions()).toBe(1);
    const reached = await page.locator("main a.landing-cta").first().evaluate((cta) => { const { x, y } = cta.getBoundingClientRect(); return cta.contains(document.elementFromPoint(x + 20, y + 10)); });
    expect(reached, `visit ${visit}`).toBe(true);
  }
});

test("an incident is drawn once the panels above its actions are known", async ({ page }) => {
  const org = await organization(page);
  const made = await page.request.post(`/api/v1/orgs/${org}/incidents`, { headers: { Origin: "https://localhost:3000" },
    data: { title: "Caída del portal", aware_at: new Date().toISOString(), significant: false, personal_data: false } });
  expect(made.status()).toBe(201);
  const { id } = await made.json();
  const add = page.getByRole("button", { name: "Añadir la anotación" });
  for (const answer of [/\/breach$/, /\/privacy\/rules$/, /\/incidents\/exchanges$/, /\/authority-reports$/]) {
    const release = await hold(page, answer);
    const asked = page.waitForRequest(answer);
    await page.goto(`/app/incident?org=${org}&id=${id}`);
    await asked;
    await expect(page.getByRole("link", { name: "Informe mensual" })).toBeVisible();
    await expect(add).toHaveCount(0);
    release();
    await expect(add).toBeVisible();
    await page.unrouteAll({ behavior: "ignoreErrors" });
  }
});

test("the page is drawn with its typeface, which would move the text below, or without it after a while", async ({ page }) => {
  await signIn(page);
  const create = page.getByRole("button", { name: "Crear organización" });
  const release = await hold(page, /\.woff2$/);
  await page.goto("/app", { waitUntil: "commit" });
  await expect(page.getByText("Cargando")).toBeVisible();
  await expect(create).toHaveCount(0);
  release();
  await expect(create).toBeVisible();
  const drawn = (await create.boundingBox())!.y;
  await page.evaluate(() => document.fonts.ready.then(() => new Promise((done) => { requestAnimationFrame(done); })));
  expect((await create.boundingBox())!.y).toBe(drawn);

  await page.unrouteAll({ behavior: "ignoreErrors" });
  const never = await hold(page, /\.woff2$/);
  await page.goto("/app", { waitUntil: "commit" });
  await expect(create).toBeVisible({ timeout: 15_000 });
  never();
});
