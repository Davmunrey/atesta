// @vitest-environment jsdom
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AuthGate } from "@/components/auth-gate";
import { IncidentsView } from "@/components/incidents-view";
import { MembersView } from "@/components/members-view";
import { MyWorkView } from "@/components/my-work-view";
import { ReportView, monthsUpTo } from "@/components/report-view";
import { STATE_SEVERITY } from "@atesta/ui/severity";
import en from "../../messages/en.json";
import outgoing from "../../messages/outgoing-es.json";
import { renderWithProviders, stubApi } from "./render";

// Consistency (console-unification spec, part 3).
vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const ORG = "primary";
const owner = { organization_id: ORG, organization_name: "Acme", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const src = join(__dirname, "../../src");
const css = (name: string) => readFileSync(join(src, "styles", name), "utf8");
// The shared component rules live in the UI package (ui-package spec, #441).
const shared = readFileSync(join(__dirname, "../../../../packages/ui/src/styles/components.css"), "utf8");
const components = join(src, "components");

it("styles selects in forms like every other field", () => {
  const field = shared.match(/\n {2}\.field \{([^}]*)\}/)![1]!;
  expect(field).toMatch(/border: 1px solid var\(--color-border\)/);
  // Console form controls carry the shared field's declarations, so the two never drift apart.
  expect(css("console.css").match(/\.routine-form :is\(input, textarea, select\) \{([^}]*)\}/)![1]).toBe(field);
});

it("draws every console badge from the one severity mapping", () => {
  // Public and landing views are another lane; the connections screen joined in issue 397.
  const own = readdirSync(components).filter((f) => f.endsWith(".tsx") && f !== "badge.tsx");
  const handmade = own.filter((f) => /className="badge"/.test(readFileSync(join(components, f), "utf8")));
  expect(handmade).toEqual([]);
  // "Not approved" looks the same everywhere: the policy badge and the home's task use one severity.
  expect(STATE_SEVERITY.policyUnapproved).toBe("missing");
  expect(readFileSync(join(components, "readiness.tsx"), "utf8")).toMatch(/NEVER_DONE = new Set\(\["policy_unapproved".*NEVER_DONE\.has\(d\.kind\) \? "missing"/s);
});

it("makes removing a member a button, confirmed with the danger action", async () => {
  stubApi({
    "GET /api/v1/me": [200, { id: "u-ana", email: "ana@example.com", email_verified: true, memberships: [owner] }],
    [`GET /api/v1/orgs/${ORG}/members/u-cai/work`]: [200, { measures: 0, tasks: 0, records: 0, risks: 0, objectives: 0, followups: 0 }],
    [`GET /api/v1/orgs/${ORG}/members`]: [200, [{ user_id: "u-ana", email: "ana@example.com", display_name: null, role: "owner" },
      { user_id: "u-cai", email: "cai@example.com", display_name: null, role: "member" }]],
  });
  renderWithProviders(<AuthGate><MembersView org={owner} /></AuthGate>);
  const remove = (await screen.findAllByRole("button", { name: "Remove" }))[0]!;
  expect(remove.className).toBe("dashboard-button");
  fireEvent.click(remove);
  expect((await screen.findByRole("button", { name: "Remove from the organization" })).className).toBe("button-danger");
  expect(screen.getByRole("combobox", { name: /Role of cai@example\.com/ }).className).toBe("field");
});

it("does not repeat the page title on the register panel", async () => {
  stubApi({ [`GET /api/v1/orgs/${ORG}/incidents`]: [200, []], [`GET /api/v1/orgs/${ORG}/incidents/criteria`]: [200, []] });
  renderWithProviders(<IncidentsView org={owner} />);
  await screen.findByText("No incidents recorded.");
  expect(screen.getAllByRole("heading", { name: "Incidents" })).toHaveLength(1);
});

it("bounds page descriptions, takes placeholders from the muted token and keeps the assistant off the page", () => {
  const console_ = css("console.css");
  expect(shared).toMatch(/\.page-description \{ max-width: 72ch;/);
  expect(shared).toMatch(/\.console-page :is\(input, textarea\)::placeholder \{ color: var\(--color-muted\);/);
  expect(console_).toMatch(/^body:has\(\.console\) \.assistant-launcher \{ inset: 0\.375rem 3\.75rem auto auto;/m); // in the bar, at every width
  expect(console_).not.toContain("scroll-padding-bottom");
});

it("writes a stacked cell's name beside its value, rules inside panels lightly and one way back on a phone", () => {
  expect(shared).toMatch(/\.console-page \.table-region td\[data-label\]:not\(:first-child\)::before \{ float: inline-start;/);
  expect(shared).toContain(".breadcrumbs li:not(:nth-last-child(2), :only-child) { display: none; }");
  // The control border is for fields and buttons; a rule between rows is the subtle one.
  for (const sheet of ["framework.css", "dashboard.css"]) {
    expect(css(sheet)).not.toMatch(/border-(top|bottom|block|block-start|block-end): 1px solid var\(--color-border\)/);
  }
});

it("offers an owner the way to assign measures, never 'an administrator can'", async () => {
  stubApi({ [`GET /api/v1/orgs/${ORG}/my-work`]: [200, []] });
  renderWithProviders(<MyWorkView org={owner} />);
  const assign = await screen.findByRole("link", { name: "Assign measures from Frameworks" });
  expect(assign.getAttribute("href")).toBe(`/app/frameworks?org=${ORG}`);
  expect(screen.queryByText(/administrator/)).toBeNull();
  cleanup();
  renderWithProviders(<MyWorkView org={{ ...owner, role: "member" }} />);
  expect(await screen.findByText(/Your organization's administrators assign them from each framework's register/)).toBeTruthy();
});

it("names report months in words", async () => {
  expect(monthsUpTo("2026-02", 3)).toEqual(["2026-02", "2026-01", "2025-12"]);
  stubApi({ [`GET /api/v1/orgs/${ORG}/report`]: [404, {}] });
  renderWithProviders(<ReportView org={owner} initialMonth="2026-11" />);
  expect((screen.getByRole("combobox", { name: "Month" }) as HTMLSelectElement).selectedOptions[0]!.textContent).toBe("November 2026");
});

const PUBLIC = new Set(["landing", "public", "product", "ens", "frameworkPages", "security", "consultancies", "ensCheck", "rehearsal", "auditors", "contact", "help", "verify", "meta", "cookies", "footer", "legal", "home", "notFound", "brand"]);
function leaves(tree: object, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([k, v]) => typeof v === "object" && v !== null ? leaves(v, prefix ? `${prefix}.${k}` : k) : [[prefix ? `${prefix}.${k}` : k, String(v)]]);
}

it("addresses the reader as tú in every Spanish text", () => {
  const vosotros = /\b(vuestr[oa]s?|vosotr[oa]s|os|usted(es)?|\p{L}+(steis|áis|éis))\b/iu;
  expect(leaves(outgoing).filter(([, value]) => vosotros.test(value)).map(([key]) => key)).toEqual([]);
});

it("uses plain terms: no slogans, nothing at a glance", () => {
  const app = leaves(en).filter(([key]) => !PUBLIC.has(key.split(".")[0]!)).map(([, v]) => v);
  expect(app.filter((v) => /at a glance|everything the auditor asks for/i.test(v))).toEqual([]);
  expect(en.insights.owners).toBe("Measure owners");
});
