// @vitest-environment jsdom
import { addDays, isoToday } from "@/lib/today";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EmployeeReportsPanel } from "@/components/employee-reports-panel";
import { ReportForm } from "@/components/report-form";
import { TrainingCampaignView } from "@/components/training-campaign-view";
import { TrainingConfirm } from "@/components/training-confirm";
import { TrainingPeopleView } from "@/components/training-people-view";
import { TrainingView } from "@/components/training-view";
import { decodeText, parsePeople } from "@/lib/api/employees";
import { renderWithProviders, stubApi } from "./render";

// People without an account: trainings in their name and what they report (employee-training spec).
const goTo = vi.hoisted(() => vi.fn());
vi.mock("@/lib/navigation", () => ({ goTo }));
beforeEach(() => { sessionStorage.clear(); Element.prototype.scrollIntoView = vi.fn(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); goTo.mockReset(); window.history.replaceState(null, "", "/"); });

const owner = { organization_id: "primary", organization_name: "Synthetic Team", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const member = { ...owner, role: "member" as const };
const base = "/api/v1/orgs/primary";
const TOKEN = "t".repeat(80);
const sent = async (requests: Request[], path: string) => {
  await waitFor(() => expect(requests.some((r) => r.method === "POST" && r.url.endsWith(path))).toBe(true));
  return requests.filter((r) => r.method === "POST" && r.url.endsWith(path)).at(-1)!.clone().json();
};
const guide = { key: "phishing", title: "Scam messages", summary: "How to spot them.", minutes: 4, reviewed_by: null, points: ["Be wary."], example: { title: "The parcel", story: "A text arrives.", lesson: "Check first." }, questions: ["What do you do?", "Whom do you tell?"] };
const ana = { id: "p1", full_name: "Ana Pérez", email: "ana@example.com", team: "Sales", added_at: "2026-12-01T10:00:00Z", pending: 1 };
const luis = { ...ana, id: "p2", full_name: "Luis Gil", email: "luis@example.com", team: "Workshop" };
const CLOSES = addDays(isoToday(), 30);
const campaign = { id: "c1", title: "Security basics", material_url: null, closes_on: CLOSES, created_at: "2026-12-01T10:00:00Z", closed_at: null, acknowledged: 1, guides: ["phishing"], policies: [], addressed: true, teams: [], remind: "monthly", expected: 2, completed: 1, typed: 0, missing: 1 };

describe("pasted people", () => {
  it.each([
    ["Ana Pérez, ana@example.com, Sales", { full_name: "Ana Pérez", email: "ana@example.com", team: "Sales" }],
    ["ANA@example.com;Ana Pérez", { full_name: "Ana Pérez", email: "ana@example.com", team: "" }],
    ["Ana Pérez <ana@example.com>", { full_name: "Ana Pérez", email: "ana@example.com", team: "" }],
    ['"Ana Pérez"\t"Sales"\tana@example.com', { full_name: "Ana Pérez", email: "ana@example.com", team: "Sales" }],
    ['"Pérez, Ana",ana@example.com,Sales', { full_name: "Pérez, Ana", email: "ana@example.com", team: "Sales" }],
    ["Pérez, Ana;ana@example.com;Sales", { full_name: "Pérez, Ana", email: "ana@example.com", team: "Sales" }],
    ['"Ana ""Anita"" Pérez" <ana@example.com>', { full_name: 'Ana "Anita" Pérez', email: "ana@example.com", team: "" }],
  ])("reads %s", (line, person) => expect(parsePeople(line)).toEqual({ people: [person], bad: [] }));

  it("names the line of an address the API would refuse, so one does not stop the rest", () => {
    expect(parsePeople("Ana,ana@example.com\nJosé,josé@example.com")).toMatchObject({ people: [{ full_name: "Ana" }], bad: [2] });
  });

  it("reads a file from Excel in Spain, which is not UTF-8", () => {
    const excel = Uint8Array.from("José;jose@example.com", (c) => c.charCodeAt(0));
    expect(decodeText(excel.buffer)).toBe("José;jose@example.com");
    expect(decodeText(new TextEncoder().encode("José").buffer as ArrayBuffer)).toBe("José");
  });

  it("skips the header, keeps the last of a repeated email and names the lines it cannot read", () => {
    const { people, bad } = parsePeople("Name,Email,Team\nAna,ana@example.com,A\n\nLuis,no address\nana@example.com\nAna P,ana@example.com,B\n");
    expect(people).toEqual([{ full_name: "Ana P", email: "ana@example.com", team: "B" }]);
    expect(bad).toEqual([4, 5]);
  });
});

it("adds people from pasted lines and says what changed", async () => {
  const requests = stubApi({ [`GET ${base}/training-people`]: [200, { people: [], limit: 25, by_email: true }], [`POST ${base}/training-people`]: [201, { added: 2, updated: 0 }] });
  renderWithProviders(<TrainingPeopleView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add people" }));
  const panel = await screen.findByRole("dialog");
  fireEvent.change(within(panel).getByLabelText("People"), { target: { value: "Ana Pérez, ana@example.com, Sales\nLuis Gil, luis@example.com\nnobody" } });
  expect(within(panel).getByText("2 people ready")).toBeTruthy();
  expect(within(panel).getByText("1 line has no valid email and is left out: 3")).toBeTruthy();
  fireEvent.click(within(panel).getByRole("button", { name: "Add to the list" }));
  expect(await sent(requests, "/training-people")).toEqual({ people: [{ full_name: "Ana Pérez", email: "ana@example.com", team: "Sales" }, { full_name: "Luis Gil", email: "luis@example.com", team: "" }] });
  expect(await screen.findByText("2 people added; nobody updated.")).toBeTruthy();
});

it("asks before removing someone, and a member cannot", async () => {
  const requests = stubApi({ [`GET ${base}/training-people`]: [200, { people: [ana], limit: 25, by_email: true }], [`DELETE ${base}/training-people/p1`]: [204, null] });
  renderWithProviders(<TrainingPeopleView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Remove Ana Pérez" }));
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Remove from the list" }));
  await waitFor(() => expect(requests.some((r) => r.method === "DELETE")).toBe(true));
  cleanup();
  renderWithProviders(<TrainingPeopleView org={member} />);
  expect(await screen.findByText("Ana Pérez")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Remove|Add people/ })).toBeNull();
});

it("creates a training for a team with a guide and weekly reminders, and says who gets it", async () => {
  const requests = stubApi({
    [`GET ${base}/training-campaigns`]: [200, []], [`GET ${base}/training-guides`]: [200, [guide]], [`GET ${base}/policies`]: [200, []],
    [`GET ${base}/training-people`]: [200, { people: [ana, luis], limit: 25, by_email: true }],
    [`POST ${base}/training-campaigns`]: [201, { ...campaign, expected: 1, completed: 0, link: `https://app.example.com/training#token=${TOKEN}` }],
  });
  renderWithProviders(<TrainingView org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "New training course" }));
  fireEvent.change(await screen.findByLabelText("Training name"), { target: { value: "Security basics" } });
  fireEvent.change(screen.getByLabelText("Closing date"), { target: { value: CLOSES } });
  const create = screen.getByRole<HTMLButtonElement>("button", { name: "Create the course" });
  expect(create.disabled).toBe(true); // nothing to read yet
  fireEvent.click(screen.getByRole("checkbox", { name: /^Scam messages/ }));
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "The 2 people on the list" }).checked).toBe(true);
  fireEvent.click(screen.getByRole("radio", { name: "Some teams" }));
  expect(create.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox", { name: "Workshop" }));
  fireEvent.click(create);
  expect(await sent(requests, "/training-campaigns")).toEqual({ title: "Security basics", closes_on: CLOSES, guides: ["phishing"], policy_ids: [], material_url: null, audience: "teams", teams: ["Workshop"], remind: "weekly" });
  expect(await screen.findByText("Grulla is writing to 1 person, each with their own link. Emails over the daily limit go out the next day, while the course is open.")).toBeTruthy();
});

it("shows who is missing first, with results", async () => {
  const state = { full_name: "Ana Pérez", email: "ana@example.com", team: "Sales", completed_at: "2026-12-02T10:00:00Z", typed_at: null, missing: false, left: false, mails: 1, mailed_at: "2026-12-01T10:00:00Z", attempts: 2, correct: 4, total: 4 };
  stubApi({
    [`GET ${base}/training-guides`]: [200, [guide]],
    [`GET ${base}/training-campaigns/c1`]: [200, { ...campaign, acknowledgements: [{ full_name: "Ana Pérez", email: "ana@example.com", acknowledged_at: "2026-12-02T10:00:00Z" }],
      people: [state, { ...state, full_name: "Luis Gil", email: "luis@example.com", completed_at: null, missing: true, attempts: 0, correct: null, total: null }] }],
  });
  renderWithProviders(<TrainingCampaignView org={owner} campaignId="c1" />);
  expect(await screen.findByText("1 person missing.")).toBeTruthy();
  const rows = within(screen.getByRole("region", { name: "Who it is for" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => r.querySelector("td")!.firstChild!.textContent)).toEqual(["Luis Gil", "Ana Pérez"]);
  expect(rows[1]!.textContent).toContain("4 of 4 2 attempts");
  expect(screen.queryByText("Others who completed it")).toBeNull();
});

const page = { lang: "es", organization: "Pruebas S.L.", title: "Seguridad", material_url: null, closes_on: "2999-01-31", minutes: 4,
  guides: [{ key: "phishing", title: "Mensajes falsos", summary: "Cómo verlos.", points: ["Desconfía."], example: { title: "El paquete", story: "Llega un SMS.", lesson: "Compruébalo." }, questions: [{ text: "¿Qué haces?", options: ["Pagar", "Avisar", "Nada"] }, { text: "¿A quién?", options: ["A nadie", "Al banco", "A mi empresa"] }] }],
  policies: [{ title: "Uso aceptable", version: "1.0", body: "Bloquea la pantalla.\n" }], person: { full_name: "Ana Pérez", email: "ana@example.com" }, completed: false, report_token: "r".repeat(80) };

it("takes an employee through a guide, a policy and the questions, and asks again what was wrong", async () => {
  window.history.replaceState(null, "", `/training#token=${TOKEN}`);
  const review = (right: boolean) => [{ guide: "phishing", question: 0, right, why: "Avisar es lo primero." }, { guide: "phishing", question: 1, right: true, why: "Tu empresa sabe qué hacer." }];
  const requests = stubApi({ "POST /api/v1/training/link": [200, page], "POST /api/v1/training/acknowledge": [
    [200, { recorded: false, passed: false, correct: 1, total: 2, review: review(false) }], [200, { recorded: true, passed: true, correct: 2, total: 2, review: review(true) }]] });
  renderWithProviders(<TrainingConfirm />);
  expect(await screen.findByRole("heading", { level: 1, name: "Seguridad" })).toBeTruthy();
  const next = () => fireEvent.submit(document.querySelector("form")!);
  fireEvent.click(screen.getByRole("radio", { name: "Pagar" }));
  fireEvent.click(screen.getByRole("radio", { name: "A mi empresa" }));
  next();
  expect(document.activeElement?.textContent).toBe("Uso aceptable");
  next();
  expect(screen.queryByLabelText(/Correo/)).toBeNull(); // their own link says who they are
  cleanup(); renderWithProviders(<TrainingConfirm />); // a reload of the tab: same part, same answers
  expect(await screen.findByRole("button", { name: "Enviar" })).toBeTruthy();
  next();
  expect(await sent(requests, "/acknowledge")).toEqual({ token: TOKEN, full_name: null, email: null, answers: { phishing: [0, 2] } });
  expect(await screen.findByRole("heading", { name: "Todavía no: 1 de 2 respuestas correctas" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Volver a intentarlo" }));
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Pagar" }).checked).toBe(false);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "A mi empresa" }).checked).toBe(true);
  fireEvent.click(screen.getByRole("radio", { name: "Avisar" }));
  next(); next(); next();
  expect(await screen.findByText("Has completado la formación: 2 de 2 respuestas correctas. Ha quedado registrada.")).toBeTruthy();
  expect(sessionStorage.getItem("atesta_training_draft:v1")).toBeNull();
  expect(screen.getByRole("link", { name: "Avisa a tu organización" }).getAttribute("href")).toBe(`/report#token=${page.report_token}`);
  const read = () => requests.filter((r) => r.url.endsWith("/training/link")).length;
  const before = read();
  fireEvent(window, new Event("visibilitychange")); // back from another tab: the result stays
  await new Promise((done) => setTimeout(done, 20));
  expect(read()).toBe(before);
});

it("sends a report without an account and thanks them", async () => {
  window.history.replaceState(null, "", `/report#token=${TOKEN}`);
  const requests = stubApi({ "POST /api/v1/employee-reports/link": [200, { lang: "en", organization: "Synthetic Team" }], "POST /api/v1/employee-reports": [201, { received_at: "2026-12-25T10:00:00Z" }] });
  renderWithProviders(<ReportForm />);
  fireEvent.change(await screen.findByLabelText("What happened"), { target: { value: "A strange email" } });
  expect(window.location.hash).toBe("");
  cleanup(); renderWithProviders(<ReportForm />); // a reload of the tab
  expect((await screen.findByLabelText<HTMLTextAreaElement>("What happened")).value).toBe("A strange email");
  const read = () => requests.filter((r) => r.url.endsWith("/link")).length;
  const before = read();
  fireEvent(window, new Event("visibilitychange")); // back from another tab: what is written stays
  await new Promise((done) => setTimeout(done, 20));
  expect(read()).toBe(before);
  fireEvent.submit(screen.getByRole("form", { name: "Report something odd" }));
  expect(await sent(requests, "/employee-reports")).toMatchObject({ token: TOKEN, what: "A strange email", name: "", contact: "" });
  expect(await screen.findByText("Synthetic Team has received your report.")).toBeTruthy();
  expect(sessionStorage.getItem("atesta_report_draft:v1")).toBeNull();
  cleanup(); sessionStorage.clear();
  renderWithProviders(<ReportForm />);
  expect(await screen.findByText("The link is missing. Open it exactly as you received it.")).toBeTruthy();
});

const report = { id: "r1", what: "<b>A strange email</b>", noticed_at: "2026-12-20T09:00:00Z", received_at: "2026-12-20T10:00:00Z", name: "", contact: "", decision: null };

it("turns a report into an incident, or closes it with a reason", async () => {
  const link = { url: `https://app.example.com/report#token=${TOKEN}`, available: true };
  const decision = { incident_id: "i9", note: "", decided_by: "Eva Ruiz", decided_at: "2026-12-20T11:00:00Z" };
  const requests = stubApi({
    // The last answer takes the report out of the list, as the server's does once it is an incident.
    [`GET ${base}/employee-reports`]: [[200, { link, waiting: 1, reports: [report] }], [200, { link, waiting: 1, reports: [report] }], [200, { link, waiting: 0, reports: [{ ...report, decision }] }]],
    [`GET ${base}/incidents/situations`]: [200, [{ ref: "a:exploited", framework_key: "a", framework_name: "Alpha", title_es: "Caso", title_en: "Exploited vulnerability", after: null, section: "Article 3", text_es: "Texto.", text_en: "Text.", source: "https://example.test/act", followed: true }]],
    [`GET ${base}/incidents/criteria`]: [200, []], [`POST ${base}/employee-reports/r1/incident`]: [201, { id: "i9" }], [`POST ${base}/employee-reports/r1/dismissal`]: [201, null],
  });
  renderWithProviders(<EmployeeReportsPanel org={member} />);
  expect(await screen.findByText("<b>A strange email</b>")).toBeTruthy(); // their words are text (rule 5)
  expect(screen.queryByRole("button", { name: "Replace the link" })).toBeNull(); // an administrator's
  fireEvent.click(screen.getByRole("button", { name: "Nothing more to do" }));
  fireEvent.change(screen.getByLabelText("Why nothing more is needed"), { target: { value: "A test" } });
  fireEvent.click(screen.getByRole("button", { name: "Save the decision" }));
  expect(await sent(requests, "/dismissal")).toEqual({ note: "A test" });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Record as an incident" }));
  const panel = await screen.findByRole("dialog");
  fireEvent.change(within(panel).getByLabelText("Short description"), { target: { value: "Phishing" } });
  fireEvent.click(await within(panel).findByLabelText("Exploited vulnerability"));
  fireEvent.click(within(panel).getByRole("button", { name: "Record" }));
  expect(await sent(requests, "/incident")).toMatchObject({ title: "Phishing", aware_at: "2026-12-20T10:00:00.000Z", situations: ["a:exploited"] });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/incident?org=primary&id=i9"));
});

it("creates, replaces and closes the link after asking", async () => {
  const none = { link: { url: null, available: true }, waiting: 0, reports: [] };
  const open = { ...none, link: { url: "https://app.example.com/report#token=x", available: true } };
  const requests = stubApi({ [`GET ${base}/employee-reports`]: [[200, none], [200, open]], [`POST ${base}/employee-reports/link`]: [201, open.link] });
  renderWithProviders(<EmployeeReportsPanel org={owner} />);
  fireEvent.click(await screen.findByRole("button", { name: "Create the link" }));
  expect(await screen.findByDisplayValue(open.link.url)).toBeTruthy();
  const before = requests.filter((r) => r.method === "POST").length;
  fireEvent.click(await screen.findByRole("button", { name: "Replace the link" }));
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(before);
  fireEvent.click(screen.getByRole("button", { name: "Replace it" }));
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(before + 1));
});

it("tells apart what was typed in the shared link", async () => {
  const person = { full_name: "Ana Pérez", email: "ana@example.com", team: "", completed_at: null, typed_at: "2026-12-02T10:00:00Z", missing: false, left: false, mails: 0, mailed_at: null, attempts: 1, correct: 3, total: 4 };
  stubApi({
    [`GET ${base}/training-guides`]: [200, [guide]],
    [`GET ${base}/training-campaigns/c1`]: [200, { ...campaign, expected: 1, completed: 0, typed: 1, missing: 0, acknowledgements: [], people: [person] }],
  });
  renderWithProviders(<TrainingCampaignView org={owner} campaignId="c1" />);
  expect(await screen.findByText("Nobody is missing. 1 confirmed only through the shared link.")).toBeTruthy();
  expect(screen.getByText(/^Shared link, .*2026$/)).toBeTruthy();
  expect(screen.getByText("The name was typed, not verified")).toBeTruthy();
  expect(screen.queryByText(/^Completed on/)).toBeNull();
});
