// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import BillingPage from "@/app/organization/billing/page";
import PlanPage from "@/app/organization/plan/page";
import { renderAs, stubApi } from "./render";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), useSearchParams: () => new URLSearchParams("id=o-1") }));
beforeEach(() => push.mockReset());
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const org = {
  id: "o-1", name: "Clínica Norte S.L.", created_at: "2026-10-01T10:00:00Z", trial_ends_at: "2026-12-01T10:00:00Z", trial_ended: false,
  last_activity: null, state: "active", suspended_at: null, suspension_reason: null, closure: null, erasure: null,
  plan: { plan: "from_50", default: false, addons: [], note: "", updated_at: "2026-11-20T09:00:00Z" },
  billing: { view: "full", legal_name: "Clínica Norte", tax_id: "B12345678", address_line1: "Calle Mayor 1", address_line2: null, postal_code: "28001",
    city: "Madrid", region: "Madrid", country: "ES", contact_email: "facturas@example.test", complete: true, updated_at: "2026-11-20T09:00:00Z" },
  members: {}, pending_invitations: 0, connections: { by_provider: {}, health: "ok", in_use: 2, limit: null },
  scans: { last_30_days: {}, last_finished: null }, api_keys: 0, api_calls_30_days: 0,
};
const ENS = { key: "ens_rd311_2022", name: "ENS · RD 311/2022", levels: null };
const NIS2 = { key: "nis2", name: "NIS2", levels: null };
// Every real plan has everything: these are limited, for the checks of what a change does.
const plans = { plans: [
  { plan: "under_20", connector_limit: 1, features: [], frameworks: [{ ...ENS, levels: ["BÁSICA"] }] },
  { plan: "from_20_to_49", connector_limit: 3, features: ["daily_monitoring", "evidence_export", "policy_ai_review"], frameworks: [ENS] },
  { plan: "from_50", connector_limit: null, features: ["daily_monitoring", "evidence_export", "policy_ai_review", "questionnaire_autofill", "trust_center"], frameworks: [ENS, NIS2] },
], addons: ["daily_monitoring", "evidence_export", "ens_extra", "policy_ai_review", "questionnaire_autofill", "trust_center"],
  framework_addons: [{ addon: "ens_extra", frameworks: [{ ...ENS, levels: ["MEDIA"] }, NIS2] }] };

it("previews what a plan change does, warns about connections over the limit, and saves with a reason", async () => {
  const requests = stubApi({ "GET /api/v1/organizations/o-1": [200, org], "GET /api/v1/plans": [200, plans],
    "PUT /api/v1/organizations/o-1/subscription": [200, { plan: "under_20", previous_plan: null, addons: ["trust_center"] }] });
  renderAs("billing", <PlanPage />);
  fireEvent.change(await screen.findByLabelText("Plan"), { target: { value: "under_20" } });
  const preview = within(screen.getByRole("region", { name: "What changes" }));
  expect(preview.getByText("no limit → 1 connection")).toBeTruthy();
  expect(preview.getByText(/Trust center/)).toBeTruthy();
  expect(preview.getByRole("note").textContent).toContain("uses 2 connections and the new plan allows 1");
  expect(screen.getByText("ens_extra").className).toBe("font-mono");
  fireEvent.click(screen.getByLabelText("Trust center"));
  const save = screen.getByRole("button", { name: "Save the plan" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Internal reason"), { target: { value: " Contrato firmado " } });
  fireEvent.click(save);
  await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/organization?id=o-1"));
  const put = requests.find((r) => r.method === "PUT")!;
  expect(await put.json()).toEqual({ plan: "under_20", addons: ["trust_center"], note: "", reason: "Contrato firmado" });
});

it("proposes no size when no plan is set, and hides add-ons when there are none", async () => {
  stubApi({ "GET /api/v1/organizations/o-1": [200, { ...org, plan: { ...org.plan, default: true, updated_at: null } }],
    "GET /api/v1/plans": [200, { ...plans, addons: [], framework_addons: [] }] });
  renderAs("billing", <PlanPage />);
  const plan = await screen.findByLabelText("Plan") as HTMLSelectElement;
  expect([plan.value, plan.selectedOptions[0]!.textContent]).toEqual(["", "Choose the size of its staff"]);
  expect(document.getElementById(plan.getAttribute("aria-describedby")!)!.textContent).toContain("not how many use Grulla");
  expect(screen.queryByRole("group", { name: "Add-ons" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Internal reason"), { target: { value: "Signed" } });
  const save = screen.getByRole("button", { name: "Save the plan" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(plan, { target: { value: "from_20_to_49" } });
  expect([save.disabled, plan.selectedOptions[0]!.textContent]).toEqual([false, "20 to 49 people"]);
});

it("lets staff take away an add-on that is no longer offered", async () => {
  const requests = stubApi({ "GET /api/v1/organizations/o-1": [200, { ...org, plan: { ...org.plan, addons: ["trust_center"] } }],
    "GET /api/v1/plans": [200, { ...plans, addons: [], framework_addons: [] }],
    "PUT /api/v1/organizations/o-1/subscription": [200, { plan: "from_50", previous_plan: "from_50", addons: [] }] });
  renderAs("billing", <PlanPage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Trust center", checked: true }));
  fireEvent.change(screen.getByLabelText("Internal reason"), { target: { value: "Signed" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the plan" }));
  await vi.waitFor(() => expect(push).toHaveBeenCalled());
  expect(await requests.find((r) => r.method === "PUT")!.json()).toMatchObject({ addons: [] });
});

it("lists the frameworks a plan and its add-ons gain and lose, with the levels that change", async () => {
  stubApi({ "GET /api/v1/organizations/o-1": [200, org], "GET /api/v1/plans": [200, plans] });
  renderAs("billing", <PlanPage />);
  const plan = await screen.findByLabelText("Plan");
  const row = (label: string) => screen.getByText(label).closest("div")!.textContent!.replace(label, "");
  expect([row("Frameworks gained"), row("Frameworks lost")]).toEqual(["None", "None"]);
  fireEvent.change(plan, { target: { value: "under_20" } });
  expect(row("Frameworks lost")).toBe("ENS · RD 311/2022 (down to BÁSICA only)NIS2");
  fireEvent.click(screen.getByLabelText("ens_extra")); // an add-on gives NIS2 back and adds a level
  expect(row("Frameworks lost")).toBe("ENS · RD 311/2022 (down to BÁSICA, MEDIA only)");
  cleanup();
  stubApi({ "GET /api/v1/organizations/o-1": [200, { ...org, plan: { ...org.plan, plan: "under_20" } }], "GET /api/v1/plans": [200, plans] });
  renderAs("billing", <PlanPage />);
  fireEvent.change(await screen.findByLabelText("Plan"), { target: { value: "from_50" } });
  expect([row("Frameworks gained"), row("Frameworks lost")]).toEqual(["ENS · RD 311/2022 (every level)NIS2", "None"]);
});

it("marks the billing field the API refuses and keeps the form", async () => {
  stubApi({ "GET /api/v1/organizations/o-1": [200, org],
    "PUT /api/v1/organizations/o-1/billing-profile": [422, { detail: { code: "operator.invalid_field", field: "tax_id" } }] });
  renderAs("admin", <BillingPage />);
  const tax = await screen.findByLabelText("Tax ID") as HTMLInputElement;
  expect(tax.value).toBe("B12345678");
  fireEvent.change(tax, { target: { value: "123" } });
  fireEvent.change(screen.getByLabelText("Country"), { target: { value: "es" } });
  expect((screen.getByLabelText("Country") as HTMLInputElement).value).toBe("ES");
  fireEvent.change(screen.getByLabelText("Internal reason"), { target: { value: "Correction" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the billing details" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Check the marked field: its format is not valid.");
  expect(tax.getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById(tax.getAttribute("aria-describedby")!)!.textContent).toBe("This field's format is not valid.");
  expect(document.activeElement).toBe(tax);
  expect(push).not.toHaveBeenCalled();
});

it("sends empty optional fields as null and goes back to the organization", async () => {
  const requests = stubApi({ "GET /api/v1/organizations/o-1": [200, org], "PUT /api/v1/organizations/o-1/billing-profile": [200, { changed: ["city"], updated_at: null }] });
  renderAs("billing", <BillingPage />);
  fireEvent.change(await screen.findByLabelText("City"), { target: { value: " Toledo " } });
  fireEvent.change(screen.getByLabelText("Internal reason"), { target: { value: "Change of address" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the billing details" }));
  await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/organization?id=o-1"));
  const body = await requests.find((r) => r.method === "PUT")!.json();
  expect(body).toMatchObject({ city: "Toledo", address_line2: null, tax_id: "B12345678", reason: "Change of address" });
});

it("support reads that the role does not allow it, and nothing is asked of the API", async () => {
  const requests = stubApi({});
  renderAs("support", <PlanPage />);
  expect(await screen.findByText("Your role does not allow this action.")).toBeTruthy();
  cleanup();
  renderAs("support", <BillingPage />);
  expect(await screen.findByText("Your role does not allow this action.")).toBeTruthy();
  expect(requests.filter((r) => r.url.includes("/plans") || r.method !== "GET")).toEqual([]);
});
