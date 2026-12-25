// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { ActivityView } from "@/components/activity-view";
import { SettingsView } from "@/components/settings-view";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: (url: string) => window.history.pushState(null, "", url) }),
}));

type Role = "owner" | "admin" | "member";
const membership = (role: Role, extra: Record<string, unknown> = {}) => ({
  organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null, ...extra,
});
const suspended = { suspended: true, suspended_at: "2026-11-20T09:00:00Z", suspension_reason: "non_payment" };
const billing = {
  legal_name: "Ejemplo S.L.", tax_id: "B00000000", address_line1: "Calle Mayor 1", address_line2: null, postal_code: "28001",
  city: "Madrid", region: "Madrid", country: "ES", contact_email: "facturas@example.test", complete: true, updated_at: "2026-11-20T09:00:00Z",
};

beforeEach(() => { localStorage.clear(); window.history.replaceState(null, "", "/app/org?org=primary"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function shell(member: object, routes: Record<string, [number, unknown]> = {}) {
  const requests = stubApi({
    "GET /api/v1/me": [200, { id: "u", email: "c@example.test", email_verified: true, memberships: [member] }],
    "GET /api/v1/orgs/primary/overview": [200, overview],
    ...routes,
  });
  renderWithProviders(<AppLayout><h1>Page</h1></AppLayout>);
  return requests;
}

// --- suspension -------------------------------------------------------------------------------

it("replaces every organization page for a suspended member, without the organization navigation", async () => {
  const requests = shell(membership("member", { ...suspended, suspension_reason: null }));
  expect(await screen.findByRole("heading", { level: 1, name: "Organization suspended" })).toBeTruthy();
  expect(screen.getByText(/Access to Synthetic Team has been suspended since 20 November 2026/)).toBeTruthy();
  expect(screen.getByText("To find out more, talk to one of your organization's owners.")).toBeTruthy();
  expect(screen.queryByText("Page")).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Organization sections" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Search Atesta" })).toBeNull();
  expect(screen.queryByText(/Reason/)).toBeNull();
  expect(requests.some((r) => new URL(r.url).pathname.endsWith("/trial"))).toBe(false);
});

it("shows owners the reason, the export and closure, and their billing details", async () => {
  shell(membership("owner", suspended), { "GET /api/v1/orgs/primary/billing-profile": [200, billing] });
  expect(await screen.findByText("Reason: payment pending. To reactivate it, write to hello@atesta.cloud.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Export the data" }).getAttribute("href")).toBe("/api/v1/orgs/primary/export");
  expect(screen.getByRole("link", { name: "Close the organization" }).getAttribute("href")).toBe("/app/settings?org=primary");
  const details = await screen.findByRole("region", { name: "Billing details" });
  expect(await within(details).findByText("Ejemplo S.L.")).toBeTruthy();
  expect(within(details).getByText("Spain")).toBeTruthy();
});

it("lets a suspended owner reach Ajustes, without the language they could not save", async () => {
  window.history.replaceState(null, "", "/app/settings?org=primary");
  shell(membership("owner", suspended));
  renderWithProviders(<SettingsView org={membership("owner", suspended)} />);
  expect(await screen.findByRole("link", { name: "Download export" })).toBeTruthy();
  expect(screen.queryByLabelText("Idioma de los avisos por email")).toBeNull();
});

// --- trial ------------------------------------------------------------------------------------

it("tells owners and admins when the trial ends", async () => {
  shell(membership("admin"), { "GET /api/v1/orgs/primary/trial": [200, { ends_at: "2026-12-01T10:00:00Z", ended: false }] });
  expect(await screen.findByText("The trial ends on 1 December 2026. After that the organization is read-only: nothing is deleted and you can export everything.")).toBeTruthy();
});

it("does not show the trial date to members while it runs", async () => {
  shell(membership("member"), { "GET /api/v1/orgs/primary/trial": [200, { ends_at: "2026-12-01T10:00:00Z", ended: false }] });
  await screen.findByRole("navigation", { name: "Organization sections" });
  await new Promise((r) => setTimeout(r, 0));
  expect(screen.queryByText(/La prueba termina/)).toBeNull();
});

it("tells everyone the organization is read-only once the trial has ended", async () => {
  shell(membership("member"), { "GET /api/v1/orgs/primary/trial": [200, { ends_at: "2026-11-10T10:00:00Z", ended: true }] });
  const note = await screen.findByText(/The trial ended on 10 November 2026\. The organization is read-only/);
  expect(note.closest(".notice")?.getAttribute("data-severity")).toBe("overdue");
  expect(note.textContent).toContain("hello@atesta.cloud");
});

it("says nothing about a trial once a plan is set", async () => {
  shell(membership("owner"), { "GET /api/v1/orgs/primary/trial": [200, { ends_at: null, ended: false }] });
  await screen.findByRole("navigation", { name: "Organization sections" });
  await new Promise((r) => setTimeout(r, 0));
  expect(screen.queryByText(/trial (ends|ended)/i)).toBeNull();
});

// --- Ajustes: billing details and the operator closure ---------------------------------------

it("shows the billing details read-only in Ajustes", async () => {
  stubApi({ "GET /api/v1/orgs/primary/billing-profile": [200, { ...billing, address_line2: "Piso 2", tax_id: null }] });
  renderWithProviders(<SettingsView org={membership("owner")} />);
  const details = await screen.findByRole("region", { name: "Billing details" });
  expect(await within(details).findByText("Calle Mayor 1, Piso 2")).toBeTruthy();
  expect(within(details).getByText("Not recorded")).toBeTruthy();
  expect(within(details).queryByRole("textbox")).toBeNull();
});

it("explains that Atesta has not recorded billing details yet", async () => {
  stubApi({ "GET /api/v1/orgs/primary/billing-profile": [404, { detail: { code: "billing.no_profile" } }] });
  renderWithProviders(<SettingsView org={membership("owner")} />);
  expect(await screen.findByText("Atesta has not recorded your billing details yet.")).toBeTruthy();
});

it("shows an operator closure without a cancel button, and who to write to", () => {
  stubApi({});
  renderWithProviders(<SettingsView org={membership("owner", { closure_erase_after: "2026-12-23T10:00:00Z", closure_origin: "operator" })} />);
  expect(screen.getByText("Atesta started this closure. To cancel it, write to hello@atesta.cloud.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Cancel the closure" })).toBeNull();
});

// --- Activity ---------------------------------------------------------------------------------

it("shows operator actions as the Atesta team, never a person", async () => {
  stubApi({ "GET /api/v1/orgs/primary/activity": [200, { days: 30, daily: [], events: [
    { occurred_at: "2026-11-20T09:00:00Z", actor_email: null, actor_kind: "atesta", action: "operator.plan_changed", target_type: "organization", target_id: "primary" },
    { occurred_at: "2026-11-19T09:00:00Z", actor_email: null, actor_kind: "system", action: "scan.failed", target_type: "scan", target_id: "x" },
  ] }] });
  renderWithProviders(<ActivityView org={membership("owner")} />);
  const row = (await screen.findByText("Changed the plan")).closest("tr")!;
  expect(within(row).getByText("Atesta team")).toBeTruthy();
  expect(screen.getByText("System")).toBeTruthy();
});
