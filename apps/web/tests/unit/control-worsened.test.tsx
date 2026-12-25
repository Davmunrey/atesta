// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AttentionList, useAttention } from "@/components/readiness";
import { renderWithProviders, stubApi } from "./render";

// Controls that stop passing (control-regressions spec).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const item = { id: "r1", item_id: null, due_at: null, clock: null, due_on: null, overdue: false };
const worsened = { ...item, kind: "control_worsened", title: "Doble factor", title_en: "Two factors", detected_on: "2026-12-20", framework_key: "alpha", requirement_code: "A.1" };
const review = { ...item, id: "p1", kind: "policy_unapproved", title: "Copias" };
function Tasks() { return <AttentionList items={useAttention(org, [])} readiness={[]} org={org} />; }

it("puts a control that got worse before the rest, linked to its measure", async () => {
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [review, worsened, { ...worsened, id: "r2", title: "Sin marco", title_en: "No framework", framework_key: null, requirement_code: null }]] });
  renderWithProviders(<Tasks />);
  const link = await screen.findByRole("link", { name: "“Two factors” no longer passes its check (seen on 20 Dec 2026)" });
  expect(link.getAttribute("href")).toBe("/app/framework?org=primary&framework=alpha&measure=A.1");
  expect(link.closest("li")!.textContent).toContain("Got worse");
  expect(screen.getByRole("link", { name: /No framework/ }).getAttribute("href")).toBe("/app/frameworks?org=primary");
  expect(screen.getAllByRole("listitem")[0]!.contains(link)).toBe(true);
});

it("reads in English with the control's English title", async () => {
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [worsened]] });
  renderWithProviders(<Tasks />);
  await waitFor(() => expect(screen.getByRole("link", { name: /“Two factors” no longer passes its check/ })).toBeTruthy());
});
