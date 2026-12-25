import { type Page, expect, test } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";
import { axeFaults } from "./fixtures";
import { framework, requirementGuidance } from "../fixtures/framework";
import { overview } from "../fixtures/overview";

/** Synthetic register (workspace-ux spec), never a real normative pack. */
const register = {
  framework_key: "synthetic_alpha", framework_version: "2", catalog_version: "synthetic-2",
  axes: { tier: { keys: [], levels: ["LOW", "MID", "HIGH"] } }, groups_es: [{ prefix: "R", title: "Requisitos sintéticos" }], term_labels: [], profiles: [], scope_guide: null,
  scope: null as null | { axis_values: Record<string, string>; decided_by: string; decided_at: string }, review: null,
  items: framework.requirements.filter((r) => r.in_current_catalog).map((r) => ({
    code: `R.${r.code}`, title_es: r.title_es!, title_en: null, has_evidence: false, selection_basis: "tier · Todas",
    proposal: { decision: "applies", rule: "+ R1", level: "MID" }, assessment: null as null | Record<string, unknown>, assignment: null,
  })),
};
const detail = { ...framework, snapshot: null, requirements: framework.requirements.filter((r) => r.in_current_catalog).map((r) => ({ ...r, code: `R.${r.code}` })) };

async function createOrganization(page: Page) {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`register-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await page.getByLabel("Organization name").fill("Organización de ejemplo");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Organización de ejemplo");
  return new URL(page.url()).searchParams.get("org")!;
}

async function expectAccessible(page: Page, where: string) {
  await settled(page);
  expect(await axeFaults(page), where).toEqual([]);
}

const NOT_LENT = { applicability: "not_applicable", justification: "No prestamos ese servicio." };
const SCOPE = { axis_values: { tier: "HIGH" }, decided_by: "u", decided_at: "2026-11-22T10:00:00Z" };
const recorded = (body: Record<string, unknown>) => ({ ...body, recorded_by: "u", recorded_at: "2026-11-22T10:05:00Z" });

/** The framework's page over a register that keeps what is saved, with a week of change for the trend. */
async function openWorkspace(page: Page, org: string, state: typeof register) {
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha", (route) => route.fulfill({ json: detail }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register", (route) => route.fulfill({ json: state }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/scope", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ axis_values: SCOPE.axis_values });
    state.scope = SCOPE;
    return route.fulfill({ status: 201, json: state.scope });
  });
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register/R.R1", async (route) => {
    const body = route.request().postDataJSON();
    expect(body).toMatchObject(NOT_LENT);
    const saved = recorded(body);
    state.items = state.items.map((i) => i.code === "R.R1" ? { ...i, assessment: saved } : i);
    return route.fulfill({ status: 201, json: saved });
  });

  // Seven days of change: the trend chart earns its place (console-unification spec).
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register/history", (route) => route.fulfill({ json:
    Array.from({ length: 7 }, (_, i) => ({ day: `2026-11-${String(15 + i).padStart(2, "0")}`, assessed: i + 1, implemented: i, not_applicable: 0 })) }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/trend", (route) => route.fulfill({ json: [] }));
  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha`);
}

/** Every message the content security policy writes to the console. */
function cspFaults(page: Page) {
  const faults: string[] = [];
  page.on("console", (m) => { if (m.text().includes("Content Security Policy")) faults.push(m.text()); });
  return faults;
}

test("an admin scopes, assesses and exports the self-assessment", async ({ page }) => {
  const csp = cspFaults(page);
  const org = await createOrganization(page);
  // One organization: its name, no switcher; the account sits behind one button.
  await expect(page.getByLabel("Organization", { exact: true })).toHaveCount(0);
  await expect(page.getByText(/@example\.test/)).toBeHidden();
  await page.getByRole("button", { name: "Account" }).click();
  await expect(page.getByText(/@example\.test/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText(/@example\.test/)).toBeHidden();

  await openWorkspace(page, org, { ...register });
  await expect(page.getByRole("heading", { name: "Your organization's self-assessment" })).toBeVisible();
  await expect(page.getByRole("img", { name: /Measures implemented over time/ })).toBeVisible();
  await expect(page.getByRole("group", { name: "Requisitos sintéticos" })).toBeVisible();
  await expectAccessible(page, "workspace before scope");

  await page.getByLabel("tier").selectOption("HIGH");
  for (const level of await page.locator(".scope-dimensions select").all()) await level.selectOption({ index: 1 });
  await page.getByRole("button", { name: "Save scope" }).click();
  // The scope folds into its figure, and its detail opens at the side (less-text spec).
  const scope = page.getByRole("button", { name: /^Scope/ });
  await scope.click();
  const panel = page.getByRole("dialog", { name: "Define the scope" });
  await expect(panel.getByText(/Scope recorded/)).toBeVisible();
  await panel.getByRole("button", { name: "Change scope" }).click();
  await panel.getByLabel("tier").selectOption("MID");
  await page.keyboard.press("Escape");
  await expect(panel.getByRole("alert")).toContainText("There are unsaved changes.");
  await panel.getByRole("button", { name: "Discard" }).click();
  await expect(panel).toHaveCount(0);
  await expect(scope).toBeFocused();

  const row = page.locator("details.requirement-row").filter({ hasText: "R.R1" });
  await row.locator("summary").first().click();
  await row.getByRole("button", { name: "Assess this measure" }).click();
  await row.getByRole("radio", { name: "Not applicable" }).check();
  const justification = row.getByLabel("Justification (required)");
  await expect(justification).toHaveAttribute("required", "");
  await justification.fill("No prestamos ese servicio.");
  await row.getByRole("button", { name: "Save", exact: true }).click();
  await expect(row.locator("summary").first().getByText("Not applicable")).toBeVisible();
  await expect(page.getByText("1 of 4 measures")).toBeVisible();
  await page.getByRole("button", { name: /^Export/ }).click();
  await expect(page.getByRole("link", { name: "Download CSV" })).toHaveAttribute("href", `/api/v1/orgs/${org}/frameworks/synthetic_alpha/applicability.csv`);

  expect(csp).toEqual([]);
});

// One test per theme: each width is scanned three times, and WebKit takes seconds per scan.
for (const colorScheme of ["light", "dark"] as const) {
  test(`the assessed register, its side panel and its help are accessible at every width, ${colorScheme}`, async ({ page }) => {
    const csp = cspFaults(page);
    const org = await createOrganization(page);
    await openWorkspace(page, org, { ...register, scope: SCOPE,
      items: register.items.map((i) => i.code === "R.R1" ? { ...i, assessment: recorded({ ...NOT_LENT, implementation: null, performed_by: "", performed_on: null,
        regularly_reviewed: false, evidence_statement_ids: [], notes: "" }) } : i) });
    await expect(page.getByText("1 of 4 measures")).toBeVisible();
    await page.locator("details.requirement-row").filter({ hasText: "R.R1" }).locator("summary").first().click();
    await page.getByRole("button", { name: /^Export/ }).click();
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const width of [375, 768, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${colorScheme} ${width}`).toBe(true);
      await expectAccessible(page, `side panel ${colorScheme} ${width}`);
      await page.keyboard.press("Escape");
      const help = page.getByRole("button", { name: /^Help: Requirements/ });
      await help.click();
      await expect(page.getByText("Open a requirement to understand its state and inspect the associated configuration.")).toBeVisible();
      await expectAccessible(page, `help ${colorScheme} ${width}`);
      await page.keyboard.press("Escape");
      await expectAccessible(page, `${colorScheme} ${width}`);
      await page.getByRole("button", { name: /^Export/ }).click();
    }
    expect(csp).toEqual([]);
  });
}

test("an agent's proposal reads as one block a person decides, at every width", async ({ page }) => {
  const org = await createOrganization(page);
  const proposal = {
    id: "p1", applicability: "applies", implementation: "partially_implemented", regularly_reviewed: false,
    justification: "", performed_by: "Responsable de sistemas", performed_on: null, evidence_statement_ids: [],
    notes: "Política publicada en la intranet; falta la revisión anual del comité de seguridad de la información.",
    rationale: "El acta del comité de 2026-11-02 aprueba la política, pero no consta ninguna revisión posterior. ".repeat(3),
    proposed_at: "2026-11-22T10:00:00Z", token_name: "Agente de Claude del equipo de sistemas", token_prefix: "atesta_abcde",
  };
  const state = { ...register, items: register.items.map((i, n) => n === 0 ? { ...i, pending_proposal: proposal } : i) };
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha", (route) => route.fulfill({ json: detail }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register", (route) => route.fulfill({ json: state }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register/history", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/trend", (route) => route.fulfill({ json: [] }));
  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha`);
  const row = page.locator("details.requirement-row").filter({ hasText: "R.R1" });
  await row.locator("summary").first().click();
  const notice = row.getByRole("region", { name: "Proposal from an agent" });
  await expect(notice).toBeVisible();
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const width of [375, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${colorScheme} ${width}`).toBe(true);
      expect(await notice.evaluate((el) => getComputedStyle(el).display), `${width}`).toBe("grid");
      const box = (await notice.boundingBox())!;
      for (const name of ["Confirm the proposal", "Reject the proposal"]) {
        const button = (await notice.getByRole("button", { name }).boundingBox())!;
        expect(button.x >= box.x && button.x + button.width <= box.x + box.width + 1, `${name} ${width}`).toBe(true);
      }
      await expectAccessible(page, `proposal ${colorScheme} ${width}`);
    }
  }
});

test("an admin reads the organization's real activity, accessibly", async ({ page }) => {
  const org = await createOrganization(page);
  await page.getByRole("navigation", { name: "Organization sections" }).getByRole("button", { name: "Audit" }).click();
  await page.getByRole("navigation", { name: "Organization sections" }).getByRole("link", { name: "Activity", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Activity", level: 1 })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Created the organization" })).toBeVisible();
  await page.getByRole("button", { name: "Last 90 days" }).click();
  await expect(page.getByRole("button", { name: "Last 90 days" })).toHaveAttribute("aria-pressed", "true");
  expect(new URL(page.url()).searchParams.get("org")).toBe(org);
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}`).toBe(true);
    await expectAccessible(page, `activity ${width}`);
  }
});

test("the dashboard cockpit says where we stand, what needs attention and who does what, accessibly", async ({ page }) => {
  const org = await createOrganization(page);
  const readiness = [{
    key: "synthetic_alpha", name: "Synthetic Alpha", status: "released", total: 10, assessed: 6, implemented: 4, partial: 1, not_implemented: 1,
    not_applicable: 0, to_confirm: 0, has_axes: true, scope_defined: true, review_on: null, overdue: 2, unowned_open: 3,
    open_by_owner: {}, last_assessed_at: "2026-11-20T10:00:00Z",
  }];
  await page.route("**/api/v1/orgs/*/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/api/v1/orgs/*/readiness", (route) => route.fulfill({ json: readiness }));
  await page.reload();
  const now = page.getByRole("region", { name: "Now" });
  await expect(now.getByRole("link", { name: "2 measures past their due date in Synthetic Alpha" })).toHaveAttribute("href", `/app/framework?org=${org}&framework=synthetic_alpha`);
  // The task list is the first region after the header; progress is stated once, on the lead framework.
  expect(await page.locator("main section.panel").first().evaluate((el) => el.classList.contains("attention"))).toBe(true);
  await expect(page.getByRole("region", { name: "Frameworks" }).locator(".lead-figure")).toHaveText("6 of 10 measures assessed");
  await expect(page.getByRole("link", { name: "Assess the 4 pending measures" })).toHaveAttribute("href", `/app/framework?org=${org}&framework=synthetic_alpha#assess`);
  for (const width of [375, 390, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}`).toBe(true);
    await expectAccessible(page, `cockpit ${width}`);
  }
});

test("a measure reads as the shared sheet: the record beside the law, stacked on a phone (issue 426)", async ({ page }) => {
  const org = await createOrganization(page);
  const guided = { ...detail, requirements: detail.requirements.map((r, n) => n === 0 ? { ...r, guidance: { ...requirementGuidance, official_text_es: "Primer párrafo.\n\nSegundo párrafo." } } : r) };
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha", (route) => route.fulfill({ json: guided }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register", (route) => route.fulfill({ json: register }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register/history", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/trend", (route) => route.fulfill({ json: [] }));
  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha&measure=R.R1`);
  const row = page.locator("article.measure-sheet");
  await expect(row).toHaveCount(1); // the measure alone, always open (home-roles spec)
  await expect(row).toHaveAttribute("id", "req-R.R1");
  await expect(page.locator("details.requirement-row")).toHaveCount(0);
  await row.locator("summary", { hasText: "Read full official text" }).click();
  const law = row.locator(".measure-sheet-law");
  await expect(law.locator("blockquote.official-text")).toHaveAttribute("lang", "es");
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const [width, sideBySide] of [[375, false], [1280, true]] as const) {
      await page.setViewportSize({ width, height: 900 });
      // Both boxes from one settled frame: two separate reads can straddle a style change (#456).
      await settled(page);
      const { a, b } = await row.evaluate((sheet) => {
        const box = (part: string) => sheet.querySelector(part)!.getBoundingClientRect().toJSON() as DOMRect;
        return { a: box(".measure-sheet-record"), b: box(".measure-sheet-law") };
      });
      expect(Math.abs(a.y - b.y) < 1 && b.x > a.x + a.width, `${colorScheme} ${width} side by side`).toBe(sideBySide);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${colorScheme} ${width}`).toBe(true);
      await expectAccessible(page, `measure sheet ${colorScheme} ${width}`);
    }
  }
});

test("a person works through the pending measures and assigns the rest, accessibly at every width", async ({ page }) => {
  const org = await createOrganization(page);
  const state = { ...register, items: register.items.map((i) => ({ ...i, assignment: null as null | Record<string, unknown> })) };
  const me = ((await (await page.request.get("/api/v1/me")).json()) as { id: string }).id;
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha", (route) => route.fulfill({ json: detail }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register", (route) => route.fulfill({ json: state }));
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/register/R.*", async (route) => {
    const code = decodeURIComponent(new URL(route.request().url()).pathname.split("/").at(-1)!);
    const saved = { ...route.request().postDataJSON(), recorded_by: me, recorded_at: "2026-11-22T10:05:00Z" };
    state.items = state.items.map((i) => i.code === code ? { ...i, assessment: saved } : i);
    return route.fulfill({ status: 201, json: saved });
  });
  await page.route("**/api/v1/orgs/*/frameworks/synthetic_alpha/assignments", async (route) => {
    const body = route.request().postDataJSON() as { requirement_codes: string[]; owner_user_id: string; due_on: string | null };
    state.items = state.items.map((i) => body.requirement_codes.includes(i.code) ? { ...i, assignment: { owner_user_id: body.owner_user_id, due_on: body.due_on, assigned_at: "2026-11-22T10:05:00Z" } } : i);
    return route.fulfill({ status: 201, json: { assigned: body.requirement_codes.length } });
  });

  // Where the home's button lands: the first pending measure, its form open.
  await page.goto(`/app/framework?org=${org}&framework=synthetic_alpha#assess`);
  const open = page.locator("details.requirement-row[open]");
  await expect(open.locator(".requirement-code").first()).toHaveText("R.R1");
  await open.getByLabel("Implementation").selectOption("implemented");
  await open.getByRole("button", { name: "Save and go to the next" }).click();
  await expect(open).toHaveCount(1);
  await expect(open.locator(".requirement-code").first()).toHaveText("R.R2");
  await expect(open.locator("summary").first()).toBeFocused();
  await expectAccessible(page, "second measure");

  await page.getByRole("button", { name: "Assign several measures" }).click();
  const form = page.getByRole("form", { name: "Assign several measures" });
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), String(width)).toBe(true);
    await expectAccessible(page, `bulk form ${width}`);
  }
  await form.getByLabel("Owner", { exact: true }).selectOption(me);
  await form.getByRole("button", { name: "Assign 3 measures" }).click(); // R.R1 is implemented
  await expect(page.getByText("3 measures assigned.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Assign several measures" })).toBeFocused();
});

test("an admin sets the audit date, reads where most is left, and stops following a framework (home-goals spec)", async ({ page }) => {
  await createOrganization(page);
  const alpha = { key: "synthetic_alpha", name: "Synthetic Alpha", status: "released", total: 10, assessed: 6, implemented: 4, partial: 1, not_implemented: 1,
    not_applicable: 0, to_confirm: 0, has_axes: true, scope_defined: true, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {}, last_assessed_at: "2026-11-20T10:00:00Z",
    followed: true, audit_on: null as string | null, groups: [{ prefix: "R", title_es: "Requisitos sintéticos", title_en: null, total: 10, assessed: 6, open: 6 }] };
  const other = { ...alpha, key: overview.frameworks[1]!.key, name: overview.frameworks[1]!.name, assessed: 0, implemented: 0, partial: 0, not_implemented: 0, groups: [] };
  const goals = [alpha, other];
  await page.route("**/api/v1/orgs/*/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/api/v1/orgs/*/readiness", (route) => route.fulfill({ json: goals }));
  await page.route("**/api/v1/orgs/*/frameworks/*/goal", (route) => {
    const goal = goals.find((g) => route.request().url().includes(`/${g.key}/`))!;
    Object.assign(goal, route.request().postDataJSON());
    return route.fulfill({ json: { followed: goal.followed, audit_on: goal.audit_on } });
  });
  await page.reload();
  await page.getByRole("button", { name: "Set the audit date" }).click();
  // Near midnight in Spain the UTC day is one less: 21 and 22 days ask for the same pace.
  await page.getByLabel("Audit date", { exact: true }).fill(new Date(Date.now() + 22 * 86_400_000).toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Save date" }).click();
  await expect(page.getByText("6 measures still open: at 2 a week you will finish on time.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Where most of the work is left" }).getByRole("link", { name: "Requisitos sintéticos" })).toHaveAttribute("href", /#group-R$/);
  for (const width of [375, 1280]) { await page.setViewportSize({ width, height: 900 }); await expectAccessible(page, `home goals ${width}`); }
  await page.getByRole("link", { name: "See all frameworks" }).click();
  await page.getByRole("button", { name: "Choose frameworks" }).click();
  await page.getByRole("checkbox", { name: other.name }).click();
  await expect(page.getByText("You follow 1 framework of 2.")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: alpha.name })).toBeDisabled();
  for (const width of [375, 1280]) { await page.setViewportSize({ width, height: 900 }); await expectAccessible(page, `framework choice ${width}`); }
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden(); // each tick is saved at once: nothing to ask
  await expect(page.getByText("1 framework you do not follow")).toBeVisible();
});

test("what is typed in a measure and not saved survives leaving the page, until it is cancelled or the person signs out", async ({ page }) => {
  const org = await createOrganization(page);
  await openWorkspace(page, org, { ...register, scope: SCOPE });
  const row = page.locator("details.requirement-row").filter({ hasText: "R.R1" });
  const write = async () => {
    await row.locator("summary").first().click();
    await row.getByRole("button", { name: "Assess this measure" }).click();
    await row.getByLabel("Justification").fill("Lo prestamos desde marzo.");
  };
  await write();
  await page.getByRole("navigation", { name: "Organization sections" }).getByRole("button", { name: "Audit" }).click();
  await page.getByRole("navigation", { name: "Organization sections" }).getByRole("link", { name: "Activity", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Activity", level: 1 })).toBeVisible();
  await page.goBack();
  await expect(row.locator("summary").first().getByText("Not saved")).toBeVisible();
  await row.locator("summary").first().click();
  await expect(row.getByLabel("Justification")).toHaveValue("Lo prestamos desde marzo.");
  await expect(row.getByText("We kept what you typed")).toBeVisible();
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width}`).toBe(true);
    await expectAccessible(page, `recovered ${width}`);
  }
  await row.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(row.getByText("Not saved")).toHaveCount(0);
  expect(await page.evaluate(() => window.sessionStorage.getItem("atesta_measure_drafts:v1"))).toBeNull();

  await page.reload();
  await write();
  await page.getByRole("button", { name: "Account" }).click();
  await page.route("**/auth/logout*", (route) => route.fulfill({ contentType: "text/html", body: "<title>out</title>" }));
  await page.getByRole("link", { name: "Sign out" }).click();
  await expect(page).toHaveTitle("out");
  expect(await page.evaluate(() => window.sessionStorage.getItem("atesta_measure_drafts:v1"))).toBeNull();
});
