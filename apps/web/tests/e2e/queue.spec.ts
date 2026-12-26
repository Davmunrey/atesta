import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

/** The queue as the way in (queue spec, issue 733), through the real API. */
const sound = async (page: Page, where: string) => {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), where).toBe(true);
  await settled(page);
  expect(await axeFaults(page), where).toEqual([]);
};
const shown = (page: Page) => expect(page.locator(".page-content")).toHaveAttribute("data-phase", "shown");

test("a person goes through their tasks without going back to the home", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 850 });
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`queue-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organization con cola");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organization con cola");
  const org = new URL(page.url()).searchParams.get("org")!;
  const origin = { Origin: new URL(page.url()).origin };
  const today = await page.evaluate(() => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" }));
  for (const [title, due_on] of [["Primera tarea", today], ["Segunda tarea", today], ["Tercera tarea", null]] as const) {
    const made = await page.request.post(`/api/v1/orgs/${org}/tasks`, { headers: origin, data: { title, detail: "", owner_user_id: (await (await page.request.get("/api/v1/me")).json()).id, due_on } });
    expect(made.ok(), await made.text()).toBe(true);
  }

  await page.goto(`/app/org?org=${org}`);
  await shown(page);
  const nav = page.getByRole("navigation", { name: "Organization sections" });
  const places = nav.getByRole("group", { name: "Places" });
  await expect(places.getByRole("button", { name: /Queue/ })).toHaveAttribute("aria-pressed", "true");
  await expect(nav.getByText("This week (2)")).toBeVisible();
  await expect(nav.getByText("Later (1)")).toBeVisible();
  await sound(page, "queue at home, 1280");

  await nav.getByRole("link", { name: /Primera tarea/ }).click();
  const bar = page.getByRole("complementary", { name: "Next in the queue" });
  await expect(bar).toContainText("Segunda tarea");
  const panel = page.getByRole("dialog");
  await panel.getByRole("button", { name: "Finish" }).click();
  await panel.getByLabel("What was done, or why it was dropped").fill("Done");
  await panel.locator("button[type=submit]").click();
  await expect(nav.getByRole("link", { name: /Primera tarea/ })).toHaveCount(0); // without a reload
  await expect(bar).toContainText("This task has left your queue.");
  await panel.getByRole("link", { name: "Next task" }).click(); // the panel is over the bar, and says it too
  await expect(nav.getByRole("link", { name: /Segunda tarea/ })).toHaveAttribute("aria-current", "page");
  await expect(bar).toContainText("Tercera tarea");
  await expect(page.getByRole("dialog")).toContainText("Segunda tarea");
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await nav.getByRole("link", { name: /Segunda tarea/ }).click(); // closed by mistake: the same link opens it again
  await expect(panel).toContainText("Segunda tarea");
  await page.keyboard.press("Escape");
  await sound(page, "a task from the queue, 1280");

  // On a phone the places are at the foot of the screen, and the home has the whole list.
  await page.setViewportSize({ width: 375, height: 812 });
  const foot = page.getByRole("navigation", { name: "Places" });
  await sound(page, "a task from the queue, 375");
  await foot.getByRole("link", { name: /Queue/ }).click();
  await shown(page);
  await expect(page.getByRole("main").getByRole("link", { name: "Tercera tarea" })).toBeVisible();
  await expect(bar).toHaveCount(0);
  await sound(page, "queue at home, 375");
  const audit = foot.getByRole("button", { name: "Audit" });
  await audit.click();
  await expect(nav.getByRole("link", { name: "Monthly report" })).toBeVisible();
  await expect(nav).toBeFocused();
  await sound(page, "the audit entries, 375");
  await page.keyboard.press("Escape");
  await expect(audit).toBeFocused();
  // The end of the page is above the bar.
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const [footer, tabs] = [await page.locator(".site-footer").boundingBox(), await foot.boundingBox()];
  expect(footer!.y + footer!.height).toBeLessThanOrEqual(tabs!.y + 1);

  // The page of records (part 2): on a phone from the foot of the screen, on a desktop from the menu.
  await foot.getByRole("link", { name: "Records" }).click();
  await shown(page);
  const table = page.getByRole("table", { name: "Records" });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Records");
  await expect(foot.getByRole("link", { name: "Records" })).toHaveAttribute("aria-current", "true");
  await expect(table.getByRole("rowheader", { name: "Not asked for yet" })).toBeVisible();
  await sound(page, "the records, 375");
  await page.setViewportSize({ width: 1280, height: 850 });
  await sound(page, "the records, 1280");
  await expect(nav.getByRole("link", { name: "All records" })).toHaveAttribute("aria-current", "page");
  await expect(nav.getByRole("link", { name: "Suppliers" })).toHaveCount(0);
  await table.getByRole("link", { name: "Suppliers" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Suppliers");
  await expect(nav.getByRole("link", { name: "Suppliers" })).toHaveAttribute("aria-current", "page");
  await nav.getByRole("link", { name: "All records" }).click();
  await expect(table).toBeVisible();
});
