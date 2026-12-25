// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OverviewDashboard } from "@/components/overview-dashboard";
import type { Readiness } from "@/lib/api/register-hooks";
import type { Start } from "@/lib/api/start-hooks";
import type { Role } from "@/lib/permissions";
import { overview } from "../fixtures/overview";
import { renderWithProviders, stubApi } from "./render";

// The guided start (guided-start spec): questions first, a cited proposal, a person's choice.
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; window.localStorage.clear(); });
const base = "/api/v1/orgs/primary";
const [alpha, beta] = overview.frameworks.filter((f) => f.requirements > 0);
const ready = (over: Partial<Readiness> = {}): Readiness => ({
  key: alpha!.key, name: alpha!.name, total: 3, assessed: 0, implemented: 0, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 0, has_axes: true,
  scope_defined: false, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {}, last_assessed_at: null, followed: true, audit_on: null, groups: [], unevidenced: 0, ...over });
const option = (id: string, alone = false) => ({ id, label_es: `Opción ${id}`, label_en: `Option ${id}`, alone });
const question = (id: string, several: boolean, answer: string[] = []) => ({ id, several, answer, title_es: `¿Pregunta ${id}?`, title_en: `Question ${id}?`,
  help_es: "Ayuda.", help_en: "Help.", options: [option("a"), option("b"), option("none", true)] });
const fresh: Start = { pending: true, following: [], reviewed: false, questions: [question("one", false), question("two", true)], proposals: [], to_find_out: [] };
const reason = { question: "one", option: "a", reason_es: "Nombra tu actividad.", reason_en: "It names your activity.", source: "https://example.test/law", locator_es: "Norma, artículo 1", locator_en: "Act, Article 1" };
const answered: Start = { ...fresh, questions: [question("one", false, ["a"]), question("two", true, ["unknown"])], to_find_out: ["two"],
  proposals: [{ framework_key: alpha!.key, name: alpha!.name, measures: 3, reasons: [reason] }] };

function home(start: Start, { role = "owner" as Role, readiness = [ready()], routes = {}, locale = "es" as "es" | "en" } = {}) {
  const requests = stubApi({ [`GET ${base}/overview`]: [200, overview], [`GET ${base}/readiness`]: [200, readiness], [`GET ${base}/start`]: [200, start],
    [`GET ${base}/my-work`]: [200, []], [`GET ${base}/routines/due`]: [200, []], ...routes });
  renderWithProviders(<OverviewDashboard orgId="primary" org={{ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null }} />, locale);
  return requests;
}
const posted = async (requests: Request[], path: string) => vi.waitFor(async () => {
  const found = requests.filter((r) => r.method === "POST" && r.url.endsWith(path));
  if (found.length === 0) throw new Error("nothing posted");
  return found.at(-1)!.clone().json() as Promise<unknown>;
});
const next = () => screen.getByRole("button", { name: "Siguiente" }) as HTMLButtonElement;

it("asks one question at a time, with nothing chosen, and saves each answer", async () => {
  const requests = home(fresh, { routes: { [`POST ${base}/start/answers`]: [[201, { ...fresh, questions: [question("one", false, ["a"]), question("two", true)] }], [201, answered]] } });
  expect(await screen.findByRole("heading", { name: "¿Pregunta one?" })).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Marcos" })).toBeNull(); // no list of frameworks before the questions
  expect(screen.getAllByRole("radio").some((r) => (r as HTMLInputElement).checked)).toBe(false);
  expect(next().disabled).toBe(true);
  fireEvent.click(screen.getByRole("radio", { name: "Opción a" }));
  fireEvent.click(next());
  expect(await posted(requests, "/start/answers")).toEqual({ question: "one", options: ["a"] });

  const second = await screen.findByRole("heading", { name: "¿Pregunta two?" });
  expect(document.activeElement).toBe(second);
  const box = (name: string) => screen.getByRole("checkbox", { name }) as HTMLInputElement;
  fireEvent.click(box("Opción a")); fireEvent.click(box("Opción b"));
  expect([box("Opción a").checked, box("Opción b").checked]).toEqual([true, true]);
  fireEvent.click(box("Opción none"));
  expect([box("Opción a").checked, box("Opción none").checked]).toEqual([false, true]);
  fireEvent.click(box("No lo sé"));
  expect([box("Opción none").checked, box("No lo sé").checked]).toEqual([false, true]);
  fireEvent.click(next());
  expect(await screen.findByRole("heading", { name: "Por lo que dices, este marco puede afectarte" })).toBeTruthy();
  // Ticked although the answer's proposal reaches this step after it opens.
  expect(((await screen.findByRole("checkbox", { name: new RegExp(`^${alpha!.name}`) })) as HTMLInputElement).checked).toBe(true);
  expect(await posted(requests, "/start/answers")).toEqual({ question: "two", options: ["unknown"] });
  fireEvent.click(screen.getByRole("button", { name: "Atrás" }));
  expect(box("No lo sé").checked).toBe(true); // going back keeps what was said
});

it("says why it proposes each framework, with the official source, and what is left to find out", async () => {
  home(answered);
  const link = await screen.findByRole("link", { name: "Norma, artículo 1" });
  expect(link.getAttribute("href")).toBe("https://example.test/law");
  expect(link.closest("li")!.textContent).toContain("Has dicho: «Opción a». Nombra tu actividad.");
  expect(screen.getByText(/No dice si una ley se te aplica/)).toBeTruthy();
  expect(screen.getByText("Te queda por averiguar:").parentElement!.textContent).toContain("¿Pregunta two?");
});

it("follows what the person ticks, with the date for the framework they name, and gives way to the home", async () => {
  const requests = home(answered, { routes: { [`POST ${base}/start/frameworks`]: [201, { ...answered, pending: false }] } });
  fireEvent.click(await screen.findByRole("checkbox", { name: new RegExp(`^${beta!.name}`) }));
  fireEvent.change(screen.getByLabelText("¿Para cuándo lo necesitas? (opcional)"), { target: { value: "2027-06-01" } });
  fireEvent.change(screen.getByLabelText("¿Qué marco es para esa fecha?"), { target: { value: beta!.key } });
  fireEvent.click(screen.getByRole("button", { name: "Empezar con 2 marcos" }));
  expect(await posted(requests, "/start/frameworks")).toEqual({ followed: [alpha!.key, beta!.key], audit_on: "2027-06-01", audit_framework: beta!.key });
  expect(await screen.findByRole("region", { name: "Marcos" })).toBeTruthy();
  expect(screen.queryByText("¿Por dónde empezamos?")).toBeNull();
});

it("lets the person skip to the frameworks, with none ticked, or decide later", async () => {
  home(fresh);
  fireEvent.click(await screen.findByRole("button", { name: "Saltar las preguntas" }));
  expect(screen.getAllByRole("checkbox").some((c) => (c as HTMLInputElement).checked)).toBe(false);
  expect((screen.getByRole("button", { name: "Elige al menos un marco" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Decidir más tarde" }));
  expect(await screen.findByRole("region", { name: "Marcos" })).toBeTruthy();
  cleanup();
  home(fresh); // the next visit does not ask again, unless the person comes from Marcos to answer
  expect(await screen.findByRole("region", { name: "Marcos" })).toBeTruthy();
  expect(screen.queryByText("¿Por dónde empezamos?")).toBeNull();
  cleanup();
  window.location.hash = "#inicio";
  home(fresh);
  expect(await screen.findByText("¿Por dónde empezamos?")).toBeTruthy();
});

it("keeps what is followed today, ticked and in sight, when somebody answers again", async () => {
  window.location.hash = "#inicio";
  const requests = home({ ...answered, pending: false, following: [beta!.key] }, { routes: { [`POST ${base}/start/frameworks`]: [201, { ...answered, pending: false }] } });
  const kept = (await screen.findByText("Ya trabajas con este marco")).nextElementSibling as HTMLElement;
  expect((within(kept).getByRole("checkbox", { name: new RegExp(`^${beta!.name}`) }) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Empezar con 2 marcos" }));
  expect(await posted(requests, "/start/frameworks")).toMatchObject({ followed: [alpha!.key, beta!.key] });
});

it("asks nobody who cannot decide, nor an organization that has begun", async () => {
  for (const [role, readiness] of [["member", [ready()]], ["auditor", [ready()]], ["owner", [ready({ assessed: 1 })]]] as const) {
    const requests = home(fresh, { role, readiness: [...readiness] });
    await screen.findByRole("region", { name: "Marcos" });
    expect(requests.some((r) => r.url.endsWith("/start"))).toBe(false);
    cleanup();
  }
});

it("opens again from Marcos, and reads in English", async () => {
  window.location.hash = "#inicio";
  home({ ...answered, pending: false }, { readiness: [ready({ assessed: 1 })], locale: "en" });
  const why = await screen.findByRole("link", { name: "Act, Article 1" });
  expect(why.closest("li")!.textContent).toContain("You said: “Option a”. It names your activity.");
  fireEvent.click(screen.getByRole("button", { name: "Decide later" }));
  expect(await screen.findByRole("region", { name: "Frameworks" })).toBeTruthy();
  expect(window.location.hash).toBe("");
  expect(within(document.body).queryByText("Where do we start?")).toBeNull();
});
