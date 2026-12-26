// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AiSystemView } from "@/components/ai-system-view";
import { AiSystemsView } from "@/components/ai-systems-view";
import type { AiRules, AiSystem, AiSystemDetail } from "@/lib/api/ai-systems";
import { goTo } from "@/lib/navigation";
import type { Role } from "@/lib/permissions";
import { addDays, isoToday } from "@/lib/today";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const api = "/api/v1/orgs/primary";
const base = `${api}/ai-systems`;
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const rule = (key: string, title: string, cite: string) => ({ key, title_es: title, title_en: title, cite_es: cite, cite_en: cite, text_es: `Texto ${key}`, text_en: `Official ${key}`, group: null });
const rules: AiRules = {
  reviewed_by: null, verified_on: "2026-12-26", sources: [{ name_es: "Reglamento", name_en: "The regulation", url: "https://eur-lex.europa.eu/x", sha256: [] }],
  definition: rule("definition", "What an AI system is", "Art. 3(1)"), application: rule("art113", "When it applies", "Art. 113"), impact: rule("art27", "Impact", "Art. 27"), high_risk_exception: rule("art6_3", "Exception", "Art. 6(3)"),
  roles: [rule("provider", "Provider", "Art. 3(3)"), rule("deployer", "Deployer", "Art. 3(4)")],
  prohibited: [rule("art5_c", "Social scoring", "Art. 5(1)(c)")], high_risk: [rule("annex3_4", "Employment", "Annex III, point 4")], transparency: [rule("art50_1", "Talks to people", "Art. 50(1)")],
};
const screening: AiSystem = { id: "cv", version_id: "v2", name: "CV screening", purpose: "Ranks applications", roles: ["deployer"], supplier_id: "s1", supplier_name: "Talent SA", model: "", data: "", personal_data: true, people: "Candidates",
  owner: "", oversight: "", started_on: "2026-11-01", ended_on: null, use: "in_use", state: "unassessed", categories: [], next_review_on: null };
const old: AiSystem = { ...screening, id: "old", name: "Chatbot", ended_on: "2026-11-30", use: "ended" };
const version = (over: Partial<AiSystemDetail["versions"][number]>): AiSystemDetail["versions"][number] => ({ ...screening, id: "v2", recorded_at: "2026-12-02T10:00:00Z", ...over });
const assessment: AiSystemDetail["assessments"][number] = { id: "a1", version_id: "v2", categories: ["annex3_4", "gone"], effects: "It may reject someone by mistake", measures: "", outcome: "proceed", reasoning: "A person always decides", decided_on: "2026-12-03", next_review_on: "2027-06-03", recorded_at: "2026-12-03T10:00:00Z" };
const detail: AiSystemDetail = { ...screening, versions: [version({}), version({ id: "v1", purpose: "Sorts applications", supplier_id: null, recorded_at: "2026-12-01T10:00:00Z" })], assessments: [] };
const suppliers = [{ id: "s1", name: "Talent SA", ended_on: null }, { id: "s2", name: "Gone SL", ended_on: "2026-01-01" }];

function list(systems: AiSystem[], role: Role = "member") {
  const requests = stubApi({ [`GET ${base}`]: [200, systems], [`GET ${api}/ai-rules`]: [200, rules], [`GET ${api}/suppliers`]: [200, suppliers], [`POST ${base}`]: [201, { ...detail, id: "new" }] });
  renderWithProviders(<AiSystemsView org={org(role)} />);
  return requests;
}
function one(over: Partial<AiSystemDetail> = {}, role: Role = "admin", answer: [number, unknown] = [201, detail]) {
  const requests = stubApi({ [`GET ${base}/cv`]: [200, { ...detail, ...over }], [`GET ${api}/ai-rules`]: [200, rules], [`GET ${api}/suppliers`]: [200, suppliers], [`PUT ${base}/cv`]: answer, [`POST ${base}/cv/assessments`]: answer });
  renderWithProviders(<AiSystemView org={org(role)} systemId="cv" />);
  return requests;
}
const sent = async (requests: Request[], verb: string) => { await waitFor(() => expect(requests.some((r) => r.method === verb)).toBe(true)); return requests.find((r) => r.method === verb)!.json(); };
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("lists the systems in use first and says what each one needs", async () => {
  list([old, screening]);
  const table = within(await screen.findByRole("region", { name: "List of AI systems" }));
  expect(table.getAllByRole("link").map((l) => l.textContent)).toEqual(["CV screening", "Chatbot"]);
  expect(table.getByText("Not assessed")).toBeTruthy();
  expect(table.getAllByText("Nobody")).toHaveLength(1); // nobody has to answer for one that is no longer used
  expect(table.getByText("Not used since 30 Nov 2026")).toBeTruthy();
  expect(screen.getByText(/1 AI system in use without an assessment and 1 AI system with nobody in charge/i)).toBeTruthy();
});

it("quotes the official texts and says that nobody qualified has reviewed the labels", async () => {
  list([screening], "auditor");
  expect(await screen.findByText("Official definition")).toBeTruthy();
  expect(screen.getByText("Official art113")).toBeTruthy();
  expect(screen.getByText(/pending legal review/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "New AI system" })).toBeNull();
});

it("records a system and opens it", async () => {
  const requests = list([]);
  expect(await screen.findByText("There are no AI systems yet.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "New AI system" }));
  await screen.findByRole("option", { name: "Talent SA" });
  expect(screen.queryByRole("option", { name: "Gone SL" })).toBeNull();
  expect(screen.queryByLabelText("Not used since (optional)")).toBeNull();
  type("Name", "Translator"); type("What it is for", "Translates emails"); type("Supplier (optional)", "s1"); type("Personal data", "no");
  fireEvent.click(screen.getByLabelText("Deployer"));
  fireEvent.click(screen.getByRole("button", { name: "Add AI system" }));
  expect(await sent(requests, "POST")).toEqual({ name: "Translator", purpose: "Translates emails", roles: ["deployer"], supplier_id: "s1", model: "", data: "", personal_data: false, people: "", owner: "", oversight: "", started_on: null, ended_on: null });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/ai-system?org=primary&id=new"));
});

it("shows what the system does and what changed", async () => {
  one({}, "auditor");
  expect(await screen.findByText("Ranks applications")).toBeTruthy();
  expect(screen.getByText("In use since 1 Nov 2026")).toBeTruthy();
  expect(screen.getByText("Changed: What it is for and Supplier")).toBeTruthy();
  expect(screen.getByText("Nobody has assessed it yet. An administrator does it.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Assess" })).toBeNull();
});

it("changes the version the person read, and says when somebody else changed it", async () => {
  const requests = one({}, "member", [409, { detail: { code: "compliance.ai_system_changed" } }]);
  fireEvent.click(await screen.findByRole("button", { name: "Change" }));
  type("Personal data", ""); type("Not used since (optional)", "2026-12-20");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await sent(requests, "PUT")).toMatchObject({ version_id: "v2", personal_data: null, ended_on: "2026-12-20", supplier_id: "s1" });
  expect(await screen.findByText(/Someone changed this system/)).toBeTruthy();
});

it("records an assessment only when the person marked a category or said that none applies", async () => {
  const requests = one();
  fireEvent.click(await screen.findByRole("button", { name: "Assess" }));
  const none = screen.getByLabelText<HTMLInputElement>("I have read them and none applies");
  expect(none.required).toBe(true);
  fireEvent.click(screen.getByLabelText("Employment"));
  expect([none.required, none.disabled]).toEqual([false, true]);
  fireEvent.click(screen.getByLabelText("Social scoring")); fireEvent.click(screen.getByLabelText("Social scoring"));
  expect(screen.getByText("Official annex3_4")).toBeTruthy();
  expect(screen.getByLabelText<HTMLInputElement>("Review again on (optional)").min).toBe(addDays(isoToday(), 1)); // the API refuses the same day
  type("What it can cause to people", "It may reject someone"); type("Decision", "proceed"); type("Reasons", "A person decides"); type("Review again on (optional)", "2099-01-01");
  fireEvent.click(screen.getByRole("button", { name: "Record the assessment" }));
  expect(await sent(requests, "POST")).toEqual({ version_id: "v2", categories: ["annex3_4"], effects: "It may reject someone", measures: "", outcome: "proceed", reasoning: "A person decides", decided_on: isoToday(), next_review_on: "2099-01-01" });
  await waitFor(() => expect(screen.queryByRole("button", { name: "Record the assessment" })).toBeNull());
});

it("reads the decision, the earlier ones and what no longer holds", async () => {
  one({ state: "changed", assessments: [assessment, { ...assessment, id: "a0", outcome: "stop", categories: [], next_review_on: null }] });
  expect(await screen.findByText("Employment (Annex III, point 4)")).toBeTruthy();
  expect(screen.getByText("gone")).toBeTruthy(); // a category that left the file still reads as its key
  expect(screen.getByText("The system has changed since this assessment. Assess it again.")).toBeTruthy();
  expect(screen.getByText("1 earlier assessment")).toBeTruthy();
  expect(screen.getByText("None applies")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Assess again" })).toBeTruthy();
});

it("says that a system is still in use after the decision not to use it", async () => {
  one({ state: "stop", assessments: [{ ...assessment, outcome: "stop" }] });
  expect(await screen.findByText(/It is recorded as still in use/)).toBeTruthy();
});

it("says that a system could not be read", async () => {
  stubApi({ [`GET ${base}/cv`]: [404, { detail: { code: "compliance.ai_system_not_found" } }], [`GET ${api}/ai-rules`]: [200, rules] });
  renderWithProviders(<AiSystemView org={org("admin")} systemId="cv" />);
  expect(await screen.findByText("We could not find that AI system.")).toBeTruthy();
});
