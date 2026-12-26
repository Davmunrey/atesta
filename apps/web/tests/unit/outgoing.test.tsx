// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DossierView } from "@/components/dossier-view";
import { TrainingConfirm } from "@/components/training-confirm";
import type { Dossier } from "@/lib/api/dossier";
import type { VerifiedCopy } from "@/lib/verifiable-copy";
import fixture from "../fixtures/verifiable-copy.json";
import { downloaded, renderWithProviders, stubApi } from "./render";

// What leaves Atesta can be read in Spanish (english-only spec). Every English text carries a mark here, so one
// that is missing from outgoing-es.json, which would read in English, is seen.
const MARK = "¤";
vi.mock("../../messages/en.json", async (original) => {
  const mark = (value: unknown): unknown => typeof value === "string" ? `¤${value}`
    : Object.fromEntries(Object.entries(value as object).map(([key, inner]) => [key, mark(inner)]));
  return { default: mark((await original<{ default: object }>()).default) };
});

beforeEach(() => { sessionStorage.clear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const { dossier } = JSON.parse(Buffer.from(fixture.complete.payload, "base64url").toString()) as VerifiedCopy;
const org = { organization_id: "primary", organization_name: "Pruebas S.L.", role: "auditor" as const, access_expires_on: null, closure_erase_after: null };
const url = "/api/v1/orgs/primary/frameworks/ens/dossier";
const body = () => document.querySelector<HTMLElement>(".dossier-body")!;

it("draws and downloads the whole dossier in Spanish when the organization chose it", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={{ ...org, organization_locale: "es" }} frameworkKey="ens" />);
  expect(await screen.findByRole("heading", { name: "Registros periódicos (últimos 12 meses)" })).toBeTruthy();
  expect(body().lang).toBe("es");
  const read = [...body().querySelectorAll("*")].filter((e) => !e.closest("[lang=en]") && e.children.length === 0).map((e) => e.textContent!);
  expect(read.filter((line) => line.includes(MARK))).toEqual([]);
  const evidence = (dossier as Dossier).requirements.flatMap((r) => r.expected_evidence?.items ?? []);
  expect(evidence.length).toBeGreaterThan(0);
  expect(evidence.filter((item) => !body().textContent!.includes(item.es))).toEqual([]);
  const file = await downloaded("md");
  expect(file.text).toContain("Registros periódicos");
  expect(file.text.split("\n").filter((line) => line.includes(MARK))).toEqual([]);
  expect(file.name).not.toContain(MARK);
  expect(body().textContent).toMatch(/\d de (enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre) de 20\d\d/);
});

it("writes each document in the language chosen for it", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={org} frameworkKey="ens" />);
  const language = await screen.findByLabelText<HTMLSelectElement>(/Language of the document/);
  expect([language.value, body().lang]).toEqual(["en", "en"]);
  fireEvent.change(language, { target: { value: "es" } });
  expect(await screen.findByRole("heading", { name: "Registros periódicos (últimos 12 meses)" })).toBeTruthy();
});

it("asks an employee to confirm a training course in the organization's language", async () => {
  window.history.replaceState(null, "", "/training#token=t");
  stubApi({ "POST /api/v1/training/link": [200, { lang: "es", organization: "Pruebas S.L.", title: "Phishing 2026", material_url: "https://example.com/m.pdf", closes_on: "2026-12-31", minutes: 0, guides: [], policies: [], person: null, completed: false, report_token: null }], "POST /api/v1/training/acknowledge": [200, { recorded: true, passed: true, correct: 0, total: 0, review: [] }] });
  renderWithProviders(<TrainingConfirm />);
  const page = (await screen.findByRole("heading", { name: /Phishing 2026/ })).closest<HTMLElement>("[lang]")!;
  expect(page.lang).toBe("es");
  expect(page.textContent).not.toContain(MARK);
  fireEvent.change(within(page).getAllByRole("textbox")[0]!, { target: { value: "Ana Pérez" } });
  fireEvent.change(within(page).getAllByRole("textbox")[1]!, { target: { value: "ana@example.com" } });
  for (const box of within(page).queryAllByRole("checkbox")) fireEvent.click(box);
  fireEvent.submit(page.querySelector("form")!);
  await waitFor(() => expect(within(page).getByRole("status").textContent).not.toBe(""));
  expect(page.textContent).not.toContain(MARK);
});

it("tells an employee about a lost connection in the organization's language (#775)", async () => {
  window.history.replaceState(null, "", "/training#token=t");
  stubApi({ "POST /api/v1/training/link": [200, { lang: "es", organization: "Pruebas S.L.", title: "Phishing 2026", material_url: "https://example.com/m.pdf", closes_on: "2026-12-31", minutes: 0, guides: [], policies: [], person: null, completed: false, report_token: null }] });
  const working = globalThis.fetch;
  vi.stubGlobal("fetch", (request: Request) => request.url.endsWith("/acknowledge") ? Promise.reject(new TypeError("Failed to fetch")) : working(request));
  const online = vi.spyOn(navigator, "onLine", "get");
  renderWithProviders(<TrainingConfirm />);
  const page = (await screen.findByRole("heading", { name: /Phishing 2026/ })).closest<HTMLElement>("[lang]")!;
  fireEvent.change(within(page).getAllByRole("textbox")[0]!, { target: { value: "Ana Pérez" } });
  fireEvent.change(within(page).getAllByRole("textbox")[1]!, { target: { value: "ana@example.com" } });
  for (const box of within(page).queryAllByRole("checkbox")) fireEvent.click(box);
  for (const [connected, text] of [[true, /puede que esto se haya guardado/], [false, /No se ha podido conectar con Grulla/]] as const) {
    online.mockReturnValue(connected);
    fireEvent.submit(page.querySelector("form")!);
    await waitFor(() => expect(within(page).getByRole("alert").textContent).toMatch(text));
  }
  expect(page.textContent).not.toContain(MARK);
});
