import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";

async function createOrganization(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`routines-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización con rutinas");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización con rutinas");
  return new URL(page.url()).searchParams.get("org")!;
}

async function expectSound(page: Page, where: string) {
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where} ${width}`).toBe(true);
    await settled(page);
    expect(await axeFaults(page), `${where} ${width}`).toEqual([]);
  }
}

test("an access review is decided and closed, and a policy approved, through the real API", async ({ page }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/access-reviews?org=${org}`);
  await page.getByRole("button", { name: "New review", exact: true }).click();
  await page.getByLabel("Review name").fill("Administradores Q4");
  await page.getByLabel("System reviewed").fill("Microsoft 365");
  await page.getByLabel("Accounts", { exact: true }).fill("ana@example.test, Global admin\nbecario@example.test");
  await expect(page.getByText("2 accounts ready")).toBeVisible();
  await expectSound(page, "access reviews");
  await page.getByRole("button", { name: "Start the review" }).click();
  await page.getByRole("link", { name: "Administradores Q4" }).click();
  await expect(page.getByRole("button", { name: "Close and record" })).toBeDisabled();
  await page.getByRole("group", { name: "Decision for ana@example.test" }).getByRole("button", { name: "Keep" }).click();
  await page.getByRole("group", { name: "Decision for becario@example.test" }).getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("2 of 2 accounts decided")).toBeVisible();
  await expectSound(page, "access review");
  await page.getByRole("button", { name: "Close and record" }).click();
  await expect(page.getByText(/^Closed on /)).toBeVisible();

  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "New policy", exact: true }).click();
  await page.getByLabel("Elsewhere, with a link").check();
  await page.getByLabel("Policy name").fill("Security policy");
  await page.getByLabel("Link to the document (https)").fill("https://example.test/politica.pdf");
  await page.getByRole("button", { name: "Add policy" }).click();
  await expect(page.getByRole("region", { name: "Policy register" }).getByText("Not approved")).toBeVisible();
  await page.getByRole("button", { name: "Record approval" }).click();
  await page.getByLabel("Version", { exact: true }).fill("1.0");
  await page.getByLabel("Approved by").fill("Comité de seguridad");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByText(/^Version 1\.0, approved by Comité de seguridad/)).toBeVisible();
  await expectSound(page, "policies");
});

test("what changed in a system is confirmed, and its accounts are listed", async ({ page }) => {
  const org = await createOrganization(page);
  // Only a scan writes these, so the browser gets them made up; the API's own tests hold the real ones.
  const system = { connection_id: "c1", provider: "m365", name: "Microsoft 365", account: "Example", state: "read", read_at: "2026-12-20T08:00:00Z", unread_at: "2026-12-21T08:00:00Z", unread_reason: "denied",
    total: 2, disabled: 1, with_roles: 1, still_active: 1, pending: 1 };
  const person = { name: "Marta Ejemplo de Apellidos Largos", email: "marta.ejemplo.de.apellidos.largos@fixture.example", external_id: "1", roles: ["Global Administrator"], opened_on: "2026-12-15" };
  const change = { ...person, id: "a", connection_id: "c1", system: "Microsoft 365", kind: "joined", detected_at: "2026-12-20T08:00:00Z", still_active_in: ["Sentry"], outcome: null, happened_on: null, reviewed_by: null, reviewed_at: null };
  let waiting = [change];
  await page.route("**/account-systems", (route) => route.fulfill({ json: [system] }));
  await page.route("**/account-changes?**", (route) => { const list = route.request().url().includes("reviewed=true") ? [{ ...change, outcome: "confirmed", happened_on: "2026-12-14" }] : waiting; return route.fulfill({ json: { total: list.length, changes: list } }); });
  await page.route("**/account-changes/confirm", (route) => { expect(route.request().postDataJSON()).toEqual({ ids: ["a"], happened_on: "2026-12-14" }); waiting = []; return route.fulfill({ json: { reviewed: 1, pending: 0 } }); });
  await page.route("**/account-systems/c1/accounts?**", (route) => route.fulfill({ json: { system, total: 1, accounts: [{ ...person, id: "1", state: "active", state_known: true, first_seen_at: system.read_at, last_seen_at: system.read_at, gone_at: null, still_active: true }] } }));
  await page.goto(`/app/access-reviews?org=${org}`);
  await expect(page.getByRole("group", { name: "Changes to confirm" })).toBeVisible();
  await expectSound(page, "changes to confirm");
  await page.getByRole("button", { name: `Review ${person.name}: Joined` }).click();
  await expectSound(page, "one change");
  await page.getByLabel("Date it happened").fill("2026-12-14");
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByRole("group", { name: "Changes to confirm" })).toBeHidden();
  await page.getByRole("link", { name: "1 active after leaving" }).click();
  await expect(page.getByRole("region", { name: "Accounts in Microsoft 365" }).getByText("Active after leaving")).toBeVisible();
  await page.getByText("1 change reviewed").click();
  await expectSound(page, "accounts");
});

test("a policy goes from a template to an approved version, then changes and is retired", async ({ page }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/policies?org=${org}`);
  await page.getByRole("button", { name: "Use template “Access control policy”" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Access control policy");
  await expect(page.getByText("It applies to every account and system of Organización con rutinas")).toBeVisible();
  await expect(page.getByText("Fill in the missing details before approving.")).toBeVisible();
  await expectSound(page, "policy with gaps");
  const gaps = page.getByRole("region", { name: /\d+ details? left to fill in/ });
  for (const field of await gaps.getByRole("textbox").all()) await field.fill("Marta Gil");
  await gaps.getByRole("button", { name: "Fill in the text" }).click();
  await expect(gaps).toBeHidden();

  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByLabel("Approved by").fill("Management");
  await page.getByLabel(/I have read this text/).check();
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByText("In force")).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download text" }).click()]);
  const bytes = readFileSync(await file.path());
  await expect(page.getByText(`SHA-256 ${createHash("sha256").update(bytes).digest("hex")}`)).toBeVisible();

  await page.getByRole("button", { name: "Edit" }).click();
  const area = page.getByLabel("Policy text");
  await area.fill(`${await area.inputValue()}\n## Anexo\n\nTexto nuevo.\n`);
  await expectSound(page, "policy editor");
  await page.getByRole("button", { name: "Save text" }).click();
  await expect(page.getByText(/^Version 1\.0 is still in force/)).toBeVisible();
  await page.getByRole("button", { name: "See what changes" }).click();
  await expect(page.getByRole("region", { name: "Changes since version 1.0" }).getByText("Texto nuevo.")).toBeVisible();
  await expectSound(page, "policy changes");

  await page.getByRole("button", { name: "Retire the policy" }).click();
  await page.getByLabel("Reason").fill("La sustituye otra");
  await page.getByRole("button", { name: "Retire", exact: true }).click();
  await expect(page.getByText(/Reason: La sustituye otra/)).toBeVisible();
  await page.goto(`/app/policies?org=${org}`);
  await expect(page.getByText("No policies registered yet.")).toBeVisible();
  await expect(page.getByText("Retired (1)")).toBeVisible();
});

test("a training link is confirmed without an account, and an incident is recorded and closed", async ({ page, browser }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/training-campaigns?org=${org}`);
  await page.getByRole("button", { name: "New training course", exact: true }).click();
  await page.getByLabel("Training name").fill("Phishing 2026");
  await page.getByLabel("Link to your own material (https, optional)").fill("https://example.test/phishing.pdf");
  await page.getByLabel("Closing date").fill(new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Create the course" }).click();
  const link = await page.getByLabel("Training link").inputValue();
  expect(link).toMatch(/\/training#token=[\w-]{20,}$/);
  await expectSound(page, "training");

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(link.replace(/^https?:\/\/[^/]+/, ""));
  await expect(guest.getByRole("heading", { name: "Phishing 2026" })).toBeVisible();
  expect(new URL(guest.url()).hash).toBe("");
  await expectSound(guest, "training link");
  await guest.getByLabel("Full name").fill("Ana Pérez");
  await guest.getByLabel("Email").fill("ana@example.test");
  await guest.getByLabel("I have read the material").check();
  await guest.getByRole("button", { name: "Confirm" }).click();
  await expect(guest.getByText("Thank you. Your confirmation is recorded.")).toBeVisible();
  await guest.context().close();

  await page.reload();
  await page.getByRole("link", { name: "Phishing 2026" }).click();
  await expect(page.getByRole("cell", { name: "ana@example.test" })).toBeVisible();
  await page.getByRole("button", { name: "Close and record" }).click();
  await expect(page.getByText(/^Closed on /)).toBeVisible();

  await page.goto(`/app/incidents?org=${org}`);
  await page.getByRole("button", { name: "Record an incident", exact: true }).click();
  await page.getByLabel("Short description").fill("Correo de phishing con enlace pulsado");
  await page.getByLabel("Affects personal data").check();
  await expectSound(page, "incidents");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Correo de phishing con enlace pulsado");
  await page.getByLabel("New entry").fill("Contraseña cambiada y sesiones revocadas.");
  await page.getByRole("button", { name: "Add the entry" }).click();
  await expect(page.getByText("Contraseña cambiada y sesiones revocadas.")).toBeVisible();
  await expectSound(page, "incident");
  // No pack here runs a clock, so closing needs no confirmation (console-unification spec; unit-tested with one).
  await page.getByRole("button", { name: "Close the incident" }).click();
  await expect(page.getByText("Incident closed. The evidence is recorded on the incident handling control.")).toBeVisible();
});

test("a guided training says who is missing, through the real API", async ({ page, browser }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/training-people?org=${org}`);
  await page.getByRole("button", { name: "Add people", exact: true }).click();
  await page.getByLabel("People", { exact: true }).fill("Ana Pérez, ana@example.test, Sales\nLuis Gil, luis@example.test, Workshop");
  await page.getByRole("button", { name: "Add to the list" }).click();
  await expect(page.getByRole("cell", { name: "luis@example.test" })).toBeVisible();
  await expectSound(page, "training people");

  await page.goto(`/app/training-campaigns?org=${org}`);
  await page.getByRole("button", { name: "New training course", exact: true }).click();
  await page.getByLabel("Training name").fill("Security basics");
  await page.getByRole("checkbox", { name: /^Spotting scam messages/ }).check();
  await expect(page.getByRole("radio", { name: "The 2 people on the list" })).toBeChecked();
  await page.getByLabel("Closing date").fill(new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10));
  await expectSound(page, "new guided training");
  await page.getByRole("button", { name: "Create the course" }).click();
  const link = await page.getByLabel("Training link").inputValue();

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(link.replace(/^https?:\/\/[^/]+/, ""));
  await expect(guest.getByRole("heading", { name: "Spotting scam messages" })).toBeVisible();
  await expectSound(guest, "guide");
  // The page never carries the answers: the first try is wrong on purpose, and the review says why.
  for (const question of await guest.getByRole("radiogroup").or(guest.locator("form fieldset")).all()) await question.getByRole("radio").first().check();
  await guest.getByRole("button", { name: "Continue", exact: true }).click();
  await guest.getByLabel("Full name").fill("Ana Pérez");
  await guest.getByLabel("Email").fill("ana@example.test");
  await guest.getByRole("button", { name: "Send", exact: true }).click();
  await expect(guest.getByRole("heading", { name: /^Not yet: \d of 4 right$/ })).toBeVisible();
  await expectSound(guest, "guide review");
  await guest.getByRole("button", { name: "Try again" }).click();
  for (const [question, right] of [1, 2, 0, 1].entries()) await guest.locator("form fieldset").nth(question).getByRole("radio").nth(right).check();
  await guest.getByRole("button", { name: "Continue", exact: true }).click();
  await guest.getByLabel("Full name").fill("Ana Pérez");
  await guest.getByLabel("Email").fill("ana@example.test");
  await guest.getByRole("button", { name: "Send", exact: true }).click();
  await expect(guest.getByText("You have completed the training: 4 of 4 right.")).toBeVisible();
  await guest.context().close();

  await page.reload();
  await page.getByRole("link", { name: "Security basics" }).click();
  await expect(page.getByText("1 person missing. 1 confirmed only through the shared link.")).toBeVisible();
  await expect(page.getByText("2 attempts", { exact: true })).toBeVisible();
  await expectSound(page, "who is missing");
});

test("what an employee reports without an account becomes an incident, through the real API", async ({ page, browser }) => {
  const org = await createOrganization(page);
  await page.goto(`/app/incidents?org=${org}`);
  await page.getByRole("button", { name: "Create the link" }).click();
  const report = await page.getByLabel("Link to report something").inputValue();
  const employee = await (await browser.newContext()).newPage();
  await employee.goto(report.replace(/^https?:\/\/[^/]+/, ""));
  await employee.getByLabel("What happened").fill("I opened an invoice from a sender I do not know.");
  await expectSound(employee, "report form");
  await employee.getByRole("button", { name: "Send the report" }).click();
  await expect(employee.getByText("Organización con rutinas has received your report.")).toBeVisible();
  await employee.context().close();

  await page.reload();
  await expect(page.getByText("I opened an invoice from a sender I do not know.")).toBeVisible();
  await expectSound(page, "employee reports");
  await page.getByRole("button", { name: "Record as an incident" }).click();
  await page.getByLabel("Short description").fill("Suspicious invoice opened");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Suspicious invoice opened");
});
