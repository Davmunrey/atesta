import { type Locator, type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

// What arrives after the page is drawn never moves what a person is about to press (#700).

async function signIn(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`late-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.getByLabel("Organization name")).toBeVisible();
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
  await expect(page.getByRole("link", { name: "Integrations" })).toBeVisible();
  await expect(page.locator(".page-content")).toHaveCSS("visibility", "hidden");
  release();
  await expect(page.locator(".page-content")).toHaveCSS("visibility", "visible");
  await expect(page.getByText(/^The trial ends/)).toBeVisible();
  // On a phone the text takes several lines and the icon keeps its size (#752).
  await page.setViewportSize({ width: 390, height: 844 });
  expect((await page.locator(".notices .notice > svg").first().boundingBox())?.width).toBe(16);
});

test("the menu is shown once its entries are known, and the page does not wait for it", async ({ page }) => {
  const org = await organization(page);
  for (const answer of [/\/record-use$/, /\/audit-questions$/]) {
    const release = await hold(page, answer);
    await page.goto(`/app/suppliers?org=${org}`);
    const open = page.getByRole("button", { name: "New supplier" });
    await expect(open).toBeVisible();
    await expect(page.locator(".page-content")).toHaveCSS("visibility", "visible");
    await expect(page.getByRole("link", { name: "Integrations" })).toHaveCount(0);
    await pressWhile(page, open, async () => {
      release();
      await expect(page.getByRole("link", { name: "Integrations" })).toBeVisible();
      await expect(page.getByRole("link", { name: "All records" })).toBeVisible();
    });
    await expect(page.getByRole("dialog", { name: "New supplier" })).toBeVisible();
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
  await expect(page.getByRole("button", { name: "New supplier" })).toBeVisible();
  expect(await transitions()).toBe(0);

  // Chromium runs about two of every three, so three visits.
  for (let visit = 0; visit < 3; visit += 1) {
    await page.goto("/security");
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
  for (const answer of [/\/breach$/, /\/privacy\/rules$/, /\/incidents\/exchanges$/, /\/authority-reports$/]) {
    const release = await hold(page, answer);
    const asked = page.waitForRequest(answer);
    await page.goto(`/app/incident?org=${org}&id=${id}`);
    await asked;
    await expect(page.getByRole("link", { name: "Integrations" })).toBeVisible();
    await expect(page.locator(".page-content")).toHaveCSS("visibility", "hidden");
    release();
    await expect(page.locator(".page-content")).toHaveCSS("visibility", "visible");
    await page.unrouteAll({ behavior: "ignoreErrors" });
  }
});

test("a page is shown once everything it asks for on opening has answered, and a later answer hides nothing", async ({ page }) => {
  const org = await organization(page);
  const cases: [string, RegExp, string][] = [
    ["frameworks", /\/readiness$/, "Frameworks"], ["policies", /\/policies$/, "Policies"], ["governance", /\/meetings$/, "Governance"],
    ["privacy", /\/privacy\/requests$/, "Privacy"], ["integrations", /\/api-tokens$/, "Integrations"], ["settings", /\/brand$/, "Settings"],
  ];
  for (const [path, answer, title] of cases) {
    const release = await hold(page, answer);
    const asked = page.waitForRequest(answer);
    await page.goto(`/app/${path}?org=${org}`);
    await asked;
    const heading = page.locator(".page-content", { hasText: title });
    await expect(heading, path).toHaveCSS("visibility", "hidden");
    await expect(page.locator(".page-loading")).toBeVisible();
    await expect(heading, "out of reach of the keyboard").toHaveAttribute("inert");
    release();
    await expect(heading, path).toHaveCSS("visibility", "visible");
    await page.unrouteAll({ behavior: "ignoreErrors" });
  }
});

test("a panel that a link opens waits for its page, so nothing unseen holds the menu", async ({ page }) => {
  const org = await organization(page);
  const release = await hold(page, /\/plan$/);
  const asked = page.waitForRequest(/\/plan$/);
  await page.goto(`/app/plan?org=${org}&task=${crypto.randomUUID()}`);
  await asked;
  await expect(page.locator(".page-loading")).toBeVisible();
  await expect(page.locator("dialog[open]")).toHaveCount(0);
  release();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("the page is drawn with its typeface, which would move the text below, or without it after a while", async ({ page }) => {
  await signIn(page);
  const create = page.getByRole("button", { name: "Create organization" });
  const release = await hold(page, /\.woff2$/);
  await page.goto("/app", { waitUntil: "commit" });
  await expect(page.getByText("Loading…")).toBeVisible();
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

test("the way to the next task stays where it is while the rest of the page hears that this one is done", async ({ page }) => {
  const org = await organization(page);
  const owner_user_id = (await (await page.request.get("/api/v1/me")).json()).id;
  for (const title of ["First task", "Second task"])
    expect((await page.request.post(`/api/v1/orgs/${org}/tasks`, { headers: { Origin: "https://localhost:3000" }, data: { title, detail: "", owner_user_id, due_on: null } })).ok()).toBe(true);
  await page.goto(`/app/org?org=${org}`);
  await expect(page.locator(".page-content")).toHaveAttribute("data-phase", "shown");
  await page.getByRole("navigation", { name: "Organization sections" }).getByRole("link", { name: /First task/ }).click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("button", { name: "Finish" }).click();
  await panel.getByLabel("What was done, or why it was dropped").fill("Done");
  const release = await hold(page, /\/task-proposals$/);
  await panel.locator("button[type=submit]").click();
  const next = panel.getByRole("link", { name: "Next task" });
  await expect(next).toBeVisible();
  await settled(page);
  await pressWhile(page, next, async () => {
    const answered = page.waitForResponse(/\/task-proposals$/);
    release();
    await answered;
    await page.waitForTimeout(300);
  });
  await expect(panel).toContainText("Second task");
});
