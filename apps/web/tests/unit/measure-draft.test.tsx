// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AssessmentForm } from "@/components/self-assessment";
import type { Register } from "@/lib/api/register-hooks";
import { DRAFTS_KEY, forgetDrafts, forgetOnSignOut, keepDraftsOf, signOutDrafts } from "@/lib/measure-draft";
import { renderWithProviders, stubApi } from "./render";
import { AccountMenu } from "@atesta/ui/app-shell";

beforeEach(() => window.sessionStorage.clear());
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

type Item = Register["items"][number];
const item: Item = {
  code: "a.1", title_es: "a.1", title_en: null, has_evidence: false, selection_basis: null,
  proposal: { decision: "undecided", rule: null, level: null }, assessment: null, assignment: null,
};
const recorded: Item["assessment"] = {
  applicability: "applies", implementation: "implemented", regularly_reviewed: false, justification: "Lo de Ana.", performed_by: "",
  performed_on: null, evidence_statement_ids: [], notes: "", maturity: null, recorded_by: "u-ana", recorded_at: "2026-11-22T10:00:00Z",
} as Item["assessment"];
const show = (over: Partial<Item> = {}, who: { userId?: string; frameworkKey?: string; orgId?: string; canAssess?: boolean } = {}) =>
  renderWithProviders(<AssessmentForm item={{ ...item, ...over }} orgId="primary" frameworkKey="alpha" canEdit canAssess userId="u-1" {...who} />);
const open = () => fireEvent.click(screen.getByRole("button", { name: "Evaluar esta medida" }));
const field = () => screen.getByLabelText<HTMLTextAreaElement>("Justificación");
const type = (value: string) => fireEvent.change(field(), { target: { value } });

it("opens a measure with what was typed and not saved, and says so", () => {
  stubApi({});
  show(); open(); type("Diez líneas.");
  fireEvent.change(screen.getByLabelText("Implantación"), { target: { value: "partially_implemented" } });
  cleanup();
  show();
  expect(field().value).toBe("Diez líneas.");
  expect(screen.getByLabelText<HTMLSelectElement>("Implantación").value).toBe("partially_implemented");
  expect(screen.getByText(/Hemos recuperado lo que escribiste/)).toBeTruthy();
});

it("keeps nothing for a form that was only opened", () => {
  stubApi({});
  show(); open(); cleanup(); show();
  expect(screen.queryByLabelText("Justificación")).toBeNull();
  expect(window.sessionStorage.length).toBe(0);
});

it("forgets it when cancelled, and the form starts clean again", () => {
  stubApi({});
  show(); open(); type("Borrador.");
  fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(window.sessionStorage.length).toBe(0);
  open();
  expect(field().value).toBe("");
});

it("forgets it once saved, and keeps it when the save is refused", async () => {
  stubApi({ "POST /api/v1/orgs/primary/frameworks/alpha/register/a.1": [[409, { detail: { code: "x" } }], [201, recorded]] });
  show(); open(); type("Definitivo.");
  fireEvent.change(screen.getByLabelText("Implantación"), { target: { value: "implemented" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await screen.findByRole("alert");
  expect(window.sessionStorage.getItem(DRAFTS_KEY)).toContain("Definitivo.");
  fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() => expect(window.sessionStorage.length).toBe(0));
});

it("warns when somebody assessed the measure meanwhile", () => {
  stubApi({});
  show(); open(); type("Lo mío."); cleanup();
  show({ assessment: recorded });
  expect(field().value).toBe("Lo mío.");
  expect(screen.getByText(/se ha evaluado después/)).toBeTruthy();
});

it.each([{ userId: "u-2" }, { frameworkKey: "beta" }, { orgId: "other" }, { canAssess: false }])("never shows it elsewhere (%o)", (who) => {
  stubApi({});
  show(); open(); type("Privado."); cleanup();
  show({}, who);
  expect(screen.queryByText(/Hemos recuperado/)).toBeNull();
  expect(screen.queryByDisplayValue("Privado.")).toBeNull();
});

it("goes with the person: signing out empties it, and so does somebody else", () => {
  stubApi({});
  show(); open(); type("Privado.");
  keepDraftsOf("u-1");
  expect(window.sessionStorage.getItem(DRAFTS_KEY)).toContain("Privado.");
  keepDraftsOf("u-2");
  expect(window.sessionStorage.length).toBe(0);
  type("Otra vez.");
  forgetDrafts();
  expect(window.sessionStorage.length).toBe(0);
});

it("works without storage, or with something else in it", () => {
  stubApi({});
  window.sessionStorage.setItem(DRAFTS_KEY, "{not json");
  show(); open(); type("Sigue."); cleanup();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("off"); });
  show(); open(); type("Sin guardar en la pestaña.");
  expect(field().value).toBe("Sin guardar en la pestaña.");
});

/** The same form while the register is read again underneath it. */
function Live({ canAssess = true }: { canAssess?: boolean }) {
  const [at, setAt] = useState<{ assessment: Item["assessment"]; canAssess: boolean }>({ assessment: null, canAssess });
  return <>
    <button type="button" onClick={() => setAt({ ...at, assessment: recorded })}>refetch</button>
    <button type="button" onClick={() => setAt({ ...at, canAssess: !at.canAssess })}>reassign</button>
    <AssessmentForm item={{ ...item, assessment: at.assessment }} orgId="primary" frameworkKey="alpha" canEdit canAssess={at.canAssess} userId="u-1" />
  </>;
}
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("still warns when the newer assessment arrived while the person was typing", () => {
  stubApi({});
  renderWithProviders(<Live />); open(); type("Lo mí"); press("refetch"); type("Lo mío."); cleanup();
  show({ assessment: recorded });
  expect(screen.getByText(/se ha evaluado después/)).toBeTruthy();
});

it("opens on the assessment as it is now, not as it was when the page loaded", () => {
  stubApi({});
  renderWithProviders(<Live />); press("refetch"); press("Actualizar");
  expect(field().value).toBe("Lo de Ana.");
});

it("recovers it when the right to assess comes back", () => {
  stubApi({});
  show(); open(); type("Diez líneas."); cleanup();
  renderWithProviders(<Live canAssess={false} />);
  expect(screen.queryByRole("button", { name: "Evaluar esta medida" })).toBeNull();
  press("reassign"); open();
  expect(field().value).toBe("Diez líneas.");
  expect(screen.getByText(/Hemos recuperado/)).toBeTruthy();
});

it("signs out of every tab, with a middle click too", async () => {
  stubApi({});
  const stop = forgetOnSignOut();
  show(); open(); type("Privado.");
  const other = new BroadcastChannel("atesta_sign_out");
  other.postMessage(null);
  await waitFor(() => expect(window.sessionStorage.length).toBe(0));
  other.close(); stop();
  type("Otra vez."); cleanup();
  renderWithProviders(<AccountMenu email="ana@example.test" signOutHref="#out" onSignOut={signOutDrafts} />);
  const link = screen.getByText("Cerrar sesión");
  fireEvent(link, new MouseEvent("auxclick", { bubbles: true, button: 2 }));
  expect(window.sessionStorage.length).toBe(1);
  fireEvent(link, new MouseEvent("auxclick", { bubbles: true, button: 1 }));
  expect(window.sessionStorage.length).toBe(0);
});
