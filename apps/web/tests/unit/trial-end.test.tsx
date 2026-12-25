// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { TrialEnd } from "@/components/trial-end";
import type { Readiness } from "@/lib/api/register-hooks";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: vi.fn() }),
}));
beforeEach(() => { localStorage.clear(); window.history.replaceState(null, "", "/app/org?org=primary"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const org = (role: "owner" | "admin", extra = {}) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null, ...extra });
const near = { ends_at: "2026-12-01T10:00:00Z", ended: false, near: true, extended: false, extendable: true };
const readiness = [{ key: "ens", assessed: 31, total: 73, to_confirm: 1 }, { key: "nis2", assessed: 0, total: 40, to_confirm: 0 }] as Readiness[];

function home(role: "owner" | "admin", trial: object, extra = {}) {
  const requests = stubApi({
    "GET /api/v1/me": [200, { id: "u", email: "c@example.test", email_verified: true, locale: "es", memberships: [org(role, extra)] }],
    "GET /api/v1/orgs/primary/trial": [200, trial],
    "GET /api/v1/orgs/primary/members": [200, [{}, {}, {}, {}]],
    "POST /api/v1/orgs/primary/trial/extension": [200, { ends_at: "2026-12-08T10:00:00Z", ended: false, near: false, extended: true, extendable: false }],
  });
  renderWithProviders(<AppLayout><TrialEnd org={org(role, extra)} readiness={readiness} evidence={12} /></AppLayout>);
  return requests;
}

it("says what the organization has and how to go on, and the notice above does not repeat it", async () => {
  home("owner", near);
  const panel = await screen.findByRole("region", { name: "La prueba termina el 1 de diciembre de 2026" });
  await waitFor(() => expect(panel.textContent).toContain("Personas dentro4"));
  expect(panel.textContent).toContain("31 de 72"); // as the figure below: neither what is to confirm nor a framework nobody has started
  expect(panel.textContent).toContain("Evidencias guardadas12");
  expect(panel.textContent).toContain("no se borra nada");
  expect(screen.getByRole("link", { name: "Seguir con Atesta" }).getAttribute("href")).toBe("/app/org?org=primary&help=team");
  expect(screen.getAllByText(/La prueba termina el/)).toHaveLength(1);
});

it("adds the 7 days and leaves the home", async () => {
  const requests = home("owner", near);
  fireEvent.click(await screen.findByRole("button", { name: "Añadir 7 días" }));
  expect(await screen.findByText(/^La prueba termina el 8 de diciembre de 2026\./)).toBeTruthy(); // back in the notice
  expect(screen.queryByRole("link", { name: "Seguir con Atesta" })).toBeNull();
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("tells an administrator who can add the days", async () => {
  home("admin", { ...near, ended: true });
  expect(await screen.findByRole("region", { name: "La prueba terminó el 1 de diciembre de 2026" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Añadir 7 días" })).toBeNull();
  expect(screen.getByText(/Una persona propietaria puede añadir 7 días/)).toBeTruthy();
});

it.each([["far from the end", { ...near, near: false }, {}], ["with a plan", { ...near, ends_at: null, near: false }, {}], ["while it closes", near, { closure_erase_after: "2027-01-01T00:00:00Z" }]])("is not there %s", async (_, trial, extra) => {
  home("owner", trial, extra);
  await screen.findByRole("navigation", { name: "Secciones de la organización" });
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByRole("link", { name: "Seguir con Atesta" })).toBeNull();
});
