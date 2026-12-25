// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import LegalNotice from "@/app/(public)/legal-notice/page";
import Privacy from "@/app/(public)/privacy/page";
import { SiteFooter } from "@/components/site-footer";
import { legalEntity } from "@/content/legal-entity";
import { renderWithProviders } from "./render";

// Draft legal pages (landing-legal spec, issue 316): structure per LSSI art. 10 and RGPD art. 13,
// every clause marked as a draft, identity only from legal-entity.ts.
afterEach(cleanup);

it("drafts the aviso legal with one section per LSSI item and the owner's placeholders", () => {
  renderWithProviders(<LegalNotice />);
  expect(screen.getByRole("heading", { level: 1, name: "Legal notice" })).toBeTruthy();
  expect(screen.getByRole("note").textContent).toContain("Draft pending legal review");
  const sections = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(sections).toEqual(["Site owner", "Registry details", "Tax identification number", "Codes of conduct", "Prices"]);
  for (const value of [legalEntity.name, legalEntity.address, legalEntity.nif, legalEntity.registry, legalEntity.email]) expect(screen.getByText(value)).toBeTruthy();
  for (const section of document.querySelectorAll("main section")) expect(within(section as HTMLElement).getByText("Draft")).toBeTruthy();
});

it("drafts the privacy policy with one section per RGPD article 13 item", () => {
  renderWithProviders(<Privacy />);
  expect(screen.getByRole("heading", { level: 1, name: "Privacy policy" })).toBeTruthy();
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(12);
  expect(screen.getByText(/eu-south-2/)).toBeTruthy();
  for (const section of document.querySelectorAll("main section")) expect(within(section as HTMLElement).getByText("Draft")).toBeTruthy();
});


it("links both legal pages from the footer", () => {
  renderWithProviders(<SiteFooter />);
  expect(screen.getByRole("link", { name: "Legal notice" }).getAttribute("href")).toBe("/legal-notice");
  expect(screen.getByRole("link", { name: "Privacy" }).getAttribute("href")).toBe("/privacy");
});
