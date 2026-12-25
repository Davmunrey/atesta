// @vitest-environment jsdom
/** Writing to the Atesta team from the help panel (customer-experience spec, issue 718). */
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TeamHelp, type TeamView } from "@/components/assistant/support";
import { AppAssistant } from "@/components/assistant/launcher";
import { AuthGate } from "@/components/auth-gate";
import { useState } from "react";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { renderWithProviders, stubApi } from "./render";

const params = vi.hoisted(() => ({ value: "org=o1" }));
vi.mock("next/navigation", () => ({ usePathname: () => "/app/framework/", useSearchParams: () => new URLSearchParams(params.value), useRouter: () => ({ replace: vi.fn() }) }));
beforeEach(() => { params.value = "org=o1"; window.localStorage.clear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const PATH = "/api/v1/orgs/o1/support";
const message = (turn: string, body: string, at: string) => ({ id: `${turn}${at}`, turn, body, written_by: turn === "answer" ? null : "me", written_at: at });
const thread = { id: "t1", page: "/app/framework", error_code: null, opened_by: "me", status: "answered", answer_by: null,
  messages: [message("question", "¿Cómo exporto?", "2026-12-21T10:00:00Z"), message("answer", "Desde el dossier.", "2026-12-22T10:00:00Z")] };
const me = { id: "me", email: "me@example.test", display_name: null, memberships: [{ organization_id: "o1", organization_name: "Alfa", role: "member", access_expires_on: null, closure_erase_after: null }] };

function Panel() {
  const [view, setView] = useState<TeamView>("home");
  return <AuthGate><TeamHelp orgId="o1" view={view} setView={setView} /></AuthGate>;
}

it("shows what the team receives, with the last error seen, and names the day", async () => {
  const made = { ...thread, status: "waiting", answer_by: "2026-12-28", messages: [thread.messages[0]] };
  const requests = stubApi({ "GET /api/v1/me": [200, me], [`GET ${PATH}`]: [[200, { answer_by: "2026-12-28", threads: [] }], [200, { answer_by: "2026-12-28", threads: [made] }]], [`POST ${PATH}`]: [201, made] });
  renderWithProviders(<><ErrorMessage error={new ApiError(409, "compliance.review_changed")} /><Panel /></>);
  fireEvent.click(await screen.findByRole("button", { name: "Escribir un mensaje" }));
  const facts = screen.getByText("Esto es lo que recibe el equipo").parentElement!;
  expect(within(facts).getByText("/app/framework")).toBeTruthy();
  expect(within(facts).getByText("compliance.review_changed")).toBeTruthy();
  expect(await screen.findByText("Te respondemos como muy tarde el lunes, 28 de diciembre.")).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox", { name: "Tu mensaje" }), { target: { value: "¿Cómo exporto?" } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByRole("heading", { name: "Conversación con Atesta" })).toBeTruthy();
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ body: "¿Cómo exporto?", page: "/app/framework", error_code: "compliance.review_changed" });
});

it("reads an answer and marks the conversation as solved", async () => {
  const requests = stubApi({ "GET /api/v1/me": [200, me], [`GET ${PATH}`]: [200, { answer_by: "2026-12-28", threads: [thread] }], [`POST ${PATH}/t1/solution`]: [200, thread] });
  renderWithProviders(<Panel />);
  fireEvent.click(await screen.findByRole("button", { name: /¿Cómo exporto\?.*Respondida/ }));
  expect(screen.getByText("Desde el dossier.")).toBeTruthy();
  expect(screen.getByText(/Equipo de Atesta/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Está resuelto" }));
  await vi.waitFor(() => expect(requests.some((r) => r.url.endsWith("/solution"))).toBe(true));
});

it("gives the address when the app cannot carry the message", async () => {
  stubApi({ "GET /api/v1/me": [200, me], [`GET ${PATH}`]: [403, { detail: { code: "identity.organization_suspended" } }] });
  renderWithProviders(<Panel />);
  expect((await screen.findByRole("link", { name: /@/ })).getAttribute("href")).toMatch(/^mailto:/);
  expect(screen.queryByRole("button", { name: "Escribir un mensaje" })).toBeNull();
});

it("marks the help button until the answer is read, and opens from the email's link", async () => {
  const show = vi.fn();
  HTMLElement.prototype.showPopover = show;
  params.value = "org=o1&help=team";
  stubApi({ "GET /api/v1/me": [200, me], [`GET ${PATH}`]: [200, { answer_by: "2026-12-28", threads: [thread] }] });
  renderWithProviders(<AuthGate><AppAssistant /></AuthGate>);
  expect(await screen.findByRole("button", { name: "Ayuda, 1 respuesta sin leer" })).toBeTruthy();
  expect(show).toHaveBeenCalled();
  cleanup();
  renderWithProviders(<Panel />);
  fireEvent.click(await screen.findByRole("button", { name: /¿Cómo exporto\?/ }));
  cleanup();
  renderWithProviders(<AuthGate><AppAssistant /></AuthGate>);
  expect(await screen.findByRole("button", { name: "Ayuda" })).toBeTruthy();
});

it("keeps the mark for an answer nobody opened when a later one is read", async () => {
  const later = { ...thread, id: "t2", messages: [message("question", "¿Y el ZIP?", "2026-12-22T10:00:00Z"), message("answer", "En Ajustes.", "2026-12-23T10:00:00Z")] };
  stubApi({ "GET /api/v1/me": [200, me], [`GET ${PATH}`]: [200, { answer_by: "2026-12-28", threads: [thread, later] }] });
  renderWithProviders(<Panel />);
  fireEvent.click(await screen.findByRole("button", { name: /¿Y el ZIP\?/ }));
  cleanup();
  renderWithProviders(<AuthGate><AppAssistant /></AuthGate>);
  expect(await screen.findByRole("button", { name: "Ayuda, 1 respuesta sin leer" })).toBeTruthy();
});
