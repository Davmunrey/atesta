// @vitest-environment jsdom
/** /security and /consultancies (landing-legal amendment A3, issue 381). */
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Consultoras from "@/app/(public)/consultancies/page";
import Seguridad from "@/app/(public)/security/page";
import { LINKS, PAGES } from "@/components/public/site-map";
import en from "../../messages/en.json";
import { renderWithProviders } from "./render";

vi.mock("next/navigation", () => ({ usePathname: () => "/security" }));
afterEach(cleanup);

function words(value: unknown): number {
  if (typeof value === "string") return value.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  if (value && typeof value === "object") return Object.values(value).reduce((n: number, v) => n + words(v), 0);
  return 0;
}

/** What these pages must never claim (owner and coordinator, 2026-11-23 and 2026-11-24). */
const OVERCLAIMS = /certificad|certified|pentest|penetration|auditad[oa] por|audited by|partner|socio|nuestros clientes|our customers|confían|trusted by|\d+\s?%|99[.,]9/i;

it("keeps the copy within the A3 budgets: /security 400 words, /consultancies 300", () => {
  const messages = en;
  expect(words(messages.security)).toBeLessThanOrEqual(400);
  expect(words(messages.consultancies)).toBeLessThanOrEqual(300);
  expect(words(messages.security)).toBeGreaterThan(150);
  expect(words(messages.consultancies)).toBeGreaterThan(60);
});

it("makes no certification, pentest, figure, partner or customer claim in", () => {
  const messages = en;
  expect(JSON.stringify(messages.security)).not.toMatch(OVERCLAIMS);
  expect(JSON.stringify(messages.consultancies)).not.toMatch(OVERCLAIMS);
});

it("turns both pages on in the site map", () => {
  expect(PAGES.security).toBe(true);
  expect(PAGES.consultancies).toBe(true);
  expect(LINKS.map((l) => l.href)).toEqual(expect.arrayContaining(["/security", "/consultancies"]));
});

it("/security says hosting is designed for eu-south-2, not live, and draws what Grulla can touch", () => {
  renderWithProviders(<Seguridad />);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  const main = screen.getByRole("main");
  expect(main.textContent).toContain("designed to be deployed in AWS eu-south-2 (Aragón)");
  expect(main.textContent).not.toMatch(/Muñoz|Davmunrey/);
  const diagram = screen.getByRole("figure", { name: /What Grulla can touch/i });
  for (const name of ["Microsoft 365", "Google Workspace"]) {
    const item = within(diagram).getByText(name).closest("li") as HTMLElement;
    expect(item.textContent).toContain("Coming soon");
  }
  expect(diagram.textContent).toMatch(/No write permissions/i);
});

it("/security names both residency exceptions of ADR-007", () => {
  renderWithProviders(<Seguridad />);
  const text = screen.getByRole("main").textContent ?? "";
  expect(text).toContain("Paris");
  expect(text).toContain("CloudFront");
});

it("/consultancies shows a sample portfolio with the console's own column names and fictitious clients", () => {
  renderWithProviders(<Consultoras />);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  const view = screen.getByRole("figure", { name: en.consultancies.view });
  expect(view.textContent).toContain("Sample data");
  const headers = within(view).getAllByRole("columnheader").map((th) => th.textContent);
  expect(headers).toEqual([en.portfolio.organization, en.portfolio.assessed, en.portfolio.overdue, en.portfolio.routines, en.portfolio.lastAssessed]);
  const names = within(view).getAllByRole("rowheader").map((th) => th.textContent);
  expect(names.length).toBeGreaterThanOrEqual(3);
  for (const name of names) expect(name).toMatch(/Example/);
});

it("/consultancies prints a sample cover with the consultancy beside the Grulla mark, and says who can remove it (A8)", () => {
  renderWithProviders(<Consultoras />);
  const cover = screen.getByRole("figure", { name: en.consultancies.brand.view });
  expect(cover.textContent).toContain("Sample data");
  expect(cover.textContent).toContain(`${en.consultancyBrand.preparedWith} Example Consultancy`);
  expect(screen.getByText(/beside the Grulla name, not instead of it.*can remove it/)).toBeTruthy();
});
