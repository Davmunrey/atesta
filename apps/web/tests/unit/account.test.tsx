// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountView } from "@/components/account-view";
import { AuthGate } from "@/components/auth-gate";
import { goTo } from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));

const ME = { id: "u-ana", email: "Ana@example.com", email_verified: true, sign_in: "google", display_name: null, memberships: [] as unknown[] };
const ORG = { organization_id: "org-1", organization_name: "Acme", role: "member", suspended: false };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.mocked(goTo).mockReset();
});

function show(me: object, routes: Parameters<typeof stubApi>[0] = {}) {
  const requests = stubApi({ "GET /api/v1/me": [200, me], ...routes });
  renderWithProviders(<AuthGate><AccountView /></AuthGate>);
  return requests;
}

async function confirm(email: string) {
  fireEvent.click(await screen.findByRole("button", { name: "Delete account" }));
  const panel = within(await screen.findByRole("dialog"));
  fireEvent.change(panel.getByLabelText("To confirm, type Ana@example.com"), { target: { value: email } });
  return panel;
}

it("deletes the account once the email is typed, and signs out", async () => {
  const requests = show(ME, { "POST /api/v1/me/deletion": [204, null] });
  expect(await screen.findByText("Ana@example.com, with Google.")).toBeTruthy();
  const panel = await confirm("someone@else.test");
  const button = panel.getByRole<HTMLButtonElement>("button", { name: "Delete account" });
  expect(button.disabled).toBe(true);
  fireEvent.change(panel.getByRole("textbox"), { target: { value: "ana@example.com" } });
  fireEvent.click(button);
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("/auth/logout"));
  const sent = requests.find((r) => r.method === "POST")!;
  expect(await sent.json()).toEqual({ confirm_email: "ana@example.com" });
});

it("says why when the API refuses, and keeps the person signed in", async () => {
  show(ME, { "POST /api/v1/me/deletion": [409, { detail: { code: "identity.account_in_use" } }] });
  const panel = await confirm("ana@example.com");
  fireEvent.click(panel.getByRole("button", { name: "Delete account" }));
  expect((await panel.findByRole("alert")).textContent).toBe("You still belong to an organization. Leave it first.");
  expect(goTo).not.toHaveBeenCalled();
});

it("a member leaves each organization first", async () => {
  show({ ...ME, memberships: [ORG, { ...ORG, organization_id: "org-2", organization_name: "Beta" }] });
  expect(await screen.findByText(/You belong to 2 organizations/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Delete account" })).toBeNull();
  const rows = screen.getAllByRole("listitem").filter((li) => /Acme|Beta/.test(li.textContent ?? ""));
  expect(rows).toHaveLength(2);
  for (const row of rows) expect(within(row).getByRole("button")).toBeTruthy();
});

it("whoever signs in while the account is being deleted reads it and can sign out", async () => {
  stubApi({ "GET /api/v1/me": [403, { detail: { code: "identity.account_deleted" } }] });
  renderWithProviders(<AuthGate><AccountView /></AuthGate>);
  expect((await screen.findByRole("alert")).textContent).toContain("This account is being deleted");
  expect(screen.getByRole("link", { name: "Sign out" }).getAttribute("href")).toBe("/auth/logout");
});
