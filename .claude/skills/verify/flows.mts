/**
 * The six flows that must never break, through the real web, API and Postgres, with nothing
 * mocked: a new company reaches its first assessed measure; a measure is assessed and reaches the
 * dossier and the CSV; a record reaches what falls due, the report and the dossier; a verifiable
 * copy is checked by someone with no account, and a changed one is caught; another
 * organization reads nothing; a write from another origin is refused. Run it after stack.sh up.
 * Usage: node .claude/skills/verify/flows.mts
 */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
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
  await page.goto(`${base}/auth/login?via=email&return_to=/app`);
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

await flow("a record reaches everything that reads it", async () => {
  const name = `Servicio ${crypto.randomUUID()}`;
  await owner.goto(`${base}/app/continuity?org=${org}`);
  await owner.getByRole("button", { name: "Registrar un servicio" }).click();
  for (const [label, value] of [["Servicio", name], ["Para qué sirve", "Verificación"], ["Interrupción máxima tolerada", "24"], ["Tiempo de recuperación objetivo", "8"],
    ["Pérdida de datos máxima", "2"], ["Qué se hace si se detiene", "Restaurar la copia."], ["Quién dirige el plan", "Sistemas"]] as const) await owner.getByLabel(label, { exact: true }).fill(value);
  for (const label of ["A las 4 horas", "Al cabo de 1 día", "A los 3 días", "Tras 1 semana"]) await owner.getByLabel(label).selectOption("severe");
  await owner.getByRole("button", { name: "Registrar servicio" }).click();
  await owner.getByRole("heading", { level: 1, name }).waitFor();
  const service = owner.url();

  // Each reader is asked on its own, so a missing one is named.
  const read = async (path: string) => (await owner.request.get(path)).json();
  type Due = { kind: string; title: string };
  const kinds = (list: Due[]) => list.filter((d) => d.title === name).map((d) => d.kind).join(" ");
  const o = `${base}/api/v1/orgs/${org}`;
  assert.equal(kinds(await read(`${o}/routines/due`)), "continuity_unapproved", "what falls due");
  assert.equal(kinds((await read(`${o}/report`)).due), "continuity_unapproved", "the report");
  const listed = (await read(`${f}/dossier`)).routines.continuity as { name: string }[];
  assert.ok(listed.some((s) => s.name === name), "the dossier does not list it");

  await owner.goto(service);
  await owner.getByLabel("Quién lo aprueba").fill("Dirección");
  await owner.getByRole("button", { name: "Registrar aprobación" }).click();
  await owner.getByText(/^Aprobado por Dirección/).waitFor();
  assert.equal(kinds(await read(`${o}/routines/due`)), "continuity_untested", "what falls due once approved");
  return "due, in the report and in the dossier, and the approval settles it";
});

await flow("a third party checks a copy of the dossier", async () => {
  await owner.goto(`${base}/app/dossier?org=${org}&framework=${FRAMEWORK}`);
  await owner.getByRole("button", { name: "Copia verificable" }).click();
  await owner.getByRole("radio", { name: /Dossier completo/ }).check();
  const [download] = await Promise.all([owner.waitForEvent("download"), owner.getByRole("button", { name: "Crear y descargar" }).click()]);
  const file = JSON.parse(await readFile(await download.path(), "utf8")) as { payload: string };
  const reader = await (await browser.newContext({ locale: "es-ES" })).newPage();
  reader.setDefaultTimeout(10_000);
  await reader.goto(`${base}/verificar`);
  const check = (copy: object) => reader.locator("input[type=file]").first().setInputFiles({ name: "copia.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(copy)) });
  await check(file);
  await reader.getByText("Auténtica", { exact: true }).waitFor();
  await reader.getByRole("heading", { name: "Evidencias por requisito" }).waitFor();
  const content = Buffer.from(file.payload, "base64url").toString();
  const changed = content.replace('"implementation":"not_implemented"', '"implementation":"implemented"');
  assert.notEqual(changed, content, "nothing to change in the copy");
  await check({ ...file, payload: Buffer.from(changed).toString("base64url") });
  await reader.getByText("Modificada", { exact: true }).waitFor();
  assert.equal(await reader.getByRole("heading", { name: "Evidencias por requisito" }).count(), 0, "a changed copy is shown");
  await reader.context().close();
  return "authentic with no account; one measure changed to implemented is caught";
});

/** The guided start (guided-start spec): from sign-up to the first assessed measure in 25 actions
 *  at most, counting every click, choice and field. The real questions, packs and scope form. */
await flow("a new company starts", async () => {
  const page = await signIn(`nueva-${crypto.randomUUID()}@example.test`);
  let actions = 0;
  const act = async (step: Promise<unknown>) => { actions += 1; await step; };
  const button = (name: string | RegExp) => page.getByRole("button", { name });
  await act(page.getByLabel("Nombre de la organización").fill("Clínica Nueva"));
  await act(button("Crear organización").click());
  await act(page.getByRole("radio", { name: "Le vendemos servicios o soluciones" }).check());
  await act(button("Siguiente").click());
  await act(page.getByRole("checkbox", { name: "Sanidad" }).check());
  await act(button("Siguiente").click());
  await act(page.getByRole("radio", { name: "Sí" }).check());
  await act(button("Siguiente").click());
  await act(page.getByRole("checkbox", { name: "Ninguno" }).check());
  await act(button("Siguiente").click());
  await page.getByRole("heading", { name: /^Por lo que dices/ }).waitFor(); // the last question lists "ENS" too
  assert.ok(await page.getByRole("checkbox", { name: /^ENS/ }).isChecked(), "ENS is not proposed to who sells to the public sector");
  await act(button(/^Empezar con/).click());
  await act(page.getByRole("link", { name: /^Empezar: Define el alcance/ }).click());
  for (const type of ["Información 1", "Servicio 1"]) {
    const selects = page.getByRole("group", { name: type }).getByRole("combobox");
    await selects.first().waitFor();
    for (let i = 0; i < await selects.count(); i += 1) await act(selects.nth(i).selectOption({ index: 1 }));
  }
  await act(button("Usar estos niveles").click());
  await act(button("Guardar alcance").click());
  await page.locator(".self-assessment[data-scoped=true]").waitFor();
  const row = page.locator("details.requirement-row").first();
  await row.waitFor({ state: "attached" });
  if (!await row.isVisible()) await act(page.locator("details", { has: row }).first().locator("> summary").click());
  await act(row.locator("summary").first().click());
  await act(row.getByRole("button", { name: "Evaluar esta medida" }).click());
  await act(row.getByRole("radio", { name: "Aplica", exact: true }).check());
  await act(row.locator(".register-form select").first().selectOption("implemented"));
  await act(row.getByRole("button", { name: "Guardar", exact: true }).click());
  await page.getByText(/^1 de \d+ medidas/).waitFor();
  assert.ok(actions <= 25, `${actions} actions, the limit is 25`);
  return `first measure assessed after ${actions} actions`;
});

await flow("another organization reads nothing", async () => {
  const outsider = await signIn(`outsider-${crypto.randomUUID()}@example.test`);
  const created = await outsider.request.post(`${base}/api/v1/orgs`, { data: { name: "Otra organización" }, headers: { Origin: base } });
  assert.equal(created.status(), 201);
  const o = `${base}/api/v1/orgs/${org}`;
  const paths = [`${o}/overview`, `${o}/members`, `${o}/activity`, `${o}/policies`, `${o}/access-reviews`, `${o}/training-campaigns`, `${o}/incidents`, `${o}/suppliers`, `${o}/supplier-questionnaires`, `${o}/authority-reports`, `${o}/internal-audits`, `${o}/audit-rehearsals`, `${o}/client-questionnaires`, `${o}/continuity`, `${o}/objectives`, `${o}/committees`, `${o}/meetings`, `${o}/law-changes`, `${o}/privacy/register`, `${o}/privacy/register.csv`, `${o}/privacy/requests`, `${o}/risk-analyses`, `${o}/risks`, `${o}/risk-appetite`, `${o}/routines/due`, `${o}/plan`, `${o}/tasks`, `${o}/support`, `${o}/report`, `${o}/export`, `${o}/export/files`, `${f}/register`, `${f}/dossier`, `${f}/dossier/copies`, `${f}/applicability.csv`];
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
