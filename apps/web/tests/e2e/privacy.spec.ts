import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

// Privacy registers through the real API (privacy-register spec).
async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

test("an organization keeps its processing record, a processor, an assessment, a request and a breach", async ({ page }) => {
  test.slow();
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`privacy-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con datos");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con datos");
  const org = new URL(page.url()).searchParams.get("org")!;
  const post = async (path: string, data: object) => {
    const response = await page.request.post(`/api/v1/orgs/${org}${path}`, { data, headers: { Origin: new URL(page.url()).origin } });
    expect(response.ok(), path).toBe(true);
    return response.json();
  };
  const supplier = await post("/suppliers", { name: "Example Payroll", service: "Payroll", criticality: "important", cloud: false, personal_data: true, review_months: 12 });
  await post(`/suppliers/${supplier.id}/documents`, { kind: "contract", title: "Contrato de encargo", starts_on: "2026-01-01", terms: [] });

  await page.goto(`/app/privacy?org=${org}`);
  await expect(page.getByText(/pending legal review/)).toBeVisible();
  await expectSound(page, "privacy, empty");
  await page.getByRole("link", { name: "New processing activity" }).first().click();
  await page.getByLabel("Name", { exact: true }).fill("Payroll");
  await page.getByLabel("Purpose").fill("Paying the staff");
  await page.getByLabel("Whose data it is").fill("Personas empleadas");
  await page.getByLabel("What data").fill("Nombre y cuenta bancaria");
  await page.getByLabel("Legal basis", { exact: true }).selectOption("art6_b");
  await page.getByLabel("Example Payroll").check();
  await expectSound(page, "new activity");
  await page.getByRole("button", { name: "Record the activity" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Payroll");
  await expect(page.getByText(/^Still to record: /)).toContainText("the contract of a processor");

  await page.getByRole("button", { name: "Check", exact: true }).click();
  const criteria = page.getByRole("group", { name: /AEPD list/ }).getByRole("checkbox");
  await criteria.nth(0).check();
  await criteria.nth(1).check();
  await expect(page.getByText(/2 criteria of the AEPD list/)).toBeVisible();
  await page.getByLabel("Your decision").selectOption({ label: "An assessment is needed" });
  await page.getByLabel("Why").fill("Se cumplen dos criterios.");
  await expectSound(page, "screening");
  await page.getByRole("button", { name: "Save the check" }).click();
  await page.getByRole("button", { name: "Write the assessment" }).click();
  await page.getByLabel("Description of the processing and its purposes").fill("Nóminas mensuales.");
  await page.getByLabel("Necessity and proportionality").fill("Solo los datos que exige la ley.");
  await page.getByLabel("Risk to people").fill("Acceso ajeno a las cuentas bancarias");
  await page.getByLabel("Likelihood").selectOption("medium");
  await page.getByLabel("Severity").selectOption("high");
  await page.getByLabel("Remaining risk").selectOption("high");
  await page.getByRole("button", { name: "Save the assessment" }).click();
  await expect(page.getByText("A high risk remains after the measures.")).toBeVisible();
  await page.getByLabel("Decision", { exact: true }).selectOption("consult");
  await page.getByLabel("Reasons").fill("No podemos bajar el riesgo.");
  await page.getByRole("button", { name: "Record the decision" }).click();
  await expect(page.getByText("Decision recorded as evidence.")).toBeVisible();
  await expectSound(page, "activity");

  await page.goto(`/app/supplier?org=${org}&id=${supplier.id}`);
  const personal = page.getByRole("region", { name: "Personal data" });
  await personal.getByRole("button", { name: "Record" }).click();
  await personal.getByLabel("Contract that covers it").selectOption({ label: "Contrato de encargo" });
  await personal.getByRole("checkbox").first().check();
  await expectSound(page, "supplier");
  await personal.getByRole("button", { name: "Save" }).click();
  await expect(personal.getByRole("button", { name: "Edit" })).toBeVisible();

  await page.goto(`/app/privacy?org=${org}`);
  await page.getByRole("button", { name: "Record a request" }).click();
  await page.getByLabel("Internal reference").fill("2026-001");
  await page.getByLabel("Right", { exact: true }).selectOption("erasure");
  await page.getByRole("button", { name: "Record the request" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2026-001");
  await expect(page.getByText(/^Answer by /).first()).toBeVisible();
  await expectSound(page, "request");
  await page.getByLabel("Outcome").selectOption("granted");
  await page.getByRole("button", { name: "Record the answer" }).click();
  await expect(page.getByText(/^Answered on /).first()).toBeVisible();

  const incident = await post("/incidents", { title: "Correo a quien no era", aware_at: new Date().toISOString(), significant: false, personal_data: true });
  await page.goto(`/app/incident?org=${org}&id=${incident.id}`);
  await page.getByRole("button", { name: "Document the breach" }).click();
  await page.getByLabel(/^Confidentiality/).check();
  await page.getByLabel("What happened", { exact: true }).fill("Se envió una nómina a otra persona.");
  await page.getByLabel("Risk to people").selectOption("unlikely");
  await page.getByLabel("Reasons for the assessment").fill("La persona la borró sin abrirla.");
  await expectSound(page, "breach form");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(/are stopped because the risk was assessed as unlikely/)).toBeVisible();
  await expectSound(page, "incident");

  await page.goto(`/app/privacy?org=${org}`);
  await page.getByRole("button", { name: "Confirm the record" }).click();
  await expect(page.getByText("Confirmation recorded as evidence.")).toBeVisible();
  await expectSound(page, "privacy");
  await page.goto(`/app/privacy-register?org=${org}`);
  await expect(page.getByRole("heading", { name: "Payroll" })).toBeVisible();
  await expectSound(page, "printable record");
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("button", { name: "Print or save as PDF" })).toBeHidden();
});
