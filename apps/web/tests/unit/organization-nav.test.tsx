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
  expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual(["Overview", "Frameworks", "Policies", "Governance", "Privacy", "Risks", "Assets", "Suppliers", "Continuity", "Incidents", "Training", "Access reviews", "Internal audits", "Monthly report", "Auditor's questions"]);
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

const use = (spare: string[]) => ["access_reviews", "assets", "audits", "continuity", "governance", "privacy", "risks", "policies", "training", "incidents", "suppliers"].map((key) => ({ key, needed: !spare.includes(key), used: false }));
function renderUse(answer: [number, unknown], url = "/app/frameworks?org=primary") {
  window.history.replaceState(null, "", url);
  stubApi({
    "GET /api/v1/me": [200, { id: "synthetic-user", email: "navigation@example.test", email_verified: true, memberships: [{ ...primary, access_expires_on: null }] }],
    "GET /api/v1/orgs/primary/record-use": answer,
  });
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
}

it("folds the records nobody needs yet, says how many, and drops a section left empty", async () => {
  renderUse([200, use(["assets", "risks", "suppliers", "continuity", "incidents"])]);
  const summary = await screen.findByText("More records (5)");
  const group = summary.closest("details")!;
  expect(group.open).toBe(false);
  expect(within(group).getAllByRole("link", { hidden: true }).map((l) => l.textContent)).toEqual(["Risks", "Assets", "Suppliers", "Continuity", "Incidents"]);
  expect(screen.getAllByText("Risks")).toHaveLength(1); // the entry, without its section
});

it("keeps the folded group open on the page the person is on", async () => {
  renderUse([200, use(["suppliers"])], "/app/supplier?org=primary");
  expect((await screen.findByText("More records (1)")).closest("details")!.open).toBe(true);
});

it("folds nothing that has been used, nor anything when the answer fails", async () => {
  renderUse([200, use(["suppliers"]).map((r) => ({ ...r, used: true }))]);
  const nav = await screen.findByRole("navigation", { name: "Organization sections" });
  await waitFor(() => expect(within(nav).getAllByRole("link")).toHaveLength(15));
  expect(screen.queryByText(/More records/)).toBeNull();
  cleanup();
  renderUse([503, {}]);
  expect(within(await screen.findByRole("navigation", { name: "Organization sections" })).getAllByRole("link")).toHaveLength(15);
});

it("provides a skip link to the main content", async () => {
  renderShell();
  await screen.findByText(/navigation@example.test/);
  expect(screen.getByRole("link", { name: "Skip to content" }).getAttribute("href")).toBe("#main-content");
  expect(screen.getByRole("main").id).toBe("main-content");
});
