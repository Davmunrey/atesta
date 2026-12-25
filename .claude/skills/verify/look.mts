/**
 * Signs in to the verify stack and photographs pages at 1280 and 375 pixels, light and dark.
 * Prints console errors, failed requests and sideways scrolling: read it with the pictures.
 * Usage: node .claude/skills/verify/look.mts /app/framework?framework=ens_rd311_2022 [/other ...]
 * An /app path gets the demo organization's id. EMAIL=... signs in as someone else.
 */
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const { chromium } = createRequire(`${root}apps/web/package.json`)("@playwright/test");
const base = "http://localhost:3000";
const shots = `${root}.atesta-dev/verify/shots`;
const paths = process.argv.slice(2);
if (paths.length === 0) throw new Error("give at least one path");
mkdirSync(shots, { recursive: true });

const browser = await chromium.launch(process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {});
const page = await (await browser.newContext({ locale: "es-ES" })).newPage();
await page.goto(`${base}/auth/login?via=email&return_to=/app`);
await page.locator("input[name=email]").fill(process.env.EMAIL ?? "demo.responsable@example.test");
await page.locator("input[name=code]").fill("123456");
await page.getByRole("button").click();
await page.waitForURL(`${base}/app**`);
const me = await (await page.request.get(`${base}/api/v1/me`)).json();
const org: string | undefined = me.memberships[0]?.organization_id;

page.on("console", (m: { type(): string; text(): string }) => m.type() === "error" && console.log(`  console: ${m.text()}`));
page.on("pageerror", (e: Error) => console.log(`  page error: ${e.message}`));
page.on("response", (r: { status(): number; url(): string }) => r.status() >= 400 && console.log(`  ${r.status()} ${r.url()}`));

for (const path of paths) {
  const url = new URL(path, base);
  if (url.pathname.startsWith("/app") && org) url.searchParams.set("org", org);
  console.log(url.pathname + url.search);
  for (const [width, colorScheme] of [[1280, "light"], [1280, "dark"], [375, "light"], [375, "dark"]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto(url.href, { waitUntil: "networkidle" });
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) console.log(`  scrolls sideways at ${width}`);
    const file = `${shots}/${url.pathname.slice(1).replaceAll("/", "-") || "home"}-${width}-${colorScheme}.png`;
    await page.screenshot({ path: file, fullPage: true });
    console.log(`  ${file}`);
  }
}
await browser.close();
