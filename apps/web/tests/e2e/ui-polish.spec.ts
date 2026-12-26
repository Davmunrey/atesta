import { type Page, expect, test } from "@playwright/test";
import { expectPolished } from "@atesta/ui/e2e-polish";

/**
 * UI polish (ui-polish spec, #238 #239 #240): every console page with real records, at a phone and
 * a laptop width, light and dark. No axe violation of any impact, nothing scrolls sideways (inside
 * table regions too), no interface text under 13 px, standalone targets 44 px on a phone.
 */
async function seed(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`polish-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización de pulido");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de pulido");
  const org = new URL(page.url()).searchParams.get("org")!;
  const o = `/api/v1/orgs/${org}`;
  const call = async (path: string, data?: unknown) => {
    const response = await page.request.post(path, { data, headers: { Origin: "https://localhost:3000" } });
    expect(response.ok(), `${path} ${response.status()}`).toBe(true);
    return response.status() === 204 ? null : response.json();
  };
  const today = new Date().toISOString().slice(0, 10);
  const policy = await call(`${o}/policies`, { title: "Política de seguridad de la información", location_url: "https://example.com/p.pdf", review_months: 12 });
  await call(`${o}/policies/${policy.id}/approvals`, { version: "2.0", approver_name: "Comité de dirección", approved_on: today });
  await call(`${o}/policies`, { title: "Política de uso aceptable", location_url: "https://example.com/u.pdf", review_months: 12 });
  const review = await call(`${o}/access-reviews`, { title: "Administradores de Microsoft 365", system: "Microsoft 365", accounts: [
    { account: "administradora.global.de.la.organizacion@example.test", detail: "Global admin" }, { account: "becario@example.test", detail: "" }] });
  await call(`${o}/access-reviews/${review.id}/decisions`, { entry_id: review.entries[0].id, decision: "keep", note: "" });
  await call(`${o}/training-people`, { people: [{ full_name: "Ana Pérez García de la Vega", email: "ana.perez.garcia.de.la.vega@example.test", team: "Atención al cliente" }, { full_name: "Luis Gil", email: "luis@example.test", team: "" }] });
  const training = await call(`${o}/training-campaigns`, { title: "Concienciación sobre phishing", guides: ["phishing"], audience: "everyone", remind: "monthly", closes_on: new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10) });
  const incident = await call(`${o}/incidents`, { title: "Correo de phishing con enlace pulsado", aware_at: new Date(Date.now() - 3_600_000).toISOString(), significant: false, personal_data: true });
  await call(`${o}/incidents/${incident.id}/updates`, { kind: "note", note: "Contraseña cambiada y sesiones revocadas." });
  await call(`${o}/api-tokens`, { name: "Copias nocturnas", expires_in_days: 90, scopes: ["evidence:write"] });
  const supplier = await call(`${o}/suppliers`, { name: "Proveedor de nube con un nombre bastante largo", service: "Correo y archivos", criticality: "critical", cloud: true, personal_data: true, review_months: 12 });
  const questionnaire = await call(`${o}/supplier-questionnaires`, { title: "Seguridad del servicio", questions: [
    { kind: "control", text: "¿El acceso exige un segundo factor de autenticación?", topic: "Access", weight: 3, help: "Incluye el acceso remoto." }, { kind: "open", text: "¿En qué países están los datos?" }] });
  const send = () => call(`${o}/suppliers/${supplier.id}/assessments`, { questionnaire_id: questionnaire.id, answer_by: new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10) });
  const answered = await send();
  await call("/api/v1/supplier-assessment/answers", { token: new URL(answered.link).hash.replace("#token=", ""), full_name: "Luis Gil", email: "luis@example.test", answers: [
    { question: 1, value: "no", comment: "Previsto para marzo.", document_url: "https://proveedor.example.test/plan.pdf" }, { question: 2, comment: "España" }] });
  await call(`${o}/suppliers/${supplier.id}/followups`, { title: "Activar el segundo factor", assessment_id: answered.id, question: 1 });
  const waiting = await send();
  return { org, training: training.id as string, review: review.id as string, incident: incident.id as string, supplier: supplier.id as string, questionnaire: questionnaire.id as string, answered: answered.id as string, waiting: waiting.id as string };
}

// One test per width and theme, side by side: together they are one of the suite's longest checks.
test.describe.configure({ mode: "parallel" });
for (const colorScheme of ["light", "dark"] as const) for (const width of [375, 1280]) {
  test(`every console page is polished at ${width} px, ${colorScheme}`, async ({ page }) => {
    test.setTimeout(180_000); // up to 2 minutes in Firefox on a slow CI runner (#867)
    const csp: string[] = [];
    page.on("console", (m) => { if (m.text().includes("Content Security Policy")) csp.push(m.text()); });
    const { org, training, review, incident, supplier, questionnaire, answered, waiting } = await seed(page);
    const q = `org=${org}`;
    const pages = [
      "/app", `/app/org?${q}`, `/app/my-work?${q}`, `/app/frameworks?${q}`, `/app/report?${q}`,
      `/app/access-reviews?${q}`, `/app/access-review?${q}&id=${review}`, `/app/policies?${q}`, `/app/training-campaigns?${q}`, `/app/training-campaign?${q}&id=${training}`, `/app/training-people?${q}`,
      `/app/incidents?${q}`, `/app/incident?${q}&id=${incident}`, `/app/members?${q}`, `/app/invitations?${q}`,
      `/app/suppliers?${q}`, `/app/supplier?${q}&id=${supplier}`, `/app/supplier-questionnaires?${q}`, `/app/supplier-questionnaire?${q}`, `/app/supplier-questionnaire?${q}&id=${questionnaire}`,
      `/app/supplier-assessment?${q}&id=${answered}`, `/app/supplier-assessment?${q}&id=${waiting}`,
      `/app/activity?${q}`, `/app/integrations?${q}`, `/app/settings?${q}`, `/app/evidence-requests?${q}`, `/app/trust?${q}`,
    ];
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width, height: 900 });
    for (const path of pages) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator("[aria-busy=true], main [role=status]:text-matches('Loading')")).toHaveCount(0);
      await expectPolished(page, `${path} ${width} ${colorScheme}`);
    }
    expect(csp).toEqual([]);
  });
}

test("activity reads as sentences for management, never as codes or ids", async ({ page }) => {
  const { org } = await seed(page);
  await page.goto(`/app/activity?org=${org}`);
  const table = page.getByRole("region", { name: "Latest actions" });
  await expect(table.getByText("Created an integration token")).toBeVisible();
  // The action column: a label, then only readable identifiers (framework keys, requirement codes).
  const what = await table.locator("tbody td:nth-child(3)").allTextContents();
  expect(what.length).toBeGreaterThan(5);
  expect(what.filter((text) => /^[a-z_]+\.[a-z_]+|[0-9a-f]{8}-[0-9a-f]{4}-/.test(text))).toEqual([]);
});
