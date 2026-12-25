/**
 * Slack and Teams from start to end (chat-notices and chat-desk specs), against the simulator: connect
 * a channel, receive an incident's deadline, link an account, press "Enterado", then see what is due,
 * assign a measure and report incidents from both.
 * Needs `stack.sh up --chat`. Usage: node .claude/skills/verify/chat.mts
 * It exits 1 at the first thing that is not as it should be.
 */
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const { chromium } = createRequire(`${root}apps/web/package.json`)("@playwright/test");
const web = "http://localhost:3000";
const sim = "http://localhost:9100";
const shots = `${root}.atesta-dev/verify/shots`;
mkdirSync(shots, { recursive: true });

const browser = await chromium.launch(process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {});
const context = await browser.newContext({ locale: "es-ES", viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
context.setDefaultTimeout(10_000);
const app = await context.newPage();

async function signIn(page: typeof app) {
  await page.locator("input[name=email]").fill("demo.responsable@example.test");
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
}
const picture = (page: typeof app, name: string) => page.screenshot({ path: `${shots}/chat-${name}.png`, fullPage: true });

await app.goto(`${web}/app`);
await signIn(app);
await app.waitForURL(`${web}/app**`);
const me = await (await app.request.get(`${web}/api/v1/me`)).json();
const org: string = me.memberships[0].organization_id;
const integrations = `${web}/app/integrations?org=${org}`;

/** The section of the simulator for one place, seen as one person, reloaded until it says so. */
async function place(title: string, text: string | RegExp, person = "ana") {
  const page = await context.newPage();
  for (let i = 0; i < 40; i++) {
    await page.goto(`${sim}/?person=${person}`);
    const message = page.locator("section", { has: page.getByRole("heading", { name: title, exact: true }) }).locator("article", { hasText: text }).last();
    if (await message.count()) return { page, message };
    await page.waitForTimeout(500);
  }
  throw new Error(`${title} never showed ${text}`);
}

/** Follow the private answer's link in the app and confirm there. */
async function follow(from: Awaited<ReturnType<typeof place>>, button: string, confirm: string, done: RegExp) {
  const href = await from.message.getByRole("link", { name: button }).getAttribute("href");
  assert(href?.startsWith(`${web}/app/chat#link=`), `the link goes to ${href}`);
  await app.goto("about:blank");
  await app.goto(href);
  await app.getByRole("button", { name: confirm }).waitFor();
  assert.equal(new URL(app.url()).hash, "", "the sealed value stays in the address bar");
  await picture(app, `confirm-${confirm.split(" ").at(-1)}`);
  await app.getByRole("button", { name: confirm }).click();
  await app.getByRole("status").filter({ hasText: done }).waitFor();
  return href;
}

// 1. A Slack channel, from Integrations to the first message.
await app.goto(integrations);
await app.getByRole("button", { name: "Añadir a Slack" }).click();
await app.waitForURL(`${sim}/oauth/v2/authorize**`);
await app.getByRole("button", { name: "Permitir" }).click();
await app.getByText("Atesta ya puede escribir en #cumplimiento").waitFor();
assert.equal(new URL(app.url()).search, "", "Slack's code stays in the address bar");
await picture(app, "slack-connected");
await app.goto(integrations);
await app.getByRole("button", { name: "Enviar una prueba a #cumplimiento" }).click();
await (await place("Slack #cumplimiento", "mensaje de prueba")).page.close();
console.log("ok  Slack: channel connected and test message received");

// 2. A Teams channel, from the bot's own message.
const add = await context.newPage();
await add.goto(sim);
await add.locator("section", { hasText: "Teams, canal Cumplimiento" }).getByRole("button", { name: "Añadir Atesta aquí" }).click();
const welcome = await place("Teams, canal Cumplimiento", "No leo conversaciones");
await welcome.message.getByRole("button", { name: "Conectar con Atesta" }).click();
await follow(await place("Teams, canal Cumplimiento", "Solo tú ves esto"), "Conectar con Atesta", "Conectar el canal", /Atesta ya puede escribir en Cumplimiento/);
console.log("ok  Teams: channel connected from the bot's message");

// 3. An incident's deadline reaches both, without its title.
const created = await app.request.post(`${web}/api/v1/orgs/${org}/incidents`, {
  headers: { origin: web },
  data: { title: "Fuga en nóminas", aware_at: new Date(Date.now() - 300_000).toISOString(), significant: true, personal_data: true },
});
assert.equal(created.status(), 201, await created.text());
for (const title of ["Slack #cumplimiento", "Teams, canal Cumplimiento"]) {
  const { page, message } = await place(title, "plazos de notificación de un incidente");
  assert(!(await message.innerText()).includes("nóminas"), `${title} shows the incident's title`);
  // 4. The first press only offers to link the account; after linking, it leaves the name.
  await message.getByRole("button", { name: "Enterado" }).click();
  const slack = title.startsWith("Slack");
  await follow(await place(title, "vincula primero tu cuenta"), "Vincular mi cuenta", "Vincular mi cuenta", /está vinculada/);
  const again = await place(title, "plazos de notificación de un incidente");
  await again.message.getByRole("button", { name: "Enterado" }).click();
  const seen = await place(title, /Enterado: Ana Pérez/, slack ? "ana" : "luis"); // in Teams, others see it too
  await picture(seen.page, slack ? "slack" : "teams");
  await page.close();
  console.log(`ok  ${title}: deadline received, account linked, "Enterado" recorded`);
}

// 5. The app shows who has seen it, and the incident is as it was.
await app.goto(integrations);
await app.getByText("Últimos mensajes de #cumplimiento").click();
await app.getByText("Enterado: demo.responsable@example.test").first().waitFor();
await picture(app, "integrations");
const incidents = await (await app.request.get(`${web}/api/v1/orgs/${org}/incidents`)).json();
const found = incidents.find((i: { title: string }) => i.title === "Fuga en nóminas");
assert.equal(found.closed_at, null, "a press closed the incident");

// 6. A link opened signed out survives the sign-in.
const { page, message } = await place("Slack #cumplimiento", "plazos de notificación", "luis");
await message.getByRole("button", { name: "Enterado" }).click();
await page.close();
const offered = await place("Slack #cumplimiento", "vincula primero tu cuenta", "luis");
const href = await offered.message.getByRole("link", { name: "Vincular mi cuenta" }).getAttribute("href");
const other = await (await browser.newContext({ locale: "es-ES" })).newPage();
await other.goto(href!);
await signIn(other);
await other.getByText("La cuenta «Luis Gil» de Slack").waitFor();
console.log("ok  a link opened signed out still works after signing in");

// 7. Slack: what is due, in the answer to /atesta and in the Home tab; then a measure assigned.
const chatPage = await context.newPage();
const section = (name: string) => chatPage.locator("section", { has: chatPage.getByRole("heading", { name, exact: true }) });
await chatPage.goto(`${sim}/?person=ana`);
await chatPage.getByRole("button", { name: "Enviar /atesta" }).click();
const panel = section("Slack #cumplimiento").locator("article", { hasText: "Estado de cada marco" }).last();
assert.match(await panel.innerText(), /evaluadas \d+ de \d+ medidas/);
await chatPage.getByRole("button", { name: "Abrir la pestaña Inicio" }).click();
await section("Slack, pestaña Inicio").getByText("Estado de cada marco").waitFor();
await section("Slack, pestaña Inicio").getByRole("button", { name: "Asignar o cambiar fecha" }).click();
const form = section("Slack, ventana");
const measure = form.getByLabel("Medida");
const chosen = (await measure.locator("option").nth(1).getAttribute("value"))!;
await measure.selectOption(chosen);
await form.getByRole("button", { name: "Guardar" }).click();
await form.getByText("Elige una persona responsable o una fecha.").waitFor(); // said on the field
await form.getByLabel("Medida").selectOption(chosen);
const day = new Date(Date.now() + 12 * 86_400_000).toISOString().slice(0, 10);
await form.getByLabel("Responsable").selectOption({ index: 1 });
await form.getByLabel("Fecha límite").fill(day);
await picture(chatPage, "slack-form");
await form.getByRole("button", { name: "Guardar" }).click();
await form.getByText("Guardado.").waitFor();
const [framework, code] = chosen.split("|");
await section("Slack, pestaña Inicio").getByText(code!).first().waitFor(); // the Home tab is up to date
const register = await (await app.request.get(`${web}/api/v1/orgs/${org}/frameworks/${framework}/register`)).text();
assert(register.includes(day), "the date did not reach the register");
await picture(chatPage, "slack-desk");
console.log(`ok  Slack: ${code} assigned from the Home tab, and in the register`);

// 8. An incident from a message in Slack, and one in Teams: only what is sent is kept.
const count = async () => (await (await app.request.get(`${web}/api/v1/orgs/${org}/incidents`)).json()).length as number;
const before = await count();
await chatPage.getByLabel("Slack: Registrar un incidente").fill("Han cifrado el servidor de ficheros");
await chatPage.getByRole("button", { name: "Slack: Registrar un incidente" }).click();
assert.equal(await form.getByLabel("Qué ha pasado").inputValue(), "Han cifrado el servidor de ficheros");
assert.equal(await count(), before, "opening the form stored an incident");
await form.getByLabel("Es un incidente significativo").check();
await picture(chatPage, "slack-incident");
await form.getByRole("button", { name: "Registrar" }).click();
await form.getByText("Incidente registrado.").waitFor();
await chatPage.getByLabel("Teams: Registrar un incidente").fill("Correo sospechoso <b>abierto</b>");
await chatPage.getByRole("button", { name: "Teams: Registrar un incidente" }).click();
const dialog = section("Teams, ventana");
assert.equal(await dialog.getByLabel("Qué ha pasado").inputValue(), "Correo sospechoso <b>abierto</b>");
await picture(chatPage, "teams-dialog");
await dialog.getByRole("button", { name: "Registrar" }).click();
await dialog.getByText("Incidente registrado.").waitFor();
assert.equal(await count(), before + 2);
await chatPage.getByRole("button", { name: "Teams: enviar en privado" }).click();
await section("Teams, chat de Atesta con Ana Pérez").getByText("Estado de cada marco").last().waitFor();
await picture(chatPage, "teams-desk");
console.log("ok  incidents reported from a message in Slack and in Teams; Teams answers in private");
await browser.close();
