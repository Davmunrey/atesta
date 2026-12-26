import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

const LAW = "https://www.boe.es/buscar/act.php?id=BOE-A-2022-7191";
const pending = {
  acts: [{ title: "Ley sintética de seguridad", title_language: "es", url: LAW, frameworks: ["Framework"], checked_through: "2026-02-15" }],
  unwatched: ["Otro framework"],
  changes: [{
    id: "11111111-1111-5111-8111-111111111111", act_title: "Ley sintética de seguridad", act_language: "es", act_url: LAW, title: "Ley sintética que la modifica", title_language: "es", url: LAW,
    published_on: "2026-02-10", in_force_on: "2026-03-01", provisions: [{ name: "Artículo 12", change: "amended", url: `${LAW}#a1-4`, in_force_on: null }],
    frameworks: [{ framework_key: "fw", framework_name: "Framework", requirements: [{ code: "r.1", title_es: "Measure uno", title_en: null, state: "implemented" }, { code: "r.2", title_es: "Measure dos", title_en: null, state: null }] }],
    affected: "listed", pending: true, reviews: [],
  }],
};

// Regulatory watch (law-watch spec). This suite's database imports no framework, so the real API
// answers with the empty state. The pending change is a stand-in answer, to check the page itself;
// apps/api/tests/db/test_law_changes.py covers that answer on a real Postgres.
test("the regulatory changes page is reachable and sound, empty and with a change to review", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`laws-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización vigilante");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización vigilante");

  const org = new URL(page.url()).searchParams.get("org")!;
  await page.goto(`/app/law-changes?org=${org}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Regulatory changes");
  await expect(page.getByText("None of your frameworks relies on a law that Grulla watches.")).toBeVisible();
  await expectSound(page, "empty");

  await page.route("**/law-changes", (route) => route.fulfill({ json: pending }));
  await page.goto(`/app/frameworks?org=${org}`);
  await page.getByRole("link", { name: "See regulatory changes" }).click();
  await expect(page.getByText("1 regulatory change to review.")).toBeVisible();
  await page.getByText("2 measures may be affected · Framework").click();
  await expect(page.getByText("Measure dos")).toBeVisible();
  await page.getByLabel("Decision").selectOption("action_needed");
  await expect(page.getByLabel("What has to be done")).toHaveAttribute("required", "");
  await expectSound(page, "pending");
});
