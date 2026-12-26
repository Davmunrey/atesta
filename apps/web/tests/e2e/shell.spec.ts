import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

const run = Date.now().toString(36);
const owner = `owner-${run}@example.com`;
const guest = `guest-${run}@example.com`;
const org = `Acme ${run}`;

async function signIn(page: Page, email: string) {
  await page.waitForURL(/localhost:9000/);
  await page.fill("input[name=email]", email);
  await page.fill("input[name=code]", "123456");
  await page.click("button");
}

/** WCAG 2.1 AA (web-shell spec): no serious or critical axe violations. */
async function expectAccessible(page: Page, screen: string) {
  await settled(page);
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const serious = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.flatMap((v) => v.nodes.map((node) => `${v.id}: ${node.target.join(" ")}: ${node.failureSummary}`)), screen).toEqual([]);
}

function cspReports(page: Page): string[] {
  const reports: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) reports.push(message.text());
  });
  return reports;
}

test("sign in, create an org, invite, accept as a second user, change role, remove", async ({ browser }) => {
  const ownerPage = await (await browser.newContext({ locale: "en-GB" })).newPage();
  const ownerCsp = cspReports(ownerPage);
  await ownerPage.goto("/");
  await expectAccessible(ownerPage, "landing");
  await ownerPage.getByRole("link", { name: "Sign in" }).click();
  await signIn(ownerPage, owner);
  await expect(ownerPage.getByLabel("Organization name")).toBeVisible();
  await expectAccessible(ownerPage, "create organization");
  await ownerPage.getByLabel("Organization name").fill(org);
  await ownerPage.getByRole("button", { name: "Create organization" }).click();
  await expect(ownerPage.getByRole("heading", { name: org })).toBeVisible();
  const orgHome = ownerPage.url();
  await expectAccessible(ownerPage, "organization home");

  await ownerPage.getByRole("navigation", { name: "Organization sections" }).getByRole("button", { name: "Records" }).click();
  await ownerPage.getByRole("navigation", { name: "Organization sections" }).getByRole("link", { name: "Members", exact: true }).click();
  await ownerPage.getByRole("main").getByRole("link", { name: "Invitations" }).click();
  await ownerPage.getByLabel("Email").fill(guest);
  await ownerPage.getByRole("button", { name: "Invite" }).click();
  const link = await ownerPage.getByLabel("Invitation link").inputValue();
  await expect(ownerPage.getByText(/shown only once/)).toBeVisible();
  await expectAccessible(ownerPage, "invitations");

  const guestPage = await (await browser.newContext({ locale: "en-GB" })).newPage();
  const guestCsp = cspReports(guestPage);
  // Hold /me so the page stays put while we look at the address bar and storage; once
  // released, the route just lets every /me through.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await guestPage.route("**/api/v1/me", async (route) => {
    await held;
    await route.continue();
  });
  await guestPage.goto(link);
  await expect.poll(() => guestPage.evaluate(() => window.location.hash)).toBe("");
  const token = new URL(link).hash.slice("#token=".length);
  expect(await guestPage.evaluate(() => sessionStorage.getItem("atesta_invite:v1"))).toBe(token);
  release();
  await expect(guestPage.getByRole("heading", { name: `Join ${org}` })).toBeVisible();
  await expectAccessible(guestPage, "invitation before signing in");
  await guestPage.getByRole("link", { name: "Sign in to accept" }).click();
  await signIn(guestPage, guest);
  await guestPage.waitForURL("/invite");
  await expect(guestPage.getByRole("button", { name: "Accept invitation" })).toBeVisible();
  await expectAccessible(guestPage, "accept invitation");
  await guestPage.getByRole("button", { name: "Accept invitation" }).click();
  // The role is no longer repeated under the heading (workspace-ux spec); the guest lands in the
  // organization, and a member sees no invitations section.
  await guestPage.waitForURL("**/app/org**"); // the invitation page also names the organization
  await expect(guestPage.getByRole("heading", { name: org })).toBeVisible();
  await expect(guestPage.getByRole("link", { name: "Invitations", exact: true })).toHaveCount(0);
  expect(await guestPage.evaluate(() => sessionStorage.getItem("atesta_invite:v1"))).toBeNull();

  await ownerPage.goto(orgHome);
  await ownerPage.getByRole("navigation", { name: "Organization sections" }).getByRole("button", { name: "Records" }).click();
  await ownerPage.getByRole("navigation", { name: "Organization sections" }).getByRole("link", { name: "Members", exact: true }).click();
  const role = ownerPage.getByLabel(`Role of ${guest}`);
  await expect(role).toHaveValue("member");
  await expectAccessible(ownerPage, "members");
  await role.selectOption("admin");
  await expect(role).toHaveValue("admin");
  await ownerPage.reload();
  await expect(ownerPage.getByLabel(`Role of ${guest}`)).toHaveValue("admin");
  const row = ownerPage.locator("tr", { hasText: guest });
  await row.getByRole("button", { name: "Remove" }).click();
  await expect(ownerPage.getByText("They have no open work assigned to them.")).toBeVisible();
  await expectAccessible(ownerPage, "removing a member");
  await ownerPage.getByRole("button", { name: "Remove from the organization" }).click();
  await expect(row).toHaveCount(0);

  await guestPage.reload();
  await expect(guestPage.getByText("We could not find that, or you do not have access.")).toBeVisible();
  expect([...ownerCsp, ...guestCsp]).toEqual([]);
});

test("the site and the sign-in are in English, whatever the browser asks for (#731)", async ({ browser }) => {
  const context = await browser.newContext({ locale: "es-ES", ignoreHTTPSErrors: true });
  const page = await context.newPage();
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await page.getByRole("link", { name: "Sign in" }).click();
  await page.waitForURL(/localhost:9000/);
  expect((await context.cookies()).map(({ name }) => name)).not.toContain("atesta_locale");
  await context.close();
});

test("the policy blocks an injected inline script", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      (window as unknown as { violated: string }).violated = event.effectiveDirective;
    });
    const script = document.createElement("script");
    script.textContent = "window.pwned = true";
    document.body.append(script);
  });
  await expect.poll(() => page.evaluate(() => (window as unknown as { violated?: string }).violated)).toBe("script-src-elem");
  expect(await page.evaluate(() => (window as unknown as { pwned?: boolean }).pwned)).toBeUndefined();
});

test("security.txt is served where RFC 9116 says, as UTF-8 text, and has not expired", async ({ request }) => {
  const response = await request.get("/.well-known/security.txt");
  expect(response.status()).toBe(200);
  expect(response.headers()["content-type"]).toBe("text/plain; charset=utf-8");
  const body = await response.text();
  expect(body).toContain("Contact: mailto:security@atesta.cloud\n");
  const expires = /^Expires: (.+)$/m.exec(body)?.[1];
  expect(new Date(expires!).getTime()).toBeGreaterThan(Date.now());
});

test("security headers on every page; no referrer from /invite, /training, /report, /unsubscribe, /supplier-questionnaire or /evidence", async ({ request }) => {
  for (const path of ["/", "/app", "/invite", "/training", "/report", "/unsubscribe", "/supplier-questionnaire", "/evidence", "/no-such-page"]) {
    const response = await request.get(path);
    const headers = response.headers();
    expect(headers["content-security-policy"], path).toContain("frame-ancestors 'none'");
    expect(headers["content-security-policy"], path).not.toContain("unsafe-inline");
    expect(headers["x-content-type-options"], path).toBe("nosniff");
    expect(headers["strict-transport-security"], path).toContain("max-age=");
    expect(headers["referrer-policy"], path).toBe(["/invite", "/training", "/report", "/unsubscribe", "/supplier-questionnaire", "/evidence"].includes(path) ? "no-referrer" : "same-origin");
  }
  expect((await request.get("/no-such-page")).status()).toBe(404);
});

test("organization navigation, local fonts and long content work across sizes and themes", async ({ page }) => {
  test.setTimeout(120_000);
  const fonts: string[] = [];
  page.on("request", (request) => { if (request.resourceType() === "font") fonts.push(request.url()); });
  const reports = cspReports(page);
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).click();
  await signIn(page, `layout-${run}@example.test`);
  const longName = "Synthetic accessibility organization " + "x".repeat(100);
  await page.getByLabel("Organization name").fill(longName);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { name: longName })).toBeVisible();
  const home = page.url();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const width of [375, 768, 1280]) {
      await page.setViewportSize({ width, height: 850 });
      for (const name of ["Overview", "Members"]) {
        const nav = page.getByRole("navigation", { name: "Organization sections" });
        // Below 64rem the navigation is a drawer behind the menu button (console-shell spec).
        const tab = name === "Overview" ? "Queue" : "Records";
        const places = page.getByRole(width < 1024 ? "navigation" : "group", { name: "Places" });
        // Below 64rem the places are at the foot of the screen: Queue is the home and Records its page; the menu has the rest (queue spec).
        if (width < 1024 && name === "Overview") await places.getByRole("link", { name: tab }).click();
        else {
          if (width < 1024) {
            await places.getByRole("link", { name: tab }).click();
            await expect(page.getByRole("heading", { level: 1 })).toHaveText("Records");
            await page.getByRole("button", { name: "Show the menu" }).click();
          } else await places.getByRole("button", { name: tab }).click();
          await nav.getByRole("link", { name, exact: true }).click();
        }
        if (width < 1024) await page.getByRole("button", { name: "Show the menu" }).click();
        await expect(nav.getByRole("link", { name, exact: true })).toHaveAttribute("aria-current", "page");
        const title = name === "Overview" ? longName : name;
        await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
        // The route attribute can update before the browser applies its selected styles.
        const active = nav.getByRole("link", { name, exact: true });
        await expect(active).toHaveCSS("color", "rgb(29, 31, 34)");
        await expect(active).toHaveCSS("background-color", colorScheme === "dark" ? "rgb(135, 215, 190)" : "rgb(197, 239, 223)");
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${name} ${width} ${colorScheme}`).toBe(true);
        await expectAccessible(page, `${name} ${width} ${colorScheme}`);
        if (width < 1024) await page.getByRole("button", { name: "Hide the menu" }).click();
        if (name === "Members") {
          const table = page.getByRole("region", { name: "Members", exact: true });
          await expect(table).toHaveAttribute("tabindex", "0");
          await table.focus();
          await expect(table).toBeFocused();
        }
      }
    }
  }
  await page.goto(home);
  await expect(page.getByRole("heading", { name: longName })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  const type = await page.evaluate(async () => {
    await document.fonts.ready;
    return [document.body, document.querySelector("h1")!, document.querySelector(".topbar-brand")!].map((element) => {
      const family = getComputedStyle(element).fontFamily.split(",")[0]!.replaceAll('"', "").trim();
      return { family, loaded: [...document.fonts].some((font) => font.family.replaceAll('"', "") === family && font.status === "loaded") };
    });
  });
  // Console titles are interface text; the serif stays in the wordmark (console-redesign spec).
  expect(type[1]!.family).toBe(type[0]!.family);
  expect(type[2]!.family).not.toBe(type[0]!.family);
  expect(type.every(({ loaded }) => loaded)).toBe(true);
  expect(fonts.length).toBeGreaterThanOrEqual(2);
  expect(fonts.every((url) => new URL(url).origin === new URL(home).origin && new URL(url).pathname.endsWith(".woff2"))).toBe(true);
  expect(await page.getByRole("button", { name: "Account" }).evaluate((element) => getComputedStyle(element).transitionDuration)).toBe("0s");
  for (const path of ["/", "/no-such-page"]) {
    await page.goto(path);
    expect(await page.getByRole("main").evaluate((element) => getComputedStyle(element).colorScheme)).toBe("light");
  }
  expect(reports).toEqual([]);
});
