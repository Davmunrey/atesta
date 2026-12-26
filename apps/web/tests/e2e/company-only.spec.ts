import { type Page, expect, test } from "@playwright/test";
import { expectPolished } from "@atesta/ui/e2e-polish";

/**
 * An organization that lets in only Microsoft or Google accounts (company-sign-in spec, issue 846):
 * the owner's panel and what an account with email and password sees. The local server offers no
 * provider, so its answers are patched; the server's own rules are in test_company_only.py.
 */
async function signUp(page: Page): Promise<string> {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`company-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización de prueba S.L.");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de prueba S.L.");
  return new URL(page.url()).searchParams.get("org")!;
}

async function patchMe(page: Page, sign_in: string, only: () => boolean) {
  await page.route("**/api/v1/me", async (route) => {
    const body = await (await route.fetch()).json();
    body.memberships = body.memberships.map((m: Record<string, unknown>) => ({ ...m, company_sign_in_only: only() }));
    await route.fulfill({ json: { ...body, sign_in } });
  });
}

async function everyView(page: Page, where: string) {
  for (const [width, scheme] of [[1280, "light"], [375, "light"], [1280, "dark"], [375, "dark"]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: scheme });
    await expectPolished(page, `${where} ${width} ${scheme}`);
  }
}

test("an owner reads who is left out, requires a company account and accepts every way again", async ({ page }) => {
  const org = await signUp(page);
  let only = false;
  await patchMe(page, "microsoft", () => only);
  await page.route("**/auth/providers", (route) => route.fulfill({ json: { microsoft: true, google: true } }));
  await page.route("**/api/v1/orgs/*/company-sign-in", (route) => {
    only = route.request().postDataJSON().company_sign_in_only;
    return route.fulfill({ json: { company_sign_in_only: only } });
  });
  await page.goto(`/app/settings?org=${org}`);
  await page.getByRole("button", { name: "Require Microsoft or Google", exact: true }).click();
  const panel = page.getByRole("dialog", { name: "Require Microsoft or Google" });
  await expect(panel.getByText(/1 person signs in with an email and a password/)).toBeVisible();
  await everyView(page, "who is left out");
  await panel.getByRole("button", { name: "Require it now", exact: true }).click();
  await expect(panel).toHaveCount(0);
  await expect(page.getByText("Only people who sign in with Microsoft or Google can enter.")).toBeVisible();
  await everyView(page, "required");
  await page.getByRole("button", { name: "Accept every way to sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Require Microsoft or Google", exact: true })).toBeVisible();
});

test("an account with email and password sees why it cannot enter, on every page", async ({ page }) => {
  const org = await signUp(page);
  await patchMe(page, "email", () => true);
  for (const path of ["org", "frameworks", "settings"]) {
    await page.goto(`/app/${path}?org=${org}`);
    await expect(page.getByRole("heading", { level: 1, name: "Sign in with Microsoft or Google" })).toBeVisible();
  }
  await expect(page.getByRole("navigation", { name: "Organization sections" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Sign out and choose another way" })).toHaveAttribute("href", "/auth/logout");
  await everyView(page, "left out");
  await page.getByRole("button", { name: "Leave the organization", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
});
