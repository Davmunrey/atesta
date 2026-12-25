import AxeBuilder from "@axe-core/playwright";
import { type Browser, type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

async function signIn(browser: Browser, email: string) {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(email);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.waitForURL(/\/app/);
  return page;
}

async function post(page: Page, path: string, data: object) {
  const response = await page.request.post(path, { data, headers: { Origin: "https://localhost:3000" } });
  expect(response.status(), path).toBeLessThan(300);
  return response.json();
}

async function expectSound(page: Page, where: string) {
  for (const [width, colorScheme] of [[375, "light"], [375, "dark"], [1280, "light"], [1280, "dark"]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id), `${where} ${width} ${colorScheme}`).toEqual([]);
  }
}

// Apart from the journey below: Firefox needs over the minute a test has for both together.
test("the plan and its side panel are accessible at every width, light and dark", async ({ browser }) => {
  const id = crypto.randomUUID();
  const owner = await signIn(browser, `plan-${id}@example.test`);
  const org = (await post(owner, "/api/v1/orgs", { name: "Organización con plan" })).id as string;
  await post(owner, `/api/v1/orgs/${org}/policies`, { title: "Uso aceptable", locale: "es" });
  const due_on = new Date(Date.now() + 20 * 864e5).toISOString().slice(0, 10);
  await post(owner, `/api/v1/orgs/${org}/tasks`, { title: "Pedir el informe de copias", due_on });
  await owner.goto(`/app/plan?org=${org}`);
  await expect(owner.getByRole("button", { name: /Pedir el informe de copias/ })).toBeVisible();
  await expectSound(owner, "plan");
  await owner.getByRole("button", { name: /Uso aceptable/ }).click();
  await expect(owner.getByRole("dialog", { name: "Política sin aprobar" })).toBeVisible();
  await expectSound(owner, "panel");
});

test("a task goes from who gives it to who does it, by keyboard, through the real API", async ({ browser }) => {
  const id = crypto.randomUUID();
  const owner = await signIn(browser, `plan-${id}@example.test`);
  const org = (await post(owner, "/api/v1/orgs", { name: "Organización con plan" })).id as string;
  const emails = { ana: `ana-${id}@example.test`, leo: `leo-${id}@example.test` };
  const people: Record<string, Page> = {};
  for (const [name, email] of Object.entries(emails)) {
    const { accept_link } = await post(owner, `/api/v1/orgs/${org}/invitations`, { email, role: "member" });
    people[name] = await signIn(browser, email);
    await post(people[name]!, "/api/v1/invitations/accept", { token: accept_link.split("token=")[1] });
  }
  await post(owner, `/api/v1/orgs/${org}/policies`, { title: "Uso aceptable", locale: "es" });

  // The owner gives Ana a task, with the keyboard alone.
  await owner.goto(`/app/plan?org=${org}`);
  await expect(owner.getByRole("button", { name: /Uso aceptable/ })).toBeVisible();
  await owner.getByRole("button", { name: "Nueva tarea" }).press("Enter");
  await owner.keyboard.type("Pedir el informe de copias");
  const form = owner.getByRole("form", { name: "Nueva tarea" });
  await form.getByLabel("Responsable").selectOption({ label: emails.ana });
  const due = new Date(Date.now() + 20 * 864e5).toISOString().slice(0, 10);
  await form.getByLabel("Fecha límite").fill(due);
  await form.getByRole("button", { name: "Guardar" }).press("Enter");
  await expect(owner.getByRole("dialog")).toHaveCount(0);
  await expect(owner.getByRole("region", { name: emails.ana }).getByRole("button", { name: /Pedir el informe de copias/ })).toBeVisible();

  // And puts Leo in charge of the policy.
  await owner.getByRole("button", { name: /Uso aceptable/ }).click();
  const record = owner.getByRole("dialog", { name: "Política sin aprobar" });
  await record.getByLabel("Responsable").selectOption({ label: emails.leo });
  await record.getByRole("button", { name: "Guardar" }).click();
  await expect(owner.getByRole("region", { name: emails.leo }).getByRole("button", { name: /Uso aceptable/ })).toBeVisible();

  // Ana finds it in her work and hands it to Leo.
  const ana = people.ana!;
  await ana.goto(`/app/my-work?org=${org}`);
  await expect(ana.getByRole("link", { name: /Uso aceptable/ })).toHaveCount(0); // it is Leo's now
  await ana.getByRole("link", { name: "Pedir el informe de copias" }).click();
  await ana.getByRole("button", { name: /^Pasar a otra persona/ }).click();
  await ana.getByLabel("Responsable", { exact: true }).selectOption({ label: emails.leo });
  await ana.getByLabel("Nota (opcional)").fill("Lo lleva sistemas");
  await ana.getByRole("button", { name: "Pasar a otra persona" }).click();
  await expect(ana.getByText("Lo lleva sistemas").first()).toBeVisible();
  await expect(ana.getByRole("button", { name: /^Terminar/ })).toHaveCount(0);

  // Leo finishes it, and it leaves everybody's plan.
  const leo = people.leo!;
  await leo.goto(`/app/my-work?org=${org}`);
  await expect(leo.getByRole("link", { name: /Uso aceptable/ })).toBeVisible();
  await leo.getByRole("link", { name: "Pedir el informe de copias" }).click();
  await expect(leo.getByText("Lo lleva sistemas").first()).toBeVisible(); // why it is his now
  await leo.getByRole("button", { name: /^Terminar/ }).click();
  await leo.getByLabel("Qué se hizo, o por qué se descarta").fill("Recibido");
  await leo.getByRole("button", { name: "Terminar" }).click();
  await expect(leo.getByText("Hecha", { exact: true })).toBeVisible();
  await owner.goto(`/app/plan?org=${org}`);
  await expect(owner.getByRole("button", { name: /Uso aceptable/ })).toBeVisible();
  await expect(owner.getByRole("button", { name: /Pedir el informe/ })).toHaveCount(0);
});
