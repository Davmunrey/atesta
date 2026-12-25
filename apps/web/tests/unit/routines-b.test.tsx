// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { IncidentView } from "@/components/incident-view";
import { IncidentsView } from "@/components/incidents-view";
import { localInput } from "@/lib/today";
import { useAttention } from "@/components/readiness";
import { captureTrainingToken, TrainingConfirm } from "@/components/training-confirm";
import { TrainingView } from "@/components/training-view";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); window.sessionStorage.clear(); });
const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const auditor = { ...owner, role: "auditor" as const, access_expires_on: "2027-01-01" };
const base = "/api/v1/orgs/primary";
const TOKEN = "t".repeat(43);

async function posted(requests: Request[], path: string) {
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST" && r.url.endsWith(path))) throw new Error(`no POST ${path}`); });
  return requests.find((r) => r.method === "POST" && r.url.endsWith(path))!.clone().json();
}

it("takes the token from the fragment, clears it, and confirms with name and email", async () => {
  window.history.replaceState(null, "", `/training#token=${TOKEN}`);
  const requests = stubApi({
    "POST /api/v1/training/link": [200, { lang: "en", title: "Phishing 2026", material_url: "https://example.com/m.pdf", closes_on: "2026-12-31", guides: [], policies: [], person: null, completed: false, report_token: null, minutes: 0, organization: "Synthetic Team" }],
    "POST /api/v1/training/acknowledge": [200, { recorded: true, passed: true, correct: 0, total: 0, review: [] }],
  });
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByRole("heading", { name: "Phishing 2026" })).toBeTruthy();
  expect(window.location.hash).toBe("");
  expect(captureTrainingToken()).toBe(TOKEN); // a second effect run, or a reload, still finds it
  expect(await posted(requests, "/training/link")).toEqual({ token: TOKEN });
  expect(requests.every((r) => !new URL(r.url).search)).toBe(true);
  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Ana Pérez" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ana@example.com" } });
  fireEvent.click(screen.getByLabelText("I have read the material"));
  fireEvent.submit(screen.getByRole("form", { name: "Confirm you read it" }));
  expect(await posted(requests, "/training/acknowledge")).toEqual({ token: TOKEN, full_name: "Ana Pérez", email: "ana@example.com", answers: {} });
  expect(await screen.findByText("Thank you. Your confirmation is recorded.")).toBeTruthy();
});

it("explains a missing or closed training link", async () => {
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "The training link is missing. Open it exactly as you received it.");
  cleanup();
  window.history.replaceState(null, "", `/training#token=${TOKEN}`);
  stubApi({ "POST /api/v1/training/link": [410, { detail: { code: "compliance.training_closed" } }] });
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByText("This training course is closed and takes no more confirmations.")).toBeTruthy();
});

it("shows a new training link once, for copying", async () => {
  const link = `https://app.example.com/training#token=${TOKEN}`;
  const requests = stubApi({
    [`GET ${base}/training-campaigns`]: [200, []],
    [`GET ${base}/training-guides`]: [200, []], [`GET ${base}/policies`]: [200, []],
    [`GET ${base}/training-people`]: [200, { people: [], limit: 25, by_email: false }],
    [`POST ${base}/training-campaigns`]: [201, { id: "c1", title: "Phishing", material_url: "https://example.com/m", closes_on: "2026-12-31", created_at: "2026-11-23T10:00:00Z", closed_at: null, acknowledged: 0, guides: [], policies: [], addressed: false, teams: [], remind: "never", link }],
  });
  renderWithProviders(<TrainingView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "New training course" }));
  fireEvent.change(await screen.findByLabelText("Training name"), { target: { value: "Phishing" } });
  fireEvent.change(screen.getByLabelText("Link to your own material (https, optional)"), { target: { value: "https://example.com/m" } });
  fireEvent.change(screen.getByLabelText("Closing date"), { target: { value: "2026-12-31" } });
  fireEvent.click(screen.getByRole("button", { name: "Create the course" }));
  expect(await posted(requests, "/training-campaigns")).toEqual({ title: "Phishing", material_url: "https://example.com/m", closes_on: "2026-12-31", guides: [], policy_ids: [], audience: "link", teams: [], remind: "never" });
  expect(await screen.findByDisplayValue(link)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Copy the link" })).toBeTruthy();
});

const clock = (over: object) => ({
  ref: "nis2:early_warning", framework_key: "nis2", framework_name: "NIS2", requirement: "art23.4a",
  title_es: "Alerta temprana", title_en: "Early warning", state: "overdue", due_at: "2026-11-21T09:30:00Z", met_at: null, late: false, ...over,
});
const incident = {
  id: "i1", title: "Ransomware", aware_at: "2026-11-20T09:30:00Z", classified_at: null, significant: true, personal_data: false,
  created_at: "2026-11-20T10:00:00Z", closed_at: null, next_due_at: "2026-11-21T09:30:00Z", overdue: 1,
  clocks: [
    clock({}),
    clock({ ref: "nis2:notification", requirement: "art23.4b", title_es: "Incident notification", title_en: "Incident notification", state: "met", met_at: "2026-11-22T08:00:00Z", due_at: "2026-11-23T09:30:00Z" }),
    clock({ ref: "nis2:final_report", requirement: "art23.4d", title_es: "Informe final", title_en: "Final report", state: "waiting", due_at: null }),
  ],
  unfollowed: [] as { key: string; name: string }[],
  updates: [{ kind: "clock", clock: "nis2:notification", note: "", recorded_at: "2026-11-22T08:00:00Z" }],
};

const alphaBeta = [{ key: "alpha", name: "Alpha" }, { key: "beta", name: "Beta" }];

it("names the frameworks that also set deadlines and are not followed", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, { ...incident, unfollowed: alphaBeta }] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  const link = await screen.findByRole("link", { name: "choose what to follow in Frameworks" });
  expect(link.closest("p")!.textContent).toBe("Alpha and Beta also set deadlines for this incident, but the organization does not follow them. If they apply to you, choose what to follow in Frameworks.");
  expect(link.getAttribute("href")).toBe("/app/frameworks?org=" + owner.organization_id);
});

it("sends who cannot choose the frameworks to an administrator", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, { ...incident, unfollowed: alphaBeta }] });
  renderWithProviders(<IncidentView org={{ ...owner, role: "member" }} incidentId="i1" />);
  expect(await screen.findByText(/ask an administrator to follow them\.$/)).toBeTruthy();
  expect(screen.queryByRole("link", { name: /choose what to follow/ })).toBeNull();
});

it("asks before closing when only frameworks not followed set deadlines", async () => {
  const requests = stubApi({ [`GET ${base}/incidents/i1`]: [200, { ...incident, clocks: [], unfollowed: alphaBeta }] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Close the incident" }));
  expect(screen.getByText("Alpha and Beta also set deadlines, and the organization does not follow them. Close anyway?")).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(0);
});

it("puts the deadlines before what is missing about the classification (#748)", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, incident] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  const table = await screen.findByRole("table");
  const after = [screen.getByRole("note"), screen.getByRole("heading", { name: "Classification as significant" })];
  for (const later of after) expect(table.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it("shows each reporting deadline from pack content and marks one as sent", async () => {
  const requests = stubApi({ [`GET ${base}/incidents/i1`]: [200, incident], [`POST ${base}/incidents/i1/updates`]: [201, incident] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  // An overdue clock says by how much (console-unification spec).
  expect(await screen.findByText(/^Overdue by \d+ (h|days?)$/)).toBeTruthy();
  expect(screen.getByText("Sent on 22 Nov 2026, 08:00")).toBeTruthy();
  expect(screen.getByText("Starts once the previous report is sent")).toBeTruthy();
  expect(screen.getByText("Report sent: Incident notification")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Mark as sent/ })).toHaveLength(1);
  // WCAG 2.5.3 (ui-polish spec): the accessible name starts with the visible text.
  const send = screen.getByRole("button", { name: "Mark as sent: “Early warning”" });
  expect(send.textContent!.startsWith("Mark as sent")).toBe(true);
  fireEvent.click(send);
  expect(await posted(requests, "/updates")).toEqual({ kind: "clock", clock: "nis2:early_warning", note: "" });
});

it("reads an incident in English and offers no actions to an auditor", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, incident] });
  renderWithProviders(<IncidentView org={auditor} incidentId="i1" />);
  expect(await screen.findByText("Early warning")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^(?!Help)/ })).toBeNull();
});

it("says inside the panel that a classification was refused", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, { ...incident, significant: false }], [`POST ${base}/incidents/i1/updates`]: [500, {}] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Classify as significant" }));
  const panel = within(screen.getByRole("dialog", { name: "Classification as significant" }));
  fireEvent.change(panel.getByLabelText("Classified as significant"), { target: { value: "2026-11-20T12:00" } });
  fireEvent.click(panel.getByRole("button", { name: "Record the classification" }));
  expect(await panel.findByRole("alert")).toBeTruthy();
});

it("records when a significant incident was classified, and shows it once recorded (#224)", async () => {
  const classified = { ...incident, classified_at: "2026-11-20T11:00:00Z",
    updates: [...incident.updates, { kind: "classified", clock: null, note: "", recorded_at: "2026-11-20T12:00:00Z", classified_at: "2026-11-20T11:00:00Z" }] };
  const requests = stubApi({ [`GET ${base}/incidents/i1`]: [[200, incident], [200, classified]], [`POST ${base}/incidents/i1/updates`]: [201, classified] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  expect(await screen.findByText(/the time it was classified as significant is missing/)).toBeTruthy();
  expect(screen.getByRole("note").textContent).toContain("This incident is significant, but the time it was classified is missing.");
  expect(screen.getByRole("heading", { level: 3, name: "Classification as significant" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Classified as significant"), { target: { value: "2026-11-20T12:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Record the classification" }));
  expect(await posted(requests, "/updates")).toEqual({ kind: "classified", classified_at: new Date("2026-11-20T12:00").toISOString(), note: "" });
  expect(await screen.findByText(/Classified as significant on 20 Nov 2026/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Record the classification" })).toBeNull();
});

it("sends the classification time with a new significant incident, and none otherwise", async () => {
  const requests = stubApi({ [`GET ${base}/incidents`]: [200, []], [`GET ${base}/incidents/criteria`]: [200, []], [`POST ${base}/incidents`]: [201, incident] });
  renderWithProviders(<IncidentsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Record an incident" }));
  fireEvent.change(await screen.findByLabelText("Short description"), { target: { value: "Caída" } });
  fireEvent.change(screen.getByLabelText("Became aware of the incident"), { target: { value: "2026-11-20T09:30" } });
  expect(screen.queryByLabelText("Classified as significant")).toBeNull();  // only for a significant incident
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  expect((await posted(requests, "/incidents")).classified_at).toBeNull();
  fireEvent.click(screen.getByLabelText("Significant incident"));
  fireEvent.change(screen.getByLabelText("Classified as significant"), { target: { value: "2026-11-20T11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(2));
  const second = await requests.filter((r) => r.method === "POST")[1]!.clone().json();
  expect(second).toMatchObject({ significant: true, classified_at: new Date("2026-11-20T11:00").toISOString() });
});

const situation = (over: object) => ({
  ref: "a:exploited", framework_key: "a", framework_name: "Alpha", title_es: "Vulnerabilidad", title_en: "Exploited vulnerability", after: null,
  section: "Article 3(42)", text_es: "Texto oficial.", text_en: "Official text.", source: "https://example.test/act", followed: true, ...over,
});
const situations = [situation({}), situation({ ref: "a:fix", title_en: "Fix available", after: "a:exploited" }), situation({ ref: "b:other", title_en: "Not followed", followed: false })];

it("offers the cases of followed frameworks and sends the ones chosen", async () => {
  const requests = stubApi({ [`GET ${base}/incidents`]: [200, []], [`GET ${base}/incidents/criteria`]: [200, []], [`GET ${base}/incidents/situations`]: [200, situations], [`POST ${base}/incidents`]: [201, incident] });
  renderWithProviders(<IncidentsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Record an incident" }));
  const first = await screen.findByLabelText("Exploited vulnerability");
  expect(screen.queryByLabelText("Fix available")).toBeNull();  // offered with the case it completes
  expect(screen.queryByLabelText("Not followed")).toBeNull();
  expect(screen.getByText("Official text.")).toBeTruthy();
  fireEvent.click(first);
  fireEvent.click(screen.getByLabelText("Fix available"));
  fireEvent.change(screen.getByLabelText("Short description"), { target: { value: "Fault" } });
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  expect((await posted(requests, "/incidents")).situations).toEqual(["a:exploited", "a:fix"]);
  // Without the first, the one that completes it goes too.
  fireEvent.click(first);
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(2));
  expect((await requests.filter((r) => r.method === "POST")[1]!.clone().json()).situations).toEqual([]);
});

it("adds a case to an incident and says what a deadline waits for", async () => {
  const withCase = { ...incident, clocks: [clock({ ref: "a:closing", title_en: "Closing report", state: "waiting", due_at: null, waits_for: "a:fix" })],
    updates: [{ kind: "situation", clock: null, note: "", recorded_at: "2026-11-20T12:00:00Z", situation: "a:exploited", known_at: "2026-11-20T11:00:00Z" }] };
  const requests = stubApi({ [`GET ${base}/incidents/i1`]: [200, withCase], [`GET ${base}/incidents/situations`]: [200, situations], [`POST ${base}/incidents/i1/updates`]: [201, withCase] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  expect(await screen.findByText("Starts once you record: Fix available")).toBeTruthy();
  expect(screen.getByText(/^Case recorded: Exploited vulnerability, since 20 Nov 2026/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Add a case with its own deadlines" }));
  const panel = within(screen.getByRole("dialog", { name: "Add a case with its own deadlines" }));
  expect(panel.queryByLabelText("Exploited vulnerability")).toBeNull();  // already recorded
  fireEvent.click(panel.getByLabelText("Fix available"));
  fireEvent.change(panel.getByLabelText("Since when"), { target: { value: "2026-11-21T10:00" } });
  fireEvent.click(panel.getByRole("button", { name: "Record the case" }));
  expect(await posted(requests, "/updates")).toEqual({ kind: "situation", situation: "a:fix", known_at: new Date("2026-11-21T10:00").toISOString(), note: "" });
});

function Attention() {
  const items = useAttention(owner, []);
  return <ul>{items.map((i) => <li key={i.key}><a href={i.href}>{i.text}</a></li>)}</ul>;
}

it("lists running incident deadlines and unclosed trainings in Ahora, with links", async () => {
  stubApi({ [`GET ${base}/routines/due`]: [200, [
    { kind: "incident_clock", id: "i1", title: "Ransomware", due_on: "2026-11-21", due_at: "2026-11-21T09:30:00Z", overdue: true,
      clock: { es: "Alerta temprana", en: "Early warning", framework: "NIS2" } },
    { kind: "training_unclosed", id: "c1", title: "Phishing", due_on: "2026-11-20", overdue: true, due_at: null, clock: null },
  ]] });
  renderWithProviders(<Attention />);
  const clockItem = await screen.findByRole("link", { name: "Early warning (NIS2): Ransomware" });
  expect(clockItem.getAttribute("href")).toBe("/app/incident?org=primary&id=i1");
  const training = screen.getByRole("link", { name: "Close the training “Phishing” and record the evidence (it ended on 20 November 2026)" });
  expect(training.getAttribute("href")).toBe("/app/training-campaign?org=primary&id=c1");
});

it("shows the official criteria behind each incident flag, in the reader's language when official", async () => {
  stubApi({
    [`GET ${base}/incidents`]: [200, []],
    [`GET ${base}/incidents/criteria`]: [200, [
      { needs: "significant", framework_key: "nis2", framework_name: "NIS2", requirement: "art23.3", title_es: "Obligaciones de notificación · apartado 3",
        title_en: "Reporting obligations · paragraph 3", text_es: "3. Un incidente se considerará significativo:\n\na) si ha causado…", text_en: "3. An incident shall be considered significant if:\n\n(a) it has caused…", source: "https://example.test/nis2" },
      { needs: "personal_data", framework_key: "lopd", framework_name: "LOPD", requirement: "art1", title_es: "Artículo 1", title_en: null,
        text_es: "Text solo en español.", text_en: null, source: "https://example.test/lopd" },
    ]],
  });
  renderWithProviders(<IncidentsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Record an incident" }));
  const significant = await screen.findByText("What NIS2 says: Reporting obligations · paragraph 3");
  expect(significant.closest("details")!.textContent).toContain("(a) it has caused…");
  const spanishOnly = screen.getByText("What LOPD says: Artículo 1").closest("details")!;
  expect(spanishOnly.querySelector("[lang='es']")!.textContent).toBe("Text solo en español.");
});

it("groups a framework's incident criteria under one disclosure, in the API's order", async () => {
  const item = (framework_key: string, framework_name: string, requirement: string) => ({
    needs: "significant", framework_key, framework_name, requirement, title_es: `Artículo ${requirement}`, title_en: null,
    text_es: `Text ${requirement}.`, text_en: null, source: `https://example.test/${requirement}`,
  });
  stubApi({
    [`GET ${base}/incidents`]: [200, []],
    [`GET ${base}/incidents/criteria`]: [200, [
      item("dora", "DORA", "1"), item("dora", "DORA", "2"), item("nis2", "NIS2", "23"), item("dora", "DORA", "3"),
    ]],
  });
  renderWithProviders(<IncidentsView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Record an incident" }));
  const dora = (await screen.findByText("What DORA says (3 criteria)")).closest("details")!;
  const inner = [...dora.querySelectorAll(".criteria-group > details > summary")].map((s) => s.textContent);
  expect(inner).toEqual(["Artículo 1", "Artículo 2", "Artículo 3"]);
  expect(dora.querySelectorAll("a[href^='https://example.test/']")).toHaveLength(3);
  expect(screen.getByText("What NIS2 says: Artículo 23")).toBeTruthy();
  const order = [...document.querySelectorAll(".criteria > details > summary")].map((s) => s.textContent);
  expect(order).toEqual(["What DORA says (3 criteria)", "What NIS2 says: Artículo 23"]);
});

it("bounds the classification time by the awareness time and names its help (#345)", async () => {
  stubApi({ [`GET ${base}/incidents/i1`]: [200, incident] });
  renderWithProviders(<IncidentView org={owner} incidentId="i1" />);
  const input = await screen.findByLabelText("Classified as significant");
  expect(input.getAttribute("min")).toBe(localInput(new Date(incident.aware_at)));
  const help = document.getElementById(input.getAttribute("aria-describedby")!);
  expect(help?.textContent).toContain("Some deadlines run from then");
});
