import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function expectSound(page: Page, where: string) {
  for (const colorScheme of ["light", "dark"] as const) for (const width of [375, 1280]) {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${colorScheme} ${width}`).toEqual([]);
  }
}

// The real API against a stand-in for the provider (devtools/fake_ai.py). There is no catalog in this stack, so the points of
// an audit are tested in ai-drafts.test.tsx and on the API.
test("an owner turns drafts on, and a policy section and a client's answer start from one that nobody saved", async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`ai-drafts-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con borradores");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con borradores");
  const org = new URL(page.url()).searchParams.get("org")!;
  const post = async (path: string, data: object) => {
    const response = await page.request.post(`/api/v1/orgs/${org}${path}`, { data, headers: { Origin: "https://localhost:3000" } });
    expect(response.status(), path).toBe(201);
    return response.json();
  };
  const policy = await post("/policies", { title: "Copias de seguridad" });
  await post(`/policies/${policy.id}/texts`, { based_on: 0, body: "## Copias\n\nHacemos copias de seguridad cada noche.\n\n## Pruebas\n\nLas restauraciones se prueban cada mes.\n" });
  await post(`/policies/${policy.id}/approvals`, { version: "1", approver_name: "Marta Ejemplo", approved_on: "2026-01-15", text_number: 1 });

  // Off until the owner says so.
  await page.goto(`/app/policy?org=${org}&id=${policy.id}`);
  await expect(page.getByRole("heading", { name: "Pruebas" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Draft a section with AI", exact: true })).toHaveCount(0);
  await page.goto(`/app/settings?org=${org}`);
  await page.getByRole("button", { name: "Turn on", exact: true }).click();
  await expect(page.getByText("Used this month: 0% of the limit.")).toBeVisible();
  await expectSound(page, "settings");

  await page.goto(`/app/policy?org=${org}&id=${policy.id}`);
  await page.getByRole("button", { name: "Draft a section with AI", exact: true }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel("Section").selectOption({ label: "Copias" });
  await panel.getByLabel("What it must say (optional)").fill("Incluye las copias de los portátiles.");
  await panel.getByRole("button", { name: "Write a draft", exact: true }).click();
  await expect(panel.getByRole("region", { name: "Draft by AI" })).toBeFocused();
  await panel.getByText(/See the/).click();
  await expectSound(page, "policy draft");
  await panel.getByRole("button", { name: "Open it in the editor", exact: true }).click();
  await expect(page.getByLabel("Policy text")).toHaveValue(/## Pruebas\n\nLas restauraciones/); // the rest stays
  await expect(page.getByText("Text 2", { exact: true })).toHaveCount(0);

  const asked = await post("/client-questionnaires/pasted", { client: "Cliente SA", title: "Alta", lang: "es", questions: "¿Hacen copias de seguridad cada noche?" });
  page.on("dialog", (d) => d.accept()); // the editor has a text nobody saved
  await page.goto(`/app/client-questionnaire?org=${org}&id=${asked.id}`);
  const draft = page.getByRole("button", { name: "Draft the text with AI", exact: true });
  await expect(page.getByText("¿Hacen copias de seguridad cada noche?")).toBeVisible();
  await expect(page.locator(".page-content")).toHaveAttribute("data-phase", "shown");
  if (!await draft.isVisible()) await page.getByText("¿Hacen copias de seguridad cada noche?").click();
  await draft.click();
  await expect(page.getByRole("region", { name: "Draft by AI" })).toBeVisible();
  await expectSound(page, "client answer");
  await page.getByRole("button", { name: "Use this text", exact: true }).click();
  await expect(page.getByLabel("Text for the client")).toHaveValue(/copias de seguridad cada noche/);
  await expect(page.getByLabel("Yes", { exact: true })).not.toBeChecked();
  await expect(page.getByText("Answered: 0 of 1")).toBeVisible();
});
