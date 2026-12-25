// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppLayout from "@/app/(app)/app/layout";
import { News } from "@/components/assistant/news";
import { ServiceStatus } from "@/components/public/service-status";
import news from "@/content/news.json";
import en from "../../messages/en.json";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
  useRouter: () => ({ push: vi.fn() }),
}));
beforeEach(() => { localStorage.clear(); window.history.replaceState(null, "", "/app/org?org=primary"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const parts = ["app", "sign_in", "files", "scans", "email", "api"];
const incident = { id: "i1", part: "scans", severity: "degraded", started_at: "2026-12-25T09:00:00Z", solved_at: null,
  updates: [{ state: "investigating", body_es: "Los escaneos tardan más.", body_en: "Scans are slow.", written_at: "2026-12-25T09:00:00Z" }] };
const solved = { ...incident, id: "i2", part: "email", solved_at: "2026-12-20T09:00:00Z", updates: [{ ...incident.updates[0], state: "solved", body_es: "Ya salen.", body_en: "Fixed." }] };

it("shows each part and says when nothing is open", async () => {
  stubApi({ "GET /api/v1/status": [200, { parts, open: [], solved: [] }] });
  renderWithProviders(<ServiceStatus />);
  expect(await screen.findByText("No hay ninguna incidencia abierta.")).toBeTruthy();
  expect(screen.getAllByText("Sin incidencias")).toHaveLength(6);
});

it("shows an open incident and a solved one, each in the reader's language", async () => {
  stubApi({ "GET /api/v1/status": [200, { parts, open: [incident], solved: [solved] }] });
  renderWithProviders(<ServiceStatus />, "en");
  const open = await screen.findByRole("article", { name: "Microsoft 365 and Google Workspace scans" });
  expect(within(open).getByText("Scans are slow.")).toBeTruthy();
  expect(within(open).getByText("Having problems")).toBeTruthy();
  expect(screen.queryByText("Los escaneos tardan más.")).toBeNull();
  expect(screen.getAllByText("No incidents")).toHaveLength(5);
  expect(within(screen.getByRole("article", { name: "Emails and notices" })).getByText("Fixed.")).toBeTruthy();
});

it("says so when it cannot be read, with another way to ask", async () => {
  stubApi({ "GET /api/v1/status": [503, {}] });
  renderWithProviders(<ServiceStatus />);
  expect(await screen.findByText(/No hemos podido leer el estado/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "hello@atesta.cloud" })).toBeTruthy();
  expect(screen.queryByText("Sin incidencias")).toBeNull();
});

it("tells whoever is in the app about an open incident, with the link", async () => {
  const member = { organization_id: "primary", organization_name: "Synthetic Team", role: "member", access_expires_on: null, closure_erase_after: null };
  stubApi({
    "GET /api/v1/me": [200, { id: "u", email: "c@example.test", email_verified: true, locale: "es", memberships: [member] }],
    "GET /api/v1/status": [200, { parts, open: [incident], solved: [] }],
  });
  renderWithProviders(<AppLayout><h1>Page</h1></AppLayout>);
  const notice = (await screen.findByText(/^Incidencia en el servicio: Escaneos de Microsoft 365 y Google Workspace\./)).closest(".notice") as HTMLElement;
  expect(within(notice).getByRole("link", { name: "Ver el estado" }).getAttribute("href")).toBe("/estado");
});

it("news starts with the last published version, and every item has its text", () => {
  const published = readFileSync(join(__dirname, "../../../../CHANGELOG.md"), "utf8").match(/^## (v\S+) \((\S+)\)$/m)!;
  expect([news[0]!.version, news[0]!.date]).toEqual([published[1], published[2]]);
  expect(new Set(news.flatMap((r) => r.items))).toEqual(new Set(Object.keys(en.news.items)));
  renderWithProviders(<News />);
  expect(screen.getByRole("heading", { name: "25 de diciembre de 2026 · versión 2026.12.1" })).toBeTruthy();
});
