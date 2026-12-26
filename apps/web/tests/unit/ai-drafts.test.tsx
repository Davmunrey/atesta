// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuditView } from "@/components/audit-view";
import { ClientQuestionnaireView } from "@/components/client-questionnaire-view";
import { PolicyView } from "@/components/policy-view";
import { SettingsView } from "@/components/settings-view";
import { renderWithProviders, stubApi } from "./render";

// Drafts by AI (ai-drafts spec): off by default, read before use, and never saved by themselves.
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-25T12:00:00Z")); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const org = (role: "owner" | "member" | "auditor" = "owner") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const api = "/api/v1/orgs/primary";
type Reply = [number, unknown];
const status = (over: object = {}): Reply => [200, { available: true, enabled: true, enabled_at: "2026-12-20T10:00:00Z", provider: "EU Provider", model: "m", used_percent: 12, ...over }];
const draft = (over: object = {}) => ({ enough: true, parts: [{ kind: "text", text: "Copies every night.", sources: ["S1"] }], sources: [{ id: "S1", about: "Backups", text: "Every night." }], to_check: ["30"], ...over });
const refused = (status: number, code: string): Reply => [status, { detail: { code } }];
const posts = (requests: Request[]) => requests.filter((r) => r.method === "POST");

const text = { number: 2, sha256: "a", note: "", written_by: null, written_at: "2026-12-01T00:00:00Z", body: "## Scope\n\nAll.\n", gaps: [], sections: ["", "Scope"] };
const policy = { id: "p1", title: "Backups", location_url: null, template_key: null, review_months: 12, created_at: "2026-01-01T00:00:00Z", text_number: 2, latest: null, next_review_on: null, retired: null, text, texts: [], approvals: [], template_reviewed_by: null, controls: [] };
const policyApi = { [`GET ${api}/policies/p1`]: [200, policy] as Reply };

it("lets the owner turn it on after reading who processes the text, and off", async () => {
  const requests = stubApi({ [`GET ${api}/ai`]: status({ enabled: false, enabled_at: null }), [`PUT ${api}/ai`]: status() });
  renderWithProviders(<SettingsView org={org()} />);
  const panel = within((await screen.findByRole("heading", { name: "Drafts by AI" })).closest("section")!);
  expect(panel.getByText(/EU Provider processes the text in the European Union/)).toBeTruthy();
  expect(panel.getByText(/Never uploaded files/)).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Turn on" }));
  expect(await panel.findByText("Used this month: 12% of the limit.")).toBeTruthy();
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ enabled: true, provider: "EU Provider" });
  expect(panel.getByRole("button", { name: "Turn off" })).toBeTruthy();
});

it("shows nothing where there is no provider", async () => {
  const requests = stubApi({ [`GET ${api}/ai`]: [200, { available: false, enabled: false, enabled_at: null, provider: null, model: null, used_percent: 0 }] });
  renderWithProviders(<SettingsView org={org()} />);
  await waitFor(() => expect(requests.some((r) => r.url.endsWith("/ai"))).toBe(true));
  await new Promise((done) => setTimeout(done, 20));
  expect(screen.queryByText("Drafts by AI")).toBeNull();
});

it("tells a trial that it comes with a plan, with nothing to press", async () => {
  stubApi({ [`GET ${api}/ai`]: status({ needs_plan: true, enabled: false }) });
  renderWithProviders(<SettingsView org={org()} />);
  expect(await screen.findByText(/They come with a plan/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Turn on" })).toBeNull();
});

it("offers nothing when it is off, when its answer is lost, or to an auditor", async () => {
  for (const [role, reply] of [["owner", status({ enabled: false })], ["owner", [500, {}]], ["auditor", status()]] as ["owner" | "auditor", Reply][]) {
    const requests = stubApi({ ...policyApi, [`GET ${api}/ai`]: reply });
    renderWithProviders(<PolicyView org={org(role)} policyId="p1" />);
    await screen.findByRole("heading", { name: "Scope" });
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole("button", { name: /with AI/ })).toBeNull();
    if (role === "auditor") expect(requests.some((r) => r.url.endsWith("/ai"))).toBe(false);
    cleanup();
  }
});

it("drafts a section, says what to check, and opens it in the editor without saving", async () => {
  const requests = stubApi({ ...policyApi, [`GET ${api}/ai`]: status(), [`POST ${api}/policies/p1/ai-draft`]: [200, draft({ body: "## Scope\n\nCopies every night.\n", left_out: ["a@b.es"] })] });
  renderWithProviders(<PolicyView org={org("member")} policyId="p1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Draft a section with AI" }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByRole("option", { name: "Beginning of the text" })).toBeTruthy();
  fireEvent.change(panel.getByLabelText("Section"), { target: { value: "1" } });
  fireEvent.change(panel.getByLabelText("What it must say (optional)"), { target: { value: "Laptops too" } });
  fireEvent.click(panel.getByRole("button", { name: "Write a draft" }));
  const result = await panel.findByRole("region", { name: "Draft by AI" });
  await waitFor(() => expect(document.activeElement).toBe(result));
  expect(within(result).getByText("Check this: no source has it.")).toBeTruthy();
  expect(within(result).getByText("30")).toBeTruthy();
  expect(within(result).getByText("S1 · Backups")).toBeTruthy();
  expect(within(result).getByText("a@b.es")).toBeTruthy();
  expect(await posts(requests)[0]!.json()).toEqual({ text_number: 2, section: 1, wish: "Laptops too" });
  fireEvent.click(within(result).getByRole("button", { name: "Open it in the editor" }));
  expect(screen.getByLabelText<HTMLTextAreaElement>("Policy text").value).toBe("## Scope\n\nCopies every night.\n");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save text" }).disabled).toBe(false);
  expect(posts(requests)).toHaveLength(1);
});

it("says so when the records are not enough or the limit is reached", async () => {
  stubApi({ ...policyApi, [`GET ${api}/ai`]: status(), [`POST ${api}/policies/p1/ai-draft`]: [[200, draft({ enough: false, parts: [], sources: [], to_check: [], body: "", left_out: [] })], refused(409, "ai.limit_reached")] });
  renderWithProviders(<PolicyView org={org()} policyId="p1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Draft a section with AI" }));
  const panel = within(screen.getByRole("dialog"));
  fireEvent.change(panel.getByLabelText("Section"), { target: { value: "1" } });
  fireEvent.click(panel.getByRole("button", { name: "Write a draft" }));
  expect(await panel.findByText(/Your records do not say enough/)).toBeTruthy();
  expect(panel.queryByRole("button", { name: "Open it in the editor" })).toBeNull();
  fireEvent.click(panel.getByRole("button", { name: "Write a draft" }));
  expect((await panel.findByRole("alert")).textContent).toMatch(/reached this month’s limit/);
});

it("puts a client's answer in its box and leaves the value to the person", async () => {
  const question = { id: "q1", section: "", reference: "", text: "¿Hacen copias?", topics: [], topic_chosen: false, answer: null, proposal: null, reasons: ["no_topic"], details: [] };
  const one = { id: "c1", client: "Cliente SA", title: "Alta", due_on: null, lang: "es", status: "open", sent_on: null, created_at: "2026-12-01T09:00:00Z", owner_user_id: null, questions: 1, answered: 0, contradicted: 0, file_name: null, can_fill: false, asked: [question], records: [], topics: [], reusable: { previous: 0, file: 0 } };
  const parts = [{ kind: "text", text: "Cada noche.", sources: ["S1"] }, { kind: "text", text: "Se prueban.", sources: ["S1"] }];
  const requests = stubApi({ [`GET ${api}/client-questionnaires/c1`]: [200, one], [`GET ${api}/members`]: [200, []], [`GET ${api}/ai`]: status(), [`POST ${api}/client-questionnaires/c1/questions/q1/ai-draft`]: [200, draft({ parts, to_check: [] })] });
  renderWithProviders(<ClientQuestionnaireView org={org()} questionnaireId="c1" />);
  if (!screen.queryByLabelText("Text for the client")) fireEvent.click((await screen.findByText("¿Hacen copias?")).closest("summary")!);
  fireEvent.click(await screen.findByRole("button", { name: "Draft the text with AI" }));
  const result = await screen.findByRole("region", { name: "Draft by AI" });
  expect(within(result).getByText("Cada noche.").getAttribute("lang")).toBe("es");
  const box = screen.getByLabelText<HTMLTextAreaElement>("Text for the client");
  expect(box.value).toBe("");
  fireEvent.click(within(result).getByRole("button", { name: "Use this text" }));
  expect(box.value).toBe("Cada noche.\n\nSe prueban.");
  expect(document.activeElement).toBe(box);
  expect(screen.getAllByRole<HTMLInputElement>("radio").some((r) => r.checked)).toBe(false);
  expect(posts(requests)).toHaveLength(1);
});

it("suggests points for one measure, and a finding from one still needs its kind and title", async () => {
  const plan = { title: "Access", scope: "All", criteria: "Policy", frameworks: ["alpha"], auditor: "", planned_on: "2027-01-10", cancelled_reason: "" };
  const audit = { id: "a1", kind: "internal", to_check: 0, version_id: "v1", created_at: "2026-01-01T00:00:00Z", ...plan, report: null, major: 0, minor: 0, observations: 0, without_action: 0, findings: [], versions: [{ ...plan, recorded_at: "2026-02-01T00:00:00Z" }] };
  const requests = stubApi({ [`GET ${api}/internal-audits/a1`]: [200, audit], [`GET ${api}/ai`]: status(),
    [`GET ${api}/frameworks/alpha/register`]: [200, { items: [{ code: "a.1", title_es: "Accesos", title_en: "Access", assessment: null, proposal: { decision: "applies", level: null, rule: null } }, { code: "a.2", title_es: "No", title_en: null, assessment: { applicability: "not_applicable" }, proposal: { decision: "applies", level: null, rule: null } }, { code: "a.3", title_es: "Fuera", title_en: null, assessment: null, proposal: { decision: "not_applicable", level: null, rule: null } }] }],
    [`POST ${api}/internal-audits/a1/ai-points`]: [200, draft({ to_check: [], parts: [{ kind: "check", text: "Ask for the last review.", sources: ["S1"] }, { kind: "weak", text: "No evidence.", sources: ["S1"] }] })] });
  renderWithProviders(<AuditView org={org("member")} auditId="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Points to check with AI" }));
  const panel = within(screen.getByRole("dialog"));
  await panel.findByRole("option", { name: "a.1 · Access" });
  expect(panel.queryByRole("option", { name: /a\.[23]/ })).toBeNull(); // assessed so, or outside the recorded scope
  fireEvent.change(panel.getByLabelText("Measure to audit"), { target: { value: "a.1" } });
  fireEvent.click(panel.getByRole("button", { name: "Suggest points" }));
  expect(await panel.findByText("Looks weak")).toBeTruthy();
  expect(await posts(requests)[0]!.json()).toEqual({ framework_key: "alpha", requirement_code: "a.1" });
  fireEvent.click(panel.getAllByRole("button", { name: "Write a finding from this" })[1]!);
  const form = within(screen.getByRole("dialog"));
  expect(form.getByDisplayValue("No evidence.")).toBeTruthy();
  expect(form.getByRole<HTMLSelectElement>("combobox").value).toBe("");
  expect(posts(requests)).toHaveLength(1);
  fireEvent.click(form.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: "Record a finding" }));
  expect(within(screen.getByRole("dialog")).queryByDisplayValue("No evidence.")).toBeNull();
  // The other points are still there for the next finding.
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: "Points to check with AI" }));
  expect(within(screen.getByRole("dialog")).getByText("Ask for the last review.")).toBeTruthy();
  expect(posts(requests)).toHaveLength(1);
});

it("offers no points for an audit that somebody outside makes", async () => {
  const plan = { title: "Renewal", scope: "All", criteria: "Policy", frameworks: ["alpha"], auditor: "", planned_on: "2027-01-10", cancelled_reason: "" };
  const audit = { id: "a1", kind: "renewal", to_check: 0, version_id: "v1", created_at: "2026-01-01T00:00:00Z", ...plan, report: null, major: 0, minor: 0, observations: 0, without_action: 0, findings: [], versions: [{ ...plan, recorded_at: "2026-02-01T00:00:00Z" }] };
  const requests = stubApi({ [`GET ${api}/internal-audits/a1`]: [200, audit], [`GET ${api}/ai`]: status(), [`GET ${api}/internal-audits/a1/preparation`]: [404, {}] });
  renderWithProviders(<AuditView org={org("member")} auditId="a1" />);
  expect(await screen.findByRole("button", { name: "Record a finding" })).toBeTruthy();
  await vi.waitFor(() => { if (!requests.some((r) => r.url.endsWith("/ai"))) throw new Error("not asked yet"); });
  expect(screen.queryByRole("button", { name: "Points to check with AI" })).toBeNull();
});
