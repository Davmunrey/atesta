/**
 * The three flows that must never break, through the real web, API and Postgres, with nothing
 * mocked: a measure is assessed and reaches the dossier and the CSV; another organization reads
 * nothing; a write from another origin is refused. Run it after stack.sh up.
 * Usage: node .claude/skills/verify/flows.mts
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const { chromium } = createRequire(`${root}apps/web/package.json`)("@playwright/test");
const base = "http://localhost:3000";
const FRAMEWORK = "ens_rd311_2022";
const browser = await chromium.launch(process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {});

async function signIn(email: string) {
  const page = await (await browser.newContext({ locale: "es-ES" })).newPage();
  page.setDefaultTimeout(10_000);
  await page.goto(`${base}/app`);
  await page.locator("input[name=email]").fill(email);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.waitForURL(`${base}/app**`);
  return page;
}

let failed = 0;
async function flow(name: string, run: () => Promise<string>) {
  try {
    console.log(`PASS ${name}: ${await run()}`);
  } catch (error) {
    failed += 1;
    console.log(`FAIL ${name}: ${(error as Error).message}`);
  }
}

const owner = await signIn("demo.responsable@example.test");
const me = await (await owner.request.get(`${base}/api/v1/me`)).json();
const org: string = me.memberships[0].organization_id;
const f = `${base}/api/v1/orgs/${org}/frameworks/${FRAMEWORK}`;

await flow("assess a measure", async () => {
  type Item = { code: string; assessment: { applicability: string; justification: string } | null };
  const register = async (): Promise<Item[]> => (await (await owner.request.get(`${f}/register`)).json()).items;
  const before = await register();
  const target = before.find((i) => i.assessment === null);
  assert.ok(target, "every measure is assessed: restart the stack for fresh data");
  const reason = `Verificación ${crypto.randomUUID()}`;

  await owner.goto(`${base}/app/framework?org=${org}&framework=${FRAMEWORK}`);
  const row = owner.locator("details.requirement-row").filter({ has: owner.getByText(target.code, { exact: true }) });
  // A long register folds by group, and only the one with the next pending measure starts open.
  const openGroups = async () => {
    await row.waitFor({ state: "attached" });
    if (!(await row.isVisible())) await owner.getByRole("button", { name: "Abrir todos los grupos" }).click();
  };
  await openGroups();
  await row.locator("summary").first().click();
  await row.getByRole("button", { name: "Evaluar esta medida" }).click();
  await row.getByRole("radio", { name: "No aplica" }).check();
  await row.getByLabel("Justificación (obligatoria)").fill(reason);
  await row.getByRole("button", { name: "Guardar", exact: true }).click();
  await row.locator("summary").first().getByText("No aplica").waitFor();
  await owner.reload();
  await openGroups();
  await row.locator("summary").first().getByText("No aplica").waitFor();

  const after = await register();
  assert.equal(after.filter((i) => i.assessment).length, before.filter((i) => i.assessment).length + 1, "assessed count");
  await owner.goto(`${base}/app/dossier?org=${org}&framework=${FRAMEWORK}`);
  await owner.getByText(reason).first().waitFor({ state: "attached" });
  // The page prints one of the two copies the API sends, so read both.
  const dossier = await (await owner.request.get(`${f}/dossier`)).json();
  for (const part of ["applicability", "requirements"]) {
    const entry = dossier[part].find((r: { code: string }) => r.code === target.code);
    assert.equal(entry?.justification, reason, `justification in the dossier's ${part}`);
  }
  const csv = await (await owner.request.get(`${f}/applicability.csv?lang=es`)).text();
  assert.ok(csv.includes(reason), "the CSV has no such justification");
  return `${target.code} saved, still there after a reload, in the dossier and in the CSV`;
});

await flow("another organization reads nothing", async () => {
  const outsider = await signIn(`outsider-${crypto.randomUUID()}@example.test`);
  const created = await outsider.request.post(`${base}/api/v1/orgs`, { data: { name: "Otra organización" }, headers: { Origin: base } });
  assert.equal(created.status(), 201);
  const o = `${base}/api/v1/orgs/${org}`;
  const paths = [`${o}/overview`, `${o}/members`, `${o}/activity`, `${o}/policies`, `${o}/incidents`, `${o}/report`, `${o}/export`, `${f}/register`, `${f}/dossier`, `${f}/applicability.csv`];
  for (const path of paths) {
    // The owner's answer first: a path that fails for everyone would prove nothing.
    assert.equal((await owner.request.get(path)).status(), 200, `owner on ${path}`);
    const status = (await outsider.request.get(path)).status();
    assert.ok(status === 403 || status === 404, `outsider got ${status} on ${path}`);
  }
  await outsider.goto(`${base}/app/org?org=${org}`, { waitUntil: "networkidle" });
  assert.ok(!(await outsider.locator("body").innerText()).includes(me.memberships[0].organization_name), "the page names the other organization");
  return `${paths.length} endpoints and the page refuse an outsider`;
});

await flow("a write from another origin is refused", async () => {
  const data = { title: "Origen ajeno", location_url: "https://example.test/p.pdf", review_months: 12 };
  const count = async () => JSON.stringify(await (await owner.request.get(`${base}/api/v1/orgs/${org}/policies`)).json());
  const before = await count();
  const answer = await owner.request.post(`${base}/api/v1/orgs/${org}/policies`, { data, headers: { Origin: "https://evil.example" } });
  assert.equal(answer.status(), 403);
  assert.equal(await count(), before, "a policy was written");
  return "403, and no policy was written";
});

await browser.close();
process.exitCode = failed ? 1 : 0;
