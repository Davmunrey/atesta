// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: (url: string) => window.history.pushState(null, "", url) }),
}));

const primary = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const };
const secondary = { organization_id: "secondary", organization_name: "Other Synthetic Team", role: "member" as const };

function renderShell(role: "owner" | "admin" | "member" | "auditor" = "owner") {
  stubApi({ "GET /api/v1/me": [200, {
    id: "synthetic-user", email: "navigation@example.test", email_verified: true,
    memberships: [{ ...primary, role, access_expires_on: role === "auditor" ? "2026-12-31" : null }, secondary],
  }] });
  return renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
}

beforeEach(() => window.history.replaceState(null, "", "/app/members?org=primary"));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it.each(["owner", "admin"] as const)("keeps all organization sections reachable for %s", async (role) => {
  renderShell(role);
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  expect(within(nav).getByRole("link", { name: "Members" }).getAttribute("aria-current")).toBe("page");
  expect(within(nav).getAllByRole("link").filter((link) => link.getAttribute("aria-current") === "page")).toHaveLength(1);
  fireEvent.click(within(nav).getByRole("button", { name: "Queue" }));
  expect((await within(nav).findByRole("link", { name: "Overview" })).getAttribute("href")).toBe("/app/org?org=primary");
});

it("lights up Miembros on the invitations page, which it leads to", async () => {
  window.history.replaceState(null, "", "/app/invitations?org=primary");
  renderShell();
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  expect(within(nav).queryByRole("link", { name: "Invitations" })).toBeNull();
  expect(within(nav).getByRole("link", { name: "Members" }).getAttribute("aria-current")).toBe("page");
});

it("gives contributors Mi trabajo", async () => {
  renderShell("member");
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  fireEvent.click(within(nav).getByRole("button", { name: "Queue" }));
  expect((await within(nav).findByRole("link", { name: "My work" })).getAttribute("href")).toBe("/app/my-work?org=primary");
});

it("shows an auditor only what they may read, with the end of their access", async () => {
  window.history.replaceState(null, "", "/app/org?org=primary");
  renderShell("auditor");
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual(["Overview", "Frameworks", "Policies", "Governance", "Privacy", "Risks", "Assets", "AI systems", "Suppliers", "Continuity", "Incidents", "Training", "Access reviews", "Audits", "Monthly report", "Auditor's questions"]);
  expect(screen.getByRole("note").textContent).toBe("Auditor access, to read and ask questions, until 31 December 2026");
});

it("gives owners the settings and warns every member of a closing organization", async () => {
  window.history.replaceState(null, "", "/app/org?org=primary");
  stubApi({ "GET /api/v1/me": [200, {
    id: "synthetic-user", email: "navigation@example.test", email_verified: true,
    memberships: [{ ...primary, closure_erase_after: "2026-12-23T10:00:00Z" }, secondary],
  }] });
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  fireEvent.click(within(nav).getByRole("button", { name: "Records" }));
  expect(within(nav).getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/app/settings?org=primary");
  expect(screen.getByRole("note").textContent).toContain("will be erased on 23 December 2026");
});

it("keeps the members section when switching organizations", async () => {
  renderShell();
  fireEvent.change(await screen.findByLabelText("Organization"), { target: { value: "secondary" } });
  expect(window.location.pathname + window.location.search).toBe("/app/members?org=secondary");
});

it("returns to overview when the new organization does not permit invitations", async () => {
  window.history.replaceState(null, "", "/app/invitations?org=primary");
  renderShell();
  fireEvent.change(await screen.findByLabelText("Organization"), { target: { value: "secondary" } });
  expect(window.location.pathname + window.location.search).toBe("/app/org?org=secondary");
});

it.each(["/app", "/app/new", "/app/members?org=unknown"])("shows no organization navigation at %s", async (url) => {
  window.history.replaceState(null, "", url);
  renderShell();
  await screen.findByText(/navigation@example.test/);
  expect(screen.queryByRole("navigation", { name: "Organization sections" })).toBeNull();
  expect(screen.queryByLabelText("Organization")).toBeNull();
});

const use = (spare: string[]) => ["access_reviews", "ai_systems", "assets", "audits", "continuity", "governance", "privacy", "risks", "policies", "training", "incidents", "suppliers"].map((key) => ({ key, needed: !spare.includes(key), used: false }));
function renderUse(answer: [number, unknown], url = "/app/frameworks?org=primary") {
  window.history.replaceState(null, "", url);
  stubApi({
    "GET /api/v1/me": [200, { id: "synthetic-user", email: "navigation@example.test", email_verified: true, memberships: [{ ...primary, access_expires_on: null }] }],
    "GET /api/v1/orgs/primary/record-use": answer,
  });
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
}

const inMenu = async () => within(await screen.findByRole("navigation", { name: "Organization sections" })).getAllByRole("link").map((l) => l.textContent);

it("leaves to the page of records the ones nobody needs yet (#844)", async () => {
  renderUse([200, use(["ai_systems", "assets", "risks", "suppliers", "continuity", "incidents", "audits"])]);
  await waitFor(async () => expect(await inMenu()).toEqual(["All records", "Frameworks", "Policies", "Governance", "Privacy", "Training", "Access reviews", "Members", "Connections", "Trust page", "Integrations", "Settings"]));
  fireEvent.click(screen.getByRole("button", { name: "Audit" })); // a short place: nothing leaves it
  expect(await inMenu()).toContain("Audits");
});

it("keeps in the menu the record that is open, needed or not (#844)", async () => {
  renderUse([200, use(["suppliers", "risks"])], "/app/supplier?org=primary");
  await waitFor(async () => expect(await inMenu()).not.toContain("Risks"));
  expect(screen.getByRole("link", { name: "Suppliers" }).getAttribute("aria-current")).toBe("page");
});

it("keeps every record that has been used, and all of them when the answer fails", async () => {
  renderUse([200, use(["suppliers"]).map((r) => ({ ...r, used: true }))]);
  await waitFor(async () => expect(await inMenu()).toHaveLength(18));
  cleanup();
  renderUse([503, {}]);
  expect(await inMenu()).toHaveLength(18);
});

it("folds for an auditor the records nobody needs yet, and says how many", async () => {
  window.history.replaceState(null, "", "/app/frameworks?org=primary");
  stubApi({ "GET /api/v1/me": [200, { id: "u", email: "navigation@example.test", email_verified: true, memberships: [{ ...primary, role: "auditor", access_expires_on: "2026-12-31" }] }],
    "GET /api/v1/orgs/primary/record-use": [200, use(["risks", "audits"])] });
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
  const group = (await screen.findByText("More records (2)")).closest("details")!;
  expect(group.open).toBe(false);
  expect(within(group).getAllByRole("link", { hidden: true }).map((l) => l.textContent)).toEqual(["Risks", "Audits"]);
});

it("provides a skip link to the main content", async () => {
  renderShell();
  await screen.findByText(/navigation@example.test/);
  expect(screen.getByRole("link", { name: "Skip to content" }).getAttribute("href")).toBe("#main-content");
  expect(screen.getByRole("main").id).toBe("main-content");
});
