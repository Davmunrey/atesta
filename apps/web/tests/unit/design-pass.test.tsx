// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrameworkDetailView } from "@/components/framework-detail";
import { PoliciesView } from "@/components/policies-view";
import { type Attention, AttentionList } from "@/components/readiness";
import { framework } from "../fixtures/framework";
import { renderWithProviders, stubApi } from "./render";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

// The second design pass (design-pass spec).
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; });

const base = "/api/v1/orgs/primary";
const org = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };

it("opens the create form from the header, focuses it, and gives the focus back once saved or closed", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []], [`POST ${base}/policies`]: [201, { id: "p1", title: "x", location_url: "https://example.test", review_months: 12, latest: null, next_review_on: null }] });
  renderWithProviders(<PoliciesView org={org} />);
  const button = await screen.findByRole("button", { name: "New policy" });
  expect(screen.queryByLabelText("Policy name")).toBeNull();
  button.focus();
  fireEvent.click(button);
  expect(screen.getByRole("dialog", { name: "New policy" })).toBeTruthy();
  expect(document.activeElement).toBe(within(screen.getByRole("dialog")).getAllByRole("radio")[0]); // the form's first question
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByLabelText("Policy name")).toBeNull();
  expect(document.activeElement).toBe(button);
  fireEvent.click(button);
  fireEvent.change(screen.getByLabelText("Policy name"), { target: { value: "Uso aceptable" } });
  fireEvent.click(screen.getByLabelText("Elsewhere, with a link"));
  fireEvent.change(screen.getByLabelText("Link to the document (https)"), { target: { value: "https://example.test/p" } });
  fireEvent.click(screen.getByRole("button", { name: "Add policy" }));
  await waitFor(() => expect(screen.queryByLabelText("Policy name")).toBeNull());
});

it("asks before it closes a form someone has typed in (less-text spec)", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []], [`GET ${base}/policy-templates`]: [200, []] });
  renderWithProviders(<PoliciesView org={org} />);
  fireEvent.click(await screen.findByRole("button", { name: "New policy" }));
  const name = screen.getByLabelText("Policy name") as HTMLInputElement;
  fireEvent.input(name, { target: { value: "Uso aceptable" } });
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.getByRole("alert").textContent).toContain("There are unsaved changes.");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(name.value).toBe("Uso aceptable");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("keeps the explanation of a page behind its help button (less-text spec)", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []] });
  renderWithProviders(<PoliciesView org={org} />);
  const help = await screen.findByRole("button", { name: "Help: Policies" });
  const tip = document.getElementById(help.getAttribute("popovertarget")!)!;
  expect(tip.getAttribute("popover")).toBe("auto");
  expect(tip.textContent).toContain("Write your policies from a template");
});

it("opens each figure of a framework in the side panel, and a link to its corrective actions too (less-text spec)", async () => {
  const at = `${base}/frameworks/synthetic_alpha`;
  const register = { framework_key: "synthetic_alpha", scope: { axis_values: { tier: "HIGH" }, decided_at: "2026-11-22T10:00:00Z", framework_version: "1.0" }, review: null, axes: { tier: { levels: ["LOW", "HIGH"] } }, profiles: [], term_labels: [], groups_es: [], scope_guide: null, maturity_scale: null,
    items: framework.requirements.map((r) => ({ code: r.code, proposal: { decision: "undecided", basis: "" }, assessment: null, has_evidence: false })) };
  stubApi({ [`GET ${at}`]: [200, { ...framework, snapshot: null }], [`GET ${at}/register`]: [200, register], [`GET ${at}/corrective-actions`]: [200, []] });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  fireEvent.click(await screen.findByRole("button", { name: /^Scope.*HIGH$/ }));
  expect(within(screen.getByRole("dialog", { name: "Define the scope" })).getByRole("button", { name: "Change scope" })).toBeTruthy();
  cleanup();
  window.location.hash = "#corrective-actions";
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="admin" />);
  expect(await within(await screen.findByRole("dialog", { name: "Corrective actions" })).findByRole("button", { name: "Add action" })).toBeTruthy();
});

it("says what an empty register is for", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, []] });
  renderWithProviders(<PoliciesView org={org} />);
  expect(await screen.findByText(/An auditor asks for every policy approved and reviewed on time/)).toBeTruthy();
});

const task = (n: number, group: Attention["group"]): Attention => ({ key: `t${n}`, severity: group === 1 ? "overdue" : "pending", area: "measures", group, due: n, text: `Tarea ${n}`, href: "#" });
it.each([[7, 0, 5], [7, 6, 6], [5, 0, 5]])("of %i tasks with %i overdue, shows %i and folds the rest", (total, overdue, shown) => {
  renderWithProviders(<AttentionList items={Array.from({ length: total }, (_, i) => task(i, i < overdue ? 1 : 3))} readiness={[]} org={org} />);
  expect(document.querySelectorAll(".next-task")).toHaveLength(1);
  expect(document.querySelectorAll(".queue-rest > .attention-list > li")).toHaveLength(shown - 1);
  const more = document.querySelector(".attention-more > summary");
  expect(more?.textContent).toBe(total > shown ? `See ${total - shown === 1 ? "1 more task" : `${total - shown} more tasks`}` : undefined);
});

const COUNT = 24; // over the fold
const codes = Array.from({ length: COUNT }, (_, i) => `${i < 12 ? "a" : "b"}.${i + 1}`);
const done = { applicability: "applies", implementation: "implemented", regularly_reviewed: true, justification: "", performed_by: "", performed_on: null,
  evidence_statement_ids: [], notes: "", maturity: null, recorded_by: "u1", recorded_at: "2026-11-20T10:00:00Z" };
async function register() {
  const [sample] = framework.requirements;
  stubApi({
    [`GET ${base}/frameworks/synthetic_alpha`]: [200, { ...framework, requirements: codes.map((code) => ({ ...sample, code, title_es: `Medida ${code}`, title_en: `Measure ${code}` })) }],
    [`GET ${base}/frameworks/synthetic_alpha/register`]: [200, { framework_key: "synthetic_alpha", framework_version: "1", catalog_version: null, axes: {}, profiles: [], scope_guide: null,
      maturity_scale: null, groups_es: [], term_labels: [], scope: null, review: null, items: codes.map((code, i) => ({ code, title_es: code, title_en: null, selection_basis: null,
        proposal: { decision: "undecided", rule: null, level: null }, assessment: i < 12 ? done : null, assignment: null, has_evidence: false })) }],
  });
  renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" role="owner" />);
  await screen.findByRole("button", { name: "Open all groups" });
}
const open = () => [...document.querySelectorAll<HTMLDetailsElement>("details.requirement-group")].map((g) => [g.id, g.open]);

it("folds a long register to the group with the next pending measure, and opens or closes all", async () => {
  await register();
  expect(open()).toEqual([["group-a", false], ["group-b", true]]);
  fireEvent.click(screen.getByRole("button", { name: "Open all groups" }));
  expect(open().every(([, o]) => o)).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close all groups" }));
  expect(open().some(([, o]) => o)).toBe(false);
});

it("shows what a filter finds, and opens the group of a linked measure", async () => {
  window.location.hash = "#req-a.3";
  await register();
  await waitFor(() => expect(open()[0]).toEqual(["group-a", true]));
  expect(document.querySelector<HTMLDetailsElement>("[id='req-a.3']")!.open).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close all groups" }));
  fireEvent.click(screen.getByRole("button", { name: /^Implemented 12/ }));
  expect(open()).toEqual([["group-a", true]]);
  expect(within(document.querySelector<HTMLElement>("#group-a")!).getByText("Measure a.1")).toBeTruthy();
});
