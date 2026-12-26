// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import { framework, preparationFramework, requirementGuidance, transposition } from "../fixtures/framework";
import { renderWithProviders, stubApi } from "./render";

const path = "GET /api/v1/orgs/primary/frameworks/synthetic_alpha";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const render = () => renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" />);

it("explains template boundaries and offers preparation without fabricating coverage", async () => {
  stubApi({ [path]: [200, preparationFramework] }); render();
  expect(await screen.findByRole("heading", { name: "Preparation template" })).toBeTruthy();
  expect(screen.getByText(/^Not validated yet: /)).toBeTruthy(); // said once on the page
  expect(screen.getByRole("link", { name: "0 available requirements" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "1 preparation guide" }).getAttribute("href")).toBe("#preparation-controls-heading");
  expect(screen.getByText("Reviewed requirements and mappings are missing.")).toBeTruthy();
  expect(screen.getByText("synthetic_access_check")).toBeTruthy();
  expect(screen.queryByText(/%/)).toBeNull();
});

it("shows official selection rules separately from recorded status", async () => {
  stubApi({ [path]: [200, { ...framework, requirements: [{ ...framework.requirements[0], guidance: requirementGuidance }] }] }); render();
  expect(await screen.findByRole("table")).toBeTruthy();
  expect(screen.getByRole("rowheader", { name: "BAJO" })).toBeTruthy();
  expect(screen.getByText("+ [R1 o R2]")).toBeTruthy();
  // The table is headed by the official sentence; its symbols and the repeated paragraph are not in view.
  expect(screen.queryByText(requirementGuidance.selection_basis!)).toBeNull();
  const paragraph = document.querySelector(".requirement-guidance details > .official-text")!;
  expect([paragraph.textContent, paragraph.getAttribute("lang")]).toEqual([requirementGuidance.applicability_es, "es"]);
  expect(screen.getByText(requirementGuidance.official_text_es!).closest("blockquote")!.getAttribute("lang")).toBe("es");
  expect(within(document.querySelector("details.requirement-row")!).getByText("Not passed")).toBeTruthy();
});

it("prioritizes failures and open work before passed requirements", async () => {
  stubApi({ [path]: [200, { ...framework, requirements: [...framework.requirements].reverse() }] }); render();
  await screen.findByRole("heading", { level: 1, name: framework.name });
  const rows = Array.from(document.querySelectorAll("details.requirement-row"));
  expect(rows.map((row) => row.querySelector("summary .requirement-code")?.textContent)).toEqual(["R1", "R2", "R3", "R4", "OLD"]);
  expect(rows[0]?.getAttribute("open")).toBe("");
});

it("separates recorded states, current guidance and missing observations", async () => {
  stubApi({ [path]: [200, framework] }); render();
  expect(await screen.findByRole("heading", { level: 1, name: "Synthetic Alpha" })).toBeTruthy();
  expect(screen.getByText(/The catalog has changed since this assessment/)).toBeTruthy();
  const row = screen.getByText("Test account protection").closest("details")!;
  expect(within(row).getByText("Not passed")).toBeTruthy();
  expect(within(row).getAllByText("No observation").length).toBeGreaterThan(0);
  expect(within(row).getByText(framework.requirements[0]!.controls[0]!.description_en!)).toBeTruthy();
  expect(within(row).getByRole("link", { name: "example.test · guide" }).getAttribute("href")).toBe("https://example.test/guide");
  expect(within(row).queryByRole("link", { name: "javascript:alert(1)" })).toBeNull();
  expect(screen.getByText("Historical requirement without a current entry")).toBeTruthy();
});

it("filters gaps by state and searches requirement and configuration text", async () => {
  stubApi({ [path]: [200, framework] }); render();
  const filter = await screen.findByRole("button", { name: "Not passed 1" });
  fireEvent.click(filter);
  expect(filter.getAttribute("aria-pressed")).toBe("true");
  expect(screen.queryByText("Checked record")).toBeNull();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "synthetic_access_check" } });
  expect(screen.getByText("Test account protection")).toBeTruthy();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "absent" } });
  expect(screen.getByText("No matching requirements")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByText("Checked record")).toBeTruthy();
});

it("explains an empty unassessed framework without a fabricated percentage", async () => {
  stubApi({ [path]: [200, { ...framework, snapshot: null, requirements: [] }] }); render();
  expect(await screen.findByText("This framework has no available requirements yet")).toBeTruthy();
  expect(screen.getByText("There is no recorded assessment for this framework yet.")).toBeTruthy();
  expect(screen.queryByText(/%/)).toBeNull();
});

it("recovers after a failed read and refreshes the same framework", async () => {
  const requests = stubApi({ [path]: [[503, {}], [200, framework]] }); render();
  expect(await screen.findByRole("alert")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { level: 1 })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Refresh results" }));
  // The register is a separate read; count only the framework detail requests.
  expect(requests.filter((r) => new URL(r.url).pathname.endsWith("/frameworks/synthetic_alpha"))).toHaveLength(3);
});

it("shows loading while a framework read is pending", () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))); render();
  expect(screen.getByRole("status").textContent).toContain("Loading requirements");
  expect(screen.queryByText("Synthetic Alpha")).toBeNull();
});

const expectedEvidence = { reviewed_by: null, items: [
  { es: "Registro de altas y bajas de cuentas.", en: "Record of accounts created and removed.", ref: { guide: "CCN-STIC 808", edition: "2026-04", section: "6.2.2.2 (op.acc.1)", page: 32 } },
] };

it("lists the evidence a guide expects under the requirement, cited and marked as a candidate", async () => {
  stubApi({ [path]: [200, { ...framework, requirements: [{ ...framework.requirements[0], guidance: { ...requirementGuidance, expected_evidence: expectedEvidence } }] }] }); render();
  const disclosure = (await screen.findByText(/Evidence the guide proposes/)).closest("details")!;
  expect(disclosure.className).toContain("row-section");
  expect(within(disclosure).getByText("Record of accounts created and removed.")).toBeTruthy();
  expect(within(disclosure).getByText("Reference: CCN-STIC 808 (April 2026), section 6.2.2.2 (op.acc.1), p. 32")).toBeTruthy();
  expect(within(disclosure).getByText(/Pending qualified review/)).toBeTruthy();
});

it("reads the expected evidence in English", async () => {
  stubApi({ [path]: [200, { ...framework, requirements: [{ ...framework.requirements[0], guidance: { ...requirementGuidance, expected_evidence: expectedEvidence } }] }] });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" />);
  expect(await screen.findByText("Record of accounts created and removed.")).toBeTruthy();
  expect(screen.getByText("Reference: CCN-STIC 808 (April 2026), section 6.2.2.2 (op.acc.1), p. 32")).toBeTruthy();
});

it("names the reviewer and the date once the owner signs the expected evidence", async () => {
  const signed = { ...expectedEvidence, reviewed_by: "David Muñoz", reviewed_on: "2026-11-23" };
  stubApi({ [path]: [200, { ...framework, requirements: [{ ...framework.requirements[0], guidance: { ...requirementGuidance, expected_evidence: signed } }] }] }); render();
  const disclosure = (await screen.findByText(/Evidence the guide proposes/)).closest("details")!;
  expect(within(disclosure).getByText(/reviewed by David Muñoz on 23 November 2026/)).toBeTruthy();
  expect(within(disclosure).queryByText(/Awaiting review/)).toBeNull();
});

it("shows Spain's line of the transposition record with its date, caveat and review state", async () => {
  stubApi({ [path]: [200, { ...framework, transposition }] }); render();
  const panel = within(await screen.findByRole("region", { name: "National transposition" }));
  expect(panel.getByText(/No national measure notified in EUR-Lex as of 24 Nov 2026/).textContent).toMatch(/^Spain/);
  expect(panel.getByText("Awaiting review")).toBeTruthy();
  expect(panel.getByText(/A notified measure does not mean transposition is complete/)).toBeTruthy();
  expect(panel.getByText(/EU Publications Office, checked on 24 Nov 2026/)).toBeTruthy();
  expect(panel.getByText("2 other Member States")).toBeTruthy();
  const title = panel.getByText("Bundesgesetz (synthetisch)");
  expect(title.getAttribute("lang")).toBe("de");
  expect(panel.getByText("Loi (synthétique)").getAttribute("lang")).toBe(""); // several official languages: unknown
  expect(panel.getByText("Cita sintética.").closest("blockquote")!.getAttribute("lang")).toBe("es");
});

it("drops the review mark once the record is signed, and reads in English", async () => {
  stubApi({ [path]: [200, { ...framework, transposition: { ...transposition, reviewed_by: "Synthetic Reviewer", reviewed_on: "2026-12-01" } }] });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" />);
  const panel = within(await screen.findByRole("region", { name: "National transposition" }));
  expect(panel.queryByText("Awaiting review")).toBeNull();
  expect(panel.getByText(/No national measure notified in EUR-Lex as of 24 Nov 2026/).textContent).toMatch(/^Spain/);
  expect(panel.getByText("2 other Member States")).toBeTruthy();
  expect(panel.getByText("Bundesgesetz (synthetisch)").getAttribute("lang")).toBe("de"); // never translated
  expect(panel.getByText("Synthetic summary.")).toBeTruthy();
});

it("shows nothing about transposition for a framework without a record", async () => {
  stubApi({ [path]: [200, framework] }); render();
  await screen.findByRole("heading", { level: 1, name: "Synthetic Alpha" });
  expect(screen.queryByText("National transposition")).toBeNull();
});

it("says that a draft is not validated, and nothing of a released one", async () => {
  stubApi({ [path]: [200, framework] }); render();
  expect(await screen.findByText(/^Not validated yet: .* there is no score\.$/)).toBeTruthy();
  cleanup();
  stubApi({ [path]: [200, { ...framework, status: "released" }] }); render();
  await screen.findByRole("heading", { name: "Synthetic Alpha" });
  expect(screen.queryByText(/^Not validated yet/)).toBeNull();
});

it("says it on the page of one measure too, and nothing about it in the sources of a released one", async () => {
  const code = framework.requirements[0]!.code;
  const one = () => renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" measure={code} />);
  stubApi({ [path]: [200, framework] }); one();
  expect(await screen.findByText(/^Not validated yet: /)).toBeTruthy();
  cleanup();
  stubApi({ [path]: [200, { ...preparationFramework, status: "released" }] }); render();
  await screen.findByRole("heading", { name: "Preparation template" });
  expect(screen.queryByText(/not validated yet/i)).toBeNull();
});
