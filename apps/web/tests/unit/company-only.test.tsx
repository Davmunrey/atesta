// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { CompanyOnlyPanel } from "@/components/company-only";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: (url: string) => window.history.pushState(null, "", url) }),
}));

const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const person = (name: string | null, email: string, sign_in: string) => ({ user_id: email, email, display_name: name, role: "member", access_expires_on: null, sign_in });
const PUT = "PUT /api/v1/orgs/primary/company-sign-in";

beforeEach(() => { localStorage.clear(); window.history.replaceState(null, "", "/app/org?org=primary"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function show(signIn: string, only = false, routes: Record<string, [number, unknown]> = {}, page = true) {
  const member = { ...org, company_sign_in_only: only };
  const requests = stubApi({
    "GET /api/v1/me": [200, { id: "u", email: "eva@example.test", email_verified: true, sign_in: signIn, memberships: [member] }],
    "GET /api/v1/orgs/primary/overview": [200, overview],
    "GET /auth/providers": [200, { microsoft: true, google: false }],
    ...routes,
  });
  renderWithProviders(<AppLayout>{page ? <CompanyOnlyPanel org={member} /> : <h1>Page</h1>}</AppLayout>);
  return requests;
}
const open = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Require Microsoft or Google" }));
  return within(screen.getByRole("dialog", { name: "Require Microsoft or Google" }));
};

it("names who would be left out before an owner requires a company account", async () => {
  const requests = show("microsoft", false, {
    "GET /api/v1/orgs/primary/members": [200, [person("Eva", "eva@example.test", "microsoft"), person("Luis", "luis@example.test", "email"), person(null, "aud@example.test", "email")]],
    [PUT]: [200, { company_sign_in_only: true }],
  });
  const panel = await open();
  expect(await panel.findByText(/^2 people sign in with an email and a password/)).toBeTruthy();
  expect(panel.getByText("Luis (luis@example.test)")).toBeTruthy();
  expect(panel.getByText("aud@example.test")).toBeTruthy();
  expect(panel.queryByText(/Eva/)).toBeNull();
  expect(panel.getByText(/API keys and agents that those people created stop working/)).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Require it now" }));
  const put = await vi.waitFor(() => { const r = requests.find((q) => q.method === "PUT"); if (!r) throw new Error("no put"); return r; });
  expect(await put.json()).toEqual({ company_sign_in_only: true });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("says so when nobody is left out", async () => {
  show("google", false, { "GET /api/v1/orgs/primary/members": [200, [person("Eva", "eva@example.test", "google")]] });
  expect(await (await open()).findByText("Everyone already signs in with Microsoft or Google. Nobody is left out.")).toBeTruthy();
});

it("does not let an owner with email and password shut themselves out", async () => {
  show("email");
  const panel = await open();
  expect(panel.getByText(/you would be left out yourself/)).toBeTruthy();
  expect(panel.queryByRole("button", { name: "Require it now" })).toBeNull();
});

it("accepts every way again in one press", async () => {
  const requests = show("microsoft", true, { [PUT]: [200, { company_sign_in_only: false }] });
  fireEvent.click(await screen.findByRole("button", { name: "Accept every way to sign in" }));
  await vi.waitFor(() => { if (!requests.some((q) => q.method === "PUT")) throw new Error("no put"); });
});

it("is not offered where no provider is configured", async () => {
  const requests = show("email", false, { "GET /auth/providers": [200, { microsoft: false, google: false }] });
  await vi.waitFor(() => { if (!requests.some((q) => q.url.endsWith("/auth/providers"))) throw new Error("not asked"); });
  expect(screen.queryByText("Who can sign in")).toBeNull();
});

it("replaces every page for an account with email and password, with the two ways out", async () => {
  const requests = show("email", true, {}, false);
  expect(await screen.findByRole("heading", { level: 1, name: "Sign in with Microsoft or Google" })).toBeTruthy();
  expect(screen.getByText(/You are using eva@example.test with an email and a password/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Sign out and choose another way" }).getAttribute("href")).toBe("/auth/logout");
  expect(screen.getByRole("button", { name: "Leave the organization" })).toBeTruthy();
  expect(screen.queryByText("Page")).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Organization sections" })).toBeNull();
  expect(requests.map((r) => new URL(r.url).pathname).filter((p) => p.startsWith("/api/v1/orgs/"))).toEqual([]); // it would only be refused
});

it("lets a company account in", async () => {
  show("microsoft", true, {}, false);
  expect(await screen.findByText("Page")).toBeTruthy();
});
