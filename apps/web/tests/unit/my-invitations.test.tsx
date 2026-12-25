// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import AppHome from "@/app/(app)/app/page";
import { AuthGate } from "@/components/auth-gate";
import { goTo } from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.mocked(goTo).mockReset(); });

const ME = { id: "u", email: "eva@example.com", email_verified: true, locale: "es", sign_in: "email", display_name: "Eva", memberships: [] };
const OFFER = { id: "i-1", organization_name: "Acme Demo", invited_by: "Ana Prueba", role: "member", access_expires_on: null };

it("whoever was invited sees the invitation, not the form to create an organization (issue 716)", async () => {
  const requests = stubApi({ "GET /api/v1/me": [200, ME], "GET /api/v1/me/invitations": [200, [OFFER]],
    "POST /api/v1/me/invitations/i-1/accept": [200, { organization_id: "org-9", role: "member" }] });
  renderWithProviders(<AuthGate><AppHome /></AuthGate>);
  expect(await screen.findByRole("heading", { name: "Tienes una invitación" })).toBeTruthy();
  expect(screen.queryByLabelText("Nombre de la organización")).toBeNull();
  expect(screen.getByRole("link", { name: "Prefiero crear mi propia organización" }).getAttribute("href")).toBe("/app/new");
  expect(screen.queryByLabelText("Tu nombre (opcional)")).toBeNull(); // already known
  fireEvent.click(screen.getByRole("button", { name: "Aceptar invitación" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/org?org=org-9"));
  expect(requests.some((r) => r.method === "PATCH")).toBe(false);
});

it("without invitations, or when they cannot be read, the person creates theirs", async () => {
  for (const reply of [[200, []], [500, {}]] as [number, unknown][]) {
    stubApi({ "GET /api/v1/me": [200, { ...ME, display_name: null }], "GET /api/v1/me/invitations": reply });
    renderWithProviders(<AuthGate><AppHome /></AuthGate>);
    expect(await screen.findByLabelText("Nombre de la organización")).toBeTruthy();
    expect(screen.getByLabelText("Tu nombre (opcional)")).toBeTruthy();
    cleanup();
  }
});
