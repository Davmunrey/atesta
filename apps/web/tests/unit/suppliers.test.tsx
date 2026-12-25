// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AttentionList, useAttention } from "@/components/readiness";
import { SupplierView } from "@/components/supplier-view";
import { SuppliersView } from "@/components/suppliers-view";
import { supplierSummary } from "@/lib/summaries";
import type { Supplier, SupplierSummary } from "@/lib/api/suppliers";
import { renderWithProviders, stubApi } from "./render";

// Supplier register (supplier-register spec).
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-24T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/suppliers";
const summary = (over: Partial<SupplierSummary> = {}): SupplierSummary => ({
  id: "s1", name: "Example Cloud", service: "Email", criticality: "critical", cloud: true, personal_data: false, data_location: "", subcontractors: "", security_contact: "",
  review_months: 12, ended_on: null, created_at: "2026-01-01T00:00:00Z", last_review: null, next_review_on: null, contracts: 0, certificates: 0, expired: 0, next_expiry_on: null, risk: null, risk_outdated: false, ...over,
});
const profile = { name: "Example Cloud", service: "Email", criticality: "critical" as const, cloud: true, personal_data: false, data_location: "", subcontractors: "", security_contact: "", review_months: 12, ended_on: null };
const contract = { id: "d1", kind: "contract" as const, title: "Contract framework", scope: "", issuer: "", location_url: "https://example.test/c", starts_on: "2025-01-01", expires_on: "2026-12-01", terms: ["service_levels" as const], recorded_at: "2025-01-01T00:00:00Z", withdrawn_at: null };
const detail = (over: Partial<Supplier> = {}): Supplier => ({
  ...summary({ expired: 1 }), documents: [contract], reviews: [],
  versions: [{ ...profile, recorded_at: "2026-02-01T00:00:00Z" }, { ...profile, criticality: "low", review_months: 6, recorded_at: "2026-01-01T00:00:00Z" }], ...over,
});

it("counts only suppliers that have not ended", () => {
  expect(supplierSummary([summary(), summary({ next_review_on: "2026-12-01", contracts: 1, expired: 2 }), summary({ ended_on: "2026-01-01", expired: 3 })], "2026-12-24"))
    .toEqual({ active: 2, unreviewed: 1, overdue: 1, expired: 2, rejected: 0, uncovered: 1 });
});

it("leads the register with what needs action and lists each supplier with its state", async () => {
  stubApi({ [`GET ${base}`]: [200, [summary(), summary({ id: "s2", name: "Gestoría", criticality: "low", next_review_on: "2027-05-01", certificates: 1 }), summary({ id: "s3", name: "Antiguo", ended_on: "2026-05-01" })]] });
  renderWithProviders(<SuppliersView org={org("member")} />);
  const lead = (await screen.findByText(/not reviewed and/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Needs action 1 supplier not reviewed and 1 critical supplier with no contract in force.");
  expect(lead.querySelector(".badge")?.getAttribute("data-severity")).toBe("missing"); // nothing is late: amber, not red (issue 663)
  const table = screen.getByRole("region", { name: "Supplier register" });
  expect(within(table).getByRole("link", { name: "Example Cloud" }).getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  expect(within(table).getByText("0 contracts and 1 certificate in force")).toBeTruthy();
  expect(within(table).getByText("Review by 1 May 2027")).toBeTruthy();
  expect(within(table).getByText("Ended on 1 May 2026")).toBeTruthy();
});

it("asks for action on a supplier nobody accepted that is still in use (#669)", async () => {
  const rejected = { reviewed_on: "2026-12-01", outcome: "not_acceptable" as const, impact: "i", measures: "m", recorded_at: "2026-12-01T00:00:00Z" };
  stubApi({ [`GET ${base}`]: [200, [summary({ contracts: 1, next_review_on: "2027-12-01", last_review: rejected })]] });
  renderWithProviders(<SuppliersView org={org("member")} />);
  const lead = (await screen.findByText(/still active/)).closest(".record-summary")!;
  expect(lead.textContent).toBe("Needs action 1 supplier not accepted and still active.");
  expect(within(screen.getByRole("region", { name: "Supplier register" })).getByText("Not acceptable").closest(".badge")?.getAttribute("data-severity")).toBe("missing");
});

it("puts each of a supplier's documents that end in the task list, linked to the supplier", async () => {
  const item = { kind: "supplier_document", id: "s1", overdue: true, due_on: "2026-12-01", due_at: null, clock: null };
  stubApi({ "GET /api/v1/orgs/primary/routines/due": [200, [{ ...item, item_id: "d1", title: "ISO 27001 (Nube)" }, { ...item, item_id: "d2", title: "ENS (Nube)" },
    { ...item, kind: "supplier_unreviewed", item_id: null, title: "Gestoría", overdue: false, due_on: null }]] });
  function Tasks() { return <AttentionList items={useAttention(org("owner"), [])} readiness={[]} org={org("owner")} />; }
  renderWithProviders(<Tasks />);
  const first = await screen.findByRole("link", { name: /ISO 27001 \(Nube\)/ });
  expect(first.getAttribute("href")).toBe("/app/supplier?org=primary&id=s1");
  expect(screen.getByRole("link", { name: /ENS \(Nube\)/ })).toBeTruthy();
  expect(screen.getByText("Record the first review of the supplier “Gestoría”")).toBeTruthy();
});

it("says why nothing needs action", async () => {
  stubApi({ [`GET ${base}`]: [200, [summary({ next_review_on: "2027-05-01", contracts: 1 })]] });
  renderWithProviders(<SuppliersView org={org("auditor")} />);
  expect(await screen.findByText("Every supplier is reviewed and has no expired documents.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add supplier" })).toBeNull();
});

it("shows clauses that are not recorded, the expired contract and what changed", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<SupplierView org={org("auditor")} supplierId="s1" />);
  expect(await screen.findByText("Clauses recorded: service levels.")).toBeTruthy();
  expect(screen.getByText(/^Not recorded: responsibilities, .* and exit and return of data\.$/)).toBeTruthy();
  expect(screen.getByText("Expired on 1 Dec 2026").closest(".badge")?.getAttribute("data-severity")).toBe("overdue");
  expect(screen.getByText("Changed: Criticality and Review period")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^(?!Help)/ })).toBeNull(); // an auditor only reads
});

it("warns about a document that ends within 30 days, as the task list does (#750)", async () => {
  const ends = (id: string, title: string, expires_on: string) => ({ ...contract, id, title, expires_on });
  stubApi({ [`GET ${base}/s1`]: [200, detail({ documents: [ends("d1", "Hoy", "2026-12-24"), ends("d2", "Día 30", "2027-01-23"), ends("d3", "Día 31", "2027-01-24")] })] });
  renderWithProviders(<SupplierView org={org("auditor")} supplierId="s1" />);
  const badge = (text: string) => screen.getByText(text).closest(".badge")?.getAttribute("data-severity");
  await screen.findByText("Hoy");
  expect(badge("Expires on 24 Dec 2026")).toBe("missing");
  expect(badge("Expires on 23 Jan 2027")).toBe("missing");
  expect(badge("In force until 24 Jan 2027")).toBe("done");
});

it("lets a contributor add documents but not review", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<SupplierView org={org("member")} supplierId="s1" />);
  expect(await screen.findByRole("button", { name: "Add a contract or certificate" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record a review" })).toBeNull();
});

it("keeps both forms closed, with one primary button", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<SupplierView org={org("owner")} supplierId="s1" />);
  await screen.findByRole("button", { name: "Record a review" });
  expect(document.querySelectorAll("form")).toHaveLength(0);
  expect(document.querySelectorAll(".button-primary")).toHaveLength(1);
});

it("closes the review's panel once it is recorded", async () => {
  const review = { reviewed_on: "2026-12-24", outcome: "acceptable" as const, impact: "Sin correo", measures: "", recorded_at: "2026-12-24T12:00:00Z" };
  stubApi({ [`GET ${base}/s1`]: [[200, detail()], [200, detail({ reviews: [review] })]], [`POST ${base}/s1/reviews`]: [201, detail({ reviews: [review] })] });
  renderWithProviders(<SupplierView org={org("owner")} supplierId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Record a review" }));
  const panel = within(screen.getByRole("dialog", { name: "Record a review" }));
  fireEvent.change(panel.getByLabelText("Outcome"), { target: { value: "acceptable" } });
  fireEvent.change(panel.getByLabelText(/^What happens if this supplier fails or has an incident/), { target: { value: "Sin correo" } });
  fireEvent.click(panel.getByRole("button", { name: "Record the review" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await screen.findByText(/Sin correo/)).toBeTruthy();
});

it("renews a contract, replacing the earlier one", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`POST ${base}/s1/documents`]: [201, detail()] });
  renderWithProviders(<SupplierView org={org("owner")} supplierId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Add a contract or certificate" }));
  fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "Contrato 2027" } });
  fireEvent.change(screen.getByLabelText("Replaces"), { target: { value: "d1" } });
  fireEvent.click(screen.getByLabelText("Right to audit or to receive reports"));
  fireEvent.click(screen.getByRole("button", { name: "Add document" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ kind: "contract", title: "Contrato 2027", scope: "", issuer: "", location_url: null,
    starts_on: "2026-12-24", expires_on: null, terms: ["audit_right"], replaces: "d1" });
});

it("asks before withdrawing a document", async () => {
  const requests = stubApi({ [`GET ${base}/s1`]: [200, detail()], [`POST ${base}/s1/documents/d1/withdraw`]: [200, detail()] });
  renderWithProviders(<SupplierView org={org("owner")} supplierId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Withdraw “Contract framework”" }));
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(within(screen.getByRole("group", { name: "Withdraw" })).getByRole("button", { name: "Withdraw" }));
  await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
});

it("requires the measures unless the outcome is acceptable, in English too", async () => {
  stubApi({ [`GET ${base}/s1`]: [200, detail()] });
  renderWithProviders(<SupplierView org={org("owner")} supplierId="s1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Record a review" }));
  const outcome = screen.getByLabelText("Outcome");
  expect((screen.getByLabelText("Measures agreed (optional)") as HTMLTextAreaElement).required).toBe(false);
  fireEvent.change(outcome, { target: { value: "not_acceptable" } });
  expect((screen.getByLabelText("Measures agreed") as HTMLTextAreaElement).required).toBe(true);
});
