import { execFileSync } from "node:child_process";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

// Evidence asked for by link and the public trust page (evidence-requests and trust-page specs), through the real API.
async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

const path = (link: string) => link.replace(/^https?:\/\/[^/]+/, "");
const TEXT = "<b>Restored</b> on 3 December.";

async function organization(page: Page, name: string): Promise<string> {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`links-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill(name);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  return new URL(page.url()).searchParams.get("org")!;
}

// This database has no catalog, so no control to ask about: the API is answered here. The whole journey
// through the real API is a flow of the verify skill, and its rules are in test_evidence_requests.py.
test("somebody without an account answers a request, and a person records it as evidence", async ({ page, browser }) => {
  const org = await organization(page, "Organization that asks");
  const by = new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10);
  const token = "t".repeat(43);
  const request = { id: "11111111-1111-4111-8111-111111111111", control_key: "ctl.a", control_title_es: "Copias", control_title_en: "Backups", title: "Backup report", detail: "The one of November.", expires_on: by, created_by: "11111111-1111-4111-8111-111111111112", created_at: new Date().toISOString(), answer: null };
  let answer: Record<string, string> | null = null;
  let open = true;
  await page.route("**/api/v1/orgs/*/evidence-requests", (route) => route.fulfill({ json: open ? [{ ...request, answer }] : [] }));
  await page.route("**/api/v1/orgs/*/evidence-requests/*/link", (route) => route.fulfill({ status: 201, json: { ...request, link: `https://localhost:3000/evidence#token=${token}` } }));
  await page.route("**/api/v1/orgs/*/evidence-requests/*/accept", (route) => { open = false; return route.fulfill({ status: 204 }); });
  await page.goto(`/app/evidence-requests?org=${org}`);
  await expect(page.getByText("Backup report").first()).toBeVisible();
  await expectSound(page, "requests, waiting");
  await page.getByRole("button", { name: "New link Backup report" }).click();
  await page.getByRole("button", { name: "Create link" }).click();
  const link = await page.getByLabel("Link to answer").inputValue();
  await expectSound(page, "a new link");
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();

  const guest = await (await browser.newContext()).newPage();
  const seen: string[] = [];
  guest.on("request", (r) => seen.push(r.url() + (r.headers().referer ?? "")));
  await guest.route("**/api/v1/evidence-request/link", (route) => answer
    ? route.fulfill({ status: 410, json: { detail: { code: "evidence.request_answered" } } })
    : route.fulfill({ json: { organization_name: "Organization that asks", title: request.title, detail: request.detail, expires_on: by } }));
  await guest.route("**/api/v1/evidence-request/answer", (route) => {
    const { token: sent, ...body } = route.request().postDataJSON() as Record<string, string>;
    expect(sent).toBe(token);
    answer = { ...body, answered_at: new Date().toISOString() };
    return route.fulfill({ status: 204 });
  });
  await guest.goto(path(link));
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Backup report");
  expect(new URL(guest.url()).hash).toBe("");
  await expectSound(guest, "the request");
  await guest.getByLabel("Your answer").fill(TEXT);
  await guest.reload();
  await expect(guest.getByLabel("Your answer")).toHaveValue(TEXT);
  await guest.getByLabel(/^Link to a document/).fill("https://provider.example.test/report.pdf");
  await guest.getByLabel("Full name").fill("Luz Vega");
  await guest.getByLabel("Email").fill("luz@provider.example.test");
  await guest.getByRole("button", { name: "Send answer" }).click();
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Answer sent");
  await guest.reload();
  await expect(guest.getByText(/already been answered/)).toBeVisible();
  expect(seen.filter((url) => url.includes(token))).toEqual([]);

  await page.reload();
  await expect(page.getByText(TEXT)).toBeVisible();
  await expect(page.getByRole("link", { name: "Document at provider.example.test" })).toBeVisible();
  await expectSound(page, "requests, answered");
  await page.getByRole("button", { name: "Record as evidence Backup report" }).click();
  await expect(page.getByText(/is now evidence of the control/)).toBeFocused();
});

test("an admin publishes the trust page, anybody with the address reads it, and withdrawing closes it", async ({ page, browser }) => {
  const org = await organization(page, "Organization with a page");
  const post = async (to: string, data: object) => await (await page.request.post(`/api/v1/orgs/${org}/${to}`, { headers: { Origin: "https://localhost:3000" }, data })).json() as { id: string };
  await page.goto(`/app/trust?org=${org}`);
  await expect(page.getByText(/You can publish it once your organization has a plan/)).toBeVisible();
  execFileSync("uv", ["run", "python", "apps/api/devtools/prepare_e2e_db.py", process.env.ATESTA_E2E_ADMIN_URL ?? "postgresql+psycopg://postgres@localhost:5432/postgres", "--plan", org], { cwd: "../.." });
  const policy = await post("policies", { title: "Access policy" });
  await post(`policies/${policy.id}/texts`, { body: "Text.", based_on: 0 });
  await post(`policies/${policy.id}/approvals`, { version: "1.0", approver_name: "Management", approved_on: "2026-10-01", text_number: 1 });
  await page.goto(`/app/trust?org=${org}`);
  await expect(page.getByText("Nothing is public.", { exact: false })).toBeVisible();
  const form = page.getByRole("form", { name: "What it shows" });
  await form.getByLabel("Introduction").fill("<b>We</b> look after what you trust us with.");
  await form.getByLabel("Contact email").fill("security@example.test");
  await form.getByLabel("Access policy").check();
  await form.getByRole("button", { name: "Add a certificate" }).click();
  await form.getByLabel("Certificate", { exact: true }).fill("Certificate X");
  await form.getByLabel("Issued by").fill("Body Y");
  await form.getByLabel(/^Link to check it/).fill("https://body.example.test/x");
  await expectSound(page, "editor");
  await form.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expectSound(page, "before publishing");
  await page.getByRole("button", { name: "Publish the page" }).click();
  const link = page.getByRole("link", { name: /\/trust\?id=[\w-]{22}$/ });
  const address = path((await link.getAttribute("href"))!);

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(address);
  await expect(guest.getByRole("heading", { level: 1 })).toHaveText("Organization with a page");
  await expect(guest.getByText("<b>We</b> look after what you trust us with.")).toBeVisible();
  await expect(guest.getByText("Access policy")).toBeVisible();
  await expect(guest.getByRole("link", { name: "Check at body.example.test" })).toBeVisible();
  await expect(guest.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
  await expectSound(guest, "public page");

  await page.getByRole("button", { name: "Withdraw", exact: true }).click();
  await page.getByRole("button", { name: "Withdraw the page" }).click();
  await expect(page.getByText("Not published")).toBeVisible();
  await guest.reload();
  await expect(guest.getByRole("alert").filter({ hasText: "no longer published" })).toBeVisible();
});
