// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import { focusManager } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { renderWithProviders } from "./render";

// What would move the page is waited for, never for ever, and never takes back what was shown (issue 700).

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: () => {} }),
}));

const me = { id: "synthetic-user", email: "late@example.test", email_verified: true, locale: "es",
  memberships: [{ organization_id: "primary", organization_name: "Synthetic Team", role: "owner" }] };
const SECONDARY = /\/(trial|record-use|audit-questions)$/;

/** Answers who the person is; `secondary` decides what the notices and the menu wait for. */
function stub(secondary: () => Promise<Response>) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "https://app.example.test").pathname;
    if (SECONDARY.test(path)) { asked.push(path); return secondary(); }
    return Promise.resolve(path === "/api/v1/me" ? Response.json(me) : Response.json({ detail: "none" }, { status: 404 }));
  }));
  return asked;
}
const never = () => new Promise<Response>(() => {});
const menuSettled = () => screen.getByRole("navigation", { name: "Secciones de la organización", hidden: true }).closest("[data-settled]")!.getAttribute("data-settled");

beforeEach(() => window.history.replaceState(null, "", "/app/suppliers?org=primary"));
afterEach(() => { cleanup(); focusManager.setFocused(undefined); vi.useRealTimers(); vi.unstubAllGlobals(); });

it("keeps the page and the menu while a failed answer is asked for again", async () => {
  let answer = () => Promise.resolve(Response.json({ detail: "down" }, { status: 503 }));
  const asked = stub(() => answer());
  renderWithProviders(<AppLayout><input aria-label="Nombre" /></AppLayout>);
  const input = await screen.findByLabelText("Nombre");
  await waitFor(() => expect(menuSettled()).toBe("true"));
  answer = never;
  const before = asked.length;
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await waitFor(() => expect(asked.length).toBeGreaterThanOrEqual(before + 3));
  expect(screen.getByLabelText("Nombre")).toBe(input);
  expect(menuSettled()).toBe("true");
});

it("draws the page and the menu without an answer that does not come", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  stub(never);
  renderWithProviders(<AppLayout><h1>Page content</h1></AppLayout>);
  await waitFor(() => expect(menuSettled()).toBe("false"));
  expect(screen.queryByText("Page content")).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(screen.getByText("Page content")).toBeTruthy();
  expect(menuSettled()).toBe("true");
});
