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

test("a supplier answers a questionnaire without an account, and a person evaluates it, through the real API", async ({ page, browser }) => {
  test.setTimeout(120_000);
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`assessments-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización que pregunta");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización que pregunta");
  const org = new URL(page.url()).searchParams.get("org")!;

  // Write it from the template and leave three questions, one of them open.
  await page.goto(`/app/suppliers?org=${org}`);
  await page.getByRole("link", { name: "Questionnaires", exact: true }).click();
  await page.getByRole("link", { name: "New questionnaire" }).click();
  await page.getByRole("button", { name: "Use the template" }).click();
  await expect(page.getByRole("heading", { name: "16 questions" })).toBeVisible();
  for (const n of [16, 15, 14, 13, 12, 11, 10, 9, 8, 6, 4, 2, 1]) {
    await page.getByRole("button", { name: new RegExp(`^Question ${n} `) }).click();
    await page.getByRole("button", { name: `Remove question ${n}`, exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "3 questions" })).toBeVisible();
  await expectSound(page, "questionnaire editor");
  await page.getByRole("button", { name: /^Question 1 / }).click();
  await expectSound(page, "questionnaire editor, one question open");
  await page.getByRole("button", { name: "Save questionnaire" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Security of the service");

  // Send it.
  const today = Date.now();
  const response = await page.request.post(`/api/v1/orgs/${org}/suppliers`, { headers: { Origin: "https://localhost:3000" }, data: { name: "Example Cloud", service: "Email", criticality: "critical", cloud: true, personal_data: true, review_months: 12 } });
  const supplier = (await response.json()).id as string;
  await page.goto(`/app/supplier?org=${org}&id=${supplier}`);
  await page.getByRole("button", { name: "Send a questionnaire" }).click();
  await expectSound(page, "supplier, sending a questionnaire");
  await page.getByLabel("Answer date").fill(new Date(today + 7 * 86_400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Create link" }).click();
  const link = await page.getByLabel("Link for the supplier").inputValue();
  expect(link).toMatch(/\/supplier-questionnaire#token=[\w-]{43}$/);
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape"); // Chromium lets a page refuse only the first
  await expect(page.getByLabel("Link for the supplier")).toBeVisible(); // shown once: only its button takes it away
  await expectSound(page, "supplier with a link");
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("button", { name: "Send a questionnaire" })).toBeFocused();

  // The supplier, in another browser with no session.
  const guest = await (await browser.newContext()).newPage();
  const seen: string[] = [];
  guest.on("request", (r) => seen.push(r.url() + (r.headers().referer ?? "")));
  await guest.goto(link.replace(/^https?:\/\/[^/]+/, ""));
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Security of the service");
  expect(new URL(guest.url()).hash).toBe("");
  await expect(guest.getByText(/^Organización que pregunta asks you/)).toBeVisible();
  await expectSound(guest, "supplier page");
  await expect(guest.getByRole("link", { name: "Request access" })).toHaveCount(0);
  await guest.getByRole("group", { name: /second authentication factor/ }).getByLabel("No", { exact: true }).check();
  await guest.getByRole("group", { name: /encrypted in transit/ }).getByLabel("Partly").check();
  await guest.getByLabel("Full name").scrollIntoViewIfNeeded();
  await expect(guest.getByText("2 answered of 3")).toBeInViewport(); // the count stays while scrolling
  await guest.getByRole("button", { name: "Send answers" }).click(); // an explanation is missing: the browser stops it
  await expect(guest.getByLabel(/^Explain what is missing/)).toBeFocused();
  await guest.getByLabel(/^Explain what is missing/).fill("<b>Solo</b> en tránsito");
  await guest.reload();
  await expect(guest.getByLabel(/^Explain what is missing/)).toHaveValue("<b>Solo</b> en tránsito");
  await guest.getByRole("textbox", { name: /which countries/ }).fill("España");
  await guest.getByText("Add a comment or a document").first().click();
  await guest.getByLabel("Link (https)").first().fill("https://nube.example.test/plan.pdf");
  await guest.getByLabel("Full name").fill("Luis Gil");
  await guest.getByLabel("Email").fill("luis@nube.example.test");
  await guest.getByRole("button", { name: "Send answers" }).click();
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Answers sent");
  await guest.reload();
  await expect(guest.getByText(/has already been answered/)).toBeVisible();
  const token = link.split("token=")[1]!;
  expect(seen.filter((url) => url.includes(token))).toEqual([]);

  // Check, correct and evaluate.
  await page.reload();
  await page.getByRole("link", { name: "Security of the service" }).click();
  await expect(page.getByText("Exposure 4 × gaps 4 = 16 out of 16")).toBeVisible(); // (3 + 1,5) of 6: 75 %
  await expect(page.getByText("<b>Solo</b> en tránsito")).toBeVisible();
  await expect(page.getByRole("link", { name: "Document at nube.example.test" })).toBeVisible();
  await page.getByRole("button", { name: "Correct Question 1" }).click();
  await page.getByLabel("Value you accept").selectOption("yes");
  await expect(page.getByText("Exposure 4 × gaps 2 = 8 out of 16")).toBeVisible(); // 1,5 of 6: 25 %
  await expectSound(page, "assessment to evaluate");
  await page.getByLabel("Reason").fill("Lo vimos funcionando.");
  await page.getByRole("button", { name: "Add a follow-up Question 2" }).click();
  await page.getByLabel("What is missing").fill("Cifrado en reposo");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByLabel("Reason")).toHaveValue("Lo vimos funcionando."); // adding it keeps the correction
  await page.getByLabel("Outcome").selectOption("with_measures");
  await page.getByLabel("What happens if this supplier fails").fill("Sin correo.");
  await page.getByLabel("Measures agreed").fill("Cifrar en marzo.");
  await page.getByRole("button", { name: "Record the evaluation" }).click();
  await expect(page.getByText("Evaluation recorded as a supplier review and as evidence.")).toBeVisible();
  await expect(page.getByText("Accepted: Yes. Lo vimos funcionando.")).toBeVisible();
  await page.goto(`/app/supplier?org=${org}&id=${supplier}`);
  await expect(page.getByText("High risk").first()).toBeVisible();
  await expect(page.getByText("Cifrado en reposo")).toBeVisible();
  await expect(page.getByText("Impact if it fails: Sin correo.")).toBeVisible();

  // The risk register offers the supplier until a person records a risk that answers to it.
  await page.goto(`/app/risks?org=${org}`);
  await page.getByRole("button", { name: "Record risk of Example Cloud" }).click();
  await expect(page.getByLabel("Risk name")).toBeFocused();
  await expectSound(page, "risk register with a candidate");
  await page.getByLabel("Category").selectOption("operational");
  await page.getByRole("button", { name: "Record risk", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Risk of the supplier Example Cloud");
  await page.goto(`/app/risks?org=${org}`);
  await expect(page.getByRole("region", { name: "Risk table" })).toContainText("Example Cloud");
  await expect(page.getByText("High-risk suppliers not recorded")).toHaveCount(0);
});
