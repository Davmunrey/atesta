// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RecordsGlance } from "@/components/records-glance";
import { overdueTrainings } from "@/lib/summaries";
import { renderWithProviders, stubApi } from "./render";

// Records at a glance on the overview (ui-polish spec, issue 287).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const base = "/api/v1/orgs/primary";
const campaign = (id: string, closes: string, closed: boolean) => ({ id, title: id, material_url: "https://example.com", closes_on: closes, created_at: "2026-11-01T00:00:00Z", closed_at: closed ? "2026-11-02T00:00:00Z" : null, acknowledged: 1 });

it("counts open trainings past their closing date", () => {
  expect(overdueTrainings([campaign("a", "2026-11-01", false), campaign("b", "2026-11-01", true), campaign("c", "2026-12-01", false)], "2026-11-23")).toBe(1);
});

it("says when the last one closed when nothing is open, and claims no more than that (#669)", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, []], [`GET ${base}/incidents`]: [200, []], [`GET ${base}/suppliers`]: [200, []],
    [`GET ${base}/access-reviews`]: [200, [{ id: "a", title: "a", system: "M365", due_on: null, created_at: "2024-03-01T00:00:00Z", closed_at: "2024-03-02T12:00:00Z", total: 1, keep: 1, revoke: 0, pending: 0 }]],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2026-11-02", true)]],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  const row = (name: string) => screen.getByRole("link", { name }).closest("tr")!.textContent;
  await screen.findByText("No hay revisiones abiertas. La última se cerró el 2 mar 2024.");
  expect(row("Revisiones de acceso")).toContain("Nada pendiente");
  expect(row("Formación")).toContain("Nada pendienteNo hay formaciones abiertas. La última se cerró el 2 nov 2026.");
});

it("lists policies, access reviews, training, incidents, suppliers, audits, continuity, risks and privacy in order, each with a written state and its summary", async () => {
  stubApi({
    [`GET ${base}/policies`]: [200, [{ id: "p", title: "p", location_url: "https://example.com/p", review_months: 12, created_at: "2026-01-01T00:00:00Z", latest: null, next_review_on: null }]],
    [`GET ${base}/access-reviews`]: [200, []],
    [`GET ${base}/training-campaigns`]: [200, [campaign("t", "2999-01-01", false)]],
    [`GET ${base}/incidents`]: [500, { error: { code: "internal" } }],
    [`GET ${base}/suppliers`]: [200, []],
    [`GET ${base}/internal-audits`]: [200, []],
    [`GET ${base}/continuity`]: [200, []],
    [`GET ${base}/risks`]: [200, { risks: [], analyses: [], appetite: null }],
    [`GET ${base}/privacy/register`]: [200, { profile: null, activities: [], reviews: [], next_review_on: null, processors: [] }],
    [`GET ${base}/privacy/requests`]: [200, []],
  });
  renderWithProviders(<RecordsGlance org={owner} />);
  const table = await screen.findByRole("table", { name: "Registros" });
  await vi.waitFor(() => { if (within(table).queryAllByText("Cargando…").length > 0) throw new Error("still loading"); });
  const rows = within(table).getAllByRole("row").slice(1).map((row) => [...row.querySelectorAll("th, td")].map((cell) => cell.textContent));
  expect(rows).toEqual([
    ["Políticas", "Requiere acción", "1 política sin aprobar."],
    ["Revisiones de acceso", "Sin registros", "Aún no hay revisiones de acceso."],
    ["Formación", "Nada pendiente", "Las formaciones abiertas están en plazo."],
    ["Incidentes", "—", "No se pudo cargar."],
    ["Proveedores", "Sin registros", "Aún no hay proveedores registrados."],
    ["Auditorías internas", "Sin registros", "Aún no hay auditorías planificadas."],
    ["Continuidad de negocio", "Sin registros", "Aún no hay servicios registrados."],
    ["Riesgos", "Sin registros", "Aún no hay riesgos registrados."],
    ["Privacidad", "Sin registros", "Aún no hay actividades de tratamiento ni solicitudes."],
  ]);
  expect(within(table).getByRole("link", { name: "Políticas" }).getAttribute("href")).toBe("/app/policies?org=primary");
  expect(within(table).getByRole("link", { name: "Incidentes" }).getAttribute("href")).toBe("/app/incidents?org=primary");
});
