// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PoliciesView } from "@/components/policies-view";
import { PolicyView } from "@/components/policy-view";
import { renderWithProviders, stubApi } from "./render";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
beforeEach(() => { Element.prototype.scrollIntoView = () => {}; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); push.mockReset(); });

const org = (role: "owner" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary";
const url = `${base}/policies/p1`;
const HASH = "a".repeat(64);
const text = (number: number, body: string, gaps: string[] = []) => ({ number, body, gaps, sha256: HASH, note: "", written_by: "ana@example.com", written_at: "2026-12-20T10:00:00Z" });
const approval = (version: string, number: number | null) => ({ version, approver_name: "Dirección", approved_on: "2026-12-20", sha256: HASH, text_number: number, recorded_at: "2026-12-20T11:00:00Z", recorded_by: null });
const detail = (over: Record<string, unknown> = {}) => {
  const latest = (over.text ?? null) as ReturnType<typeof text> | null;
  const approvals = (over.approvals ?? []) as ReturnType<typeof approval>[];
  return {
    id: "p1", title: "Copias", location_url: null, template_key: null, template_reviewed_by: null, review_months: 12, created_at: "2026-12-01T00:00:00Z",
    text_number: latest?.number ?? null, latest: approvals[0] ?? null, next_review_on: approvals[0] ? "2999-12-20" : null, retired: null,
    texts: latest ? Array.from({ length: latest.number }, (_, i) => text(latest.number - i, "")) : [], approvals, controls: [], ...over,
  };
};
const posted = async (requests: Request[], end: string) => {
  await waitFor(() => expect(requests.some((r) => r.method === "POST" && r.url.endsWith(end))).toBe(true));
  return requests.findLast((r) => r.method === "POST" && r.url.endsWith(end))!.clone().json();
};

it("starts a policy from a template, in the language chosen, saying nobody has reviewed it", async () => {
  const template = (title: string) => ({ key: "backup_continuity", title, purpose: "Qué se copia", body: "## Objetivo", review_months: 12, reviewed_by: null, controls: [] });
  const requests = stubApi({
    [`GET ${base}/policies`]: [200, []], [`GET ${base}/retired-policies`]: [200, []],
    [`GET ${base}/policy-templates`]: [[200, [template("Política de copias")]], [200, [template("Backup policy")]]],
    [`POST ${base}/policies`]: [201, detail({ text: text(1, "x") })],
  });
  renderWithProviders(<PoliciesView org={org("owner")} />);
  expect(screen.getByText(/ninguna persona cualificada los ha revisado/)).toBeTruthy();
  expect(await screen.findByRole("heading", { name: "Política de copias" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Idioma del texto"), { target: { value: "en" } });
  fireEvent.click(await screen.findByRole("button", { name: /^Usar plantilla\s*«Backup policy»$/ }));
  expect(await posted(requests, "/policies")).toEqual({ template_key: "backup_continuity", locale: "en", review_months: 12 });
  await waitFor(() => expect(push).toHaveBeenCalledWith("/app/policy?org=primary&id=p1"));
});

it("creates one policy when the button is clicked twice", async () => {
  const requests = stubApi({
    [`GET ${base}/policies`]: [200, []], [`GET ${base}/retired-policies`]: [200, []],
    [`GET ${base}/policy-templates`]: [200, [{ key: "k", title: "Copias", purpose: "", body: "", review_months: 12, reviewed_by: null, controls: [] }]],
    [`POST ${base}/policies`]: [201, detail({ text: text(1, "x") })],
  });
  push.mockClear();
  renderWithProviders(<PoliciesView org={org("owner")} />);
  const button = await screen.findByRole("button", { name: /^Usar plantilla/ });
  act(() => { button.click(); button.click(); }); // both arrive before React can disable it
  await waitFor(() => expect(push).toHaveBeenCalled());
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("offers no way to create or approve to someone who only reads", async () => {
  stubApi({ [`GET ${base}/policies`]: [200, [detail()]], [`GET ${base}/retired-policies`]: [200, []] });
  renderWithProviders(<PoliciesView org={org("auditor")} />);
  await screen.findByRole("link", { name: "Copias" });
  expect(screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Ayuda: Políticas"]);
});

it("asks for each missing detail once, fills the text with it, and blocks approval until then", async () => {
  const requests = stubApi({
    [`GET ${url}`]: [200, detail({ text: text(1, "[[Quién]] decide. Avisa a [[Quién]] y [[Dónde]].", ["Quién", "Dónde"]) })],
    [`POST ${url}/texts`]: [201, detail()],
  });
  renderWithProviders(<PolicyView org={org("owner")} policyId="p1" />);
  expect(await screen.findByRole("heading", { name: "Faltan 2 datos por completar" })).toBeTruthy();
  expect(screen.getByText("Completa los datos que faltan antes de aprobar.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Aprobar" })).toBeNull();
  const save = screen.getByRole("button", { name: "Completar el texto" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Quién"), { target: { value: "Ana" } });
  fireEvent.click(save);
  expect(await posted(requests, "/texts")).toEqual({ body: "Ana decide. Avisa a Ana y [[Dónde]].", based_on: 1, note: "" });
});

it("approves exactly the text on screen, only after the person says they have read it", async () => {
  const requests = stubApi({
    [`GET ${url}`]: [200, detail({ text: text(3, "Hola"), approvals: [approval("1.0", 1)] })],
    [`POST ${url}/approvals`]: [201, detail()],
  });
  renderWithProviders(<PolicyView org={org("owner")} policyId="p1" />);
  expect(await screen.findByText("La versión 1.0 sigue en vigor. El texto 3 tiene cambios sin aprobar.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Aprobar" }));
  expect((screen.getByLabelText("Versión") as HTMLInputElement).value).toBe("1.1");
  const read = screen.getByLabelText(/He leído este texto/) as HTMLInputElement;
  expect(read.required && !read.checked).toBe(true);
  fireEvent.click(read);
  fireEvent.click(screen.getByRole("button", { name: "Registrar" }));
  expect(await posted(requests, "/approvals")).toMatchObject({ version: "1.1", approver_name: "Dirección", text_number: 3, sha256: null });
});

it("shows what changed since the version in force", async () => {
  stubApi({
    [`GET ${url}`]: [200, detail({ text: text(2, "Igual\nCada hora"), approvals: [approval("1.0", 1)] })],
    [`GET ${url}/texts/1`]: [200, text(1, "Igual\nCada día")],
  });
  renderWithProviders(<PolicyView org={org("auditor")} policyId="p1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Ver qué cambia" }));
  const changes = await screen.findByRole("region", { name: "Cambios desde la versión 1.0" });
  expect(within(changes).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["1 línea sin cambios", "QuitadoCada día", "AñadidoCada hora"]);
});

it("loses nothing when someone else saved first, and saves theirs as the next text", async () => {
  const requests = stubApi({
    [`GET ${url}`]: [[200, detail({ text: text(1, "uno") })], [200, detail({ text: text(2, "dos") })]],
    [`POST ${url}/texts`]: [[409, { detail: { code: "compliance.policy_text_stale" } }], [201, detail({ text: text(3, "mío") })]],
  });
  renderWithProviders(<PolicyView org={org("member")} policyId="p1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Editar" }));
  const area = screen.getByLabelText("Texto de la política") as HTMLTextAreaElement;
  fireEvent.change(area, { target: { value: "mío" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar texto" }));
  expect(await screen.findByText("Otra persona ha guardado un texto más reciente. El tuyo no se ha guardado.")).toBeTruthy();
  const next = await screen.findByRole("button", { name: "Guardar el mío a continuación" });
  expect(area.value).toBe("mío");
  expect(screen.getByRole("region", { name: "Qué cambia tu texto respecto al último guardado" }).textContent).toContain("dos");
  fireEvent.click(next);
  await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(2));
  expect(await posted(requests, "/texts")).toEqual({ body: "mío", based_on: 2, note: "" });
});

it("asks before a link takes the reader away from unsaved writing", async () => {
  stubApi({ [`GET ${url}`]: [200, detail({ text: text(1, "uno") })] });
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  renderWithProviders(<PolicyView org={org("member")} policyId="p1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Editar" }));
  fireEvent.change(screen.getByLabelText("Texto de la política"), { target: { value: "otro" } });
  expect(fireEvent.click(screen.getByRole("link", { name: "Políticas" }))).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(1);
});

it("shows the text as text, whatever it contains", async () => {
  stubApi({ [`GET ${url}`]: [200, detail({ text: text(1, "<img src=x onerror=alert(1)> [clic](javascript:alert(1))") })] });
  const { container } = renderWithProviders(<PolicyView org={org("auditor")} policyId="p1" />);
  expect(await screen.findByText("<img src=x onerror=alert(1)> [clic](javascript:alert(1))")).toBeTruthy();
  expect(container.querySelector("img, a[href^='javascript']")).toBeNull();
});

it("keeps a retired policy readable, with its reason and no actions that change it", async () => {
  stubApi({ [`GET ${url}`]: [200, detail({ text: text(1, "uno"), retired: { reason: "Sustituida", retired_at: "2026-12-21T10:00:00Z" } })] });
  renderWithProviders(<PolicyView org={org("owner")} policyId="p1" />);
  expect(await screen.findByText(/Motivo: Sustituida/)).toBeTruthy();
  for (const name of ["Editar", "Aprobar", "Retirar la política"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

it("speaks English, and names a person who left without an address", async () => {
  stubApi({ [`GET ${url}`]: [200, detail({ text: text(1, "one"), approvals: [approval("1.0", 1)] })] });
  renderWithProviders(<PolicyView org={org("owner")} policyId="p1" />, "en");
  expect(await screen.findByText("Approved by Dirección on Dec 20, 2026. Recorded by someone no longer in the organization.")).toBeTruthy();
  expect(screen.getByText("The latest text is already approved.")).toBeTruthy();
});
