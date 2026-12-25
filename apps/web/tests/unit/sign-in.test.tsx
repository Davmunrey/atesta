// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CreateOrgForm } from "@/components/create-org-form";
import { SignIn } from "@/components/sign-in";
import { renderWithProviders, stubApi } from "./render";

let query = "";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(query) }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  query = "";
});

const offer = (microsoft: boolean, google: boolean) => stubApi({ "GET /auth/providers": [200, { microsoft, google }] });
const link = (name: string) => screen.queryByRole("link", { name })?.getAttribute("href");

it("offers each configured provider and email, and keeps where the person was going", async () => {
  offer(true, true);
  query = "return_to=%2Fapp%2Forg%3Forg%3D1";
  renderWithProviders(<SignIn />);
  await screen.findByRole("link", { name: "Continue with Microsoft" });
  const start = "/auth/login?return_to=%2Fapp%2Forg%3Forg%3D1&via=";
  expect(link("Continue with Microsoft")).toBe(`${start}microsoft`);
  expect(link("Continue with Google")).toBe(`${start}google`);
  expect(link("Continue with email and password")).toBe(`${start}email`);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("hides a provider that is off, and never sends a foreign return address", async () => {
  offer(false, true);
  query = "return_to=https%3A%2F%2Fevil.example";
  renderWithProviders(<SignIn />);
  await screen.findByRole("link", { name: "Continue with Google" });
  expect(link("Continue with Microsoft")).toBeUndefined();
  expect(link("Continue with Google")).toBe("/auth/login?via=google");
});

it("still offers email when the list of providers cannot be read", async () => {
  stubApi({ "GET /auth/providers": [500, {}] });
  renderWithProviders(<SignIn />);
  await screen.findByRole("alert");
  expect(link("Continue with email and password")).toContain("via=email");
});

it.each([
  ["cancelled", "You cancelled the sign-in"],
  ["mfa_required", "second factor"],
  ["email_unverified", "verify the domain"],
  ["work_account_required", "Personal Microsoft accounts"],
  ["unavailable", "We could not reach"],
  ["failed", "We could not complete"],
  ["<b>anything</b>", "We could not complete"],
])("explains the refusal %s and never repeats an unknown code", (code, text) => {
  offer(true, true);
  query = `error=${encodeURIComponent(code)}`;
  renderWithProviders(<SignIn />);
  const alert = screen.getByRole("alert").textContent;
  expect(alert).toContain(text);
  expect(alert).not.toContain("anything");
});

it("tells a person without organizations which account and method they used", async () => {
  offer(false, true);
  renderWithProviders(<CreateOrgForm account={{ email: "ana@example.com", sign_in: "email" }} />);
  expect(await screen.findByText(/ana@example\.com, with email and password/)).toBeTruthy();
});

it("says nothing about methods where email is the only one", async () => {
  const requests = offer(false, false);
  renderWithProviders(<CreateOrgForm account={{ email: "ana@example.com", sign_in: "email" }} />);
  await vi.waitFor(() => expect(requests).toHaveLength(1));
  expect(screen.queryByText(/ninguna organization/)).toBeNull();
});
