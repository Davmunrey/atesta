// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AuthGate } from "@/components/auth-gate";
import { MembersView } from "@/components/members-view";
import { goTo } from "@/lib/navigation";
import type { Role } from "@/lib/permissions";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ORG = "11111111-1111-1111-1111-111111111111";
const MEMBERS = [
  { user_id: "u-ana", email: "ana@example.com", display_name: "Ana", role: "owner" },
  { user_id: "u-bea", email: "bea@example.com", display_name: null, role: "admin" },
  { user_id: "u-cai", email: "cai@example.com", display_name: null, role: "member" },
];

function me(role: Role) {
  return {
    id: "u-ana", email: "ana@example.com", email_verified: true, locale: "es",
    memberships: [{ organization_id: ORG, organization_name: "Acme", role }],
  };
}

const PATH = `/api/v1/orgs/${ORG}/members`;

function show(role: Role, routes: Parameters<typeof stubApi>[0] = {}) {
  const requests = stubApi({ "GET /api/v1/me": [200, me(role)], [`GET ${PATH}`]: [200, MEMBERS], ...routes });
  renderWithProviders(
    <AuthGate>
      <MembersView org={me(role).memberships[0]!} />
    </AuthGate>,
  );
  return requests;
}

const row = async (email: string) => within((await screen.findByText(email)).closest("tr")!);

it("an owner changes a role", async () => {
  const requests = show("owner", { [`PATCH ${PATH}/u-cai`]: [200, { ...MEMBERS[2], role: "admin" }] });
  fireEvent.change((await row("cai@example.com")).getByRole("combobox"), { target: { value: "admin" } });
  await vi.waitFor(() => expect(requests.some((r) => r.method === "PATCH")).toBe(true));
  expect(await requests.find((r) => r.method === "PATCH")!.json()).toEqual({ role: "admin", access_expires_on: null });
});

const WORK = { measures: 2, tasks: 1, records: 0, risks: 0, objectives: 0, followups: 0 };

it("removing shows their open work and hands each kind to whoever is chosen (#715)", async () => {
  const requests = show("owner", { [`GET ${PATH}/u-cai/work`]: [200, WORK], [`POST ${PATH}/u-cai/departure`]: [204, null] });
  fireEvent.click((await row("cai@example.com")).getByRole("button", { name: "Quitar" }));
  const measures = await screen.findByLabelText("2 medidas");
  expect(within(measures).getAllByRole("option").map((o) => o.textContent)).toEqual(["Nadie, queda sin responsable", "Ana", "bea@example.com"]);
  fireEvent.change(measures, { target: { value: "u-bea" } });
  expect(screen.getByLabelText("1 tarea")).toBeTruthy();
  expect(screen.queryByLabelText(/riesgo/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Quitar de la organización" }));
  await vi.waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true));
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ hand_to: { measures: "u-bea", tasks: null } });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("someone without open work is removed after a plain confirmation", async () => {
  const none = Object.fromEntries(Object.keys(WORK).map((k) => [k, 0]));
  show("owner", { [`GET ${PATH}/u-cai/work`]: [200, none] });
  fireEvent.click((await row("cai@example.com")).getByRole("button", { name: "Quitar" }));
  expect(await screen.findByText("No tiene trabajo abierto a su nombre.")).toBeTruthy();
  expect(within(screen.getByRole("dialog")).queryAllByRole("combobox")).toHaveLength(0);
});

it("a contributor leaves on their own, told what happens to their work", async () => {
  const requests = show("member", { "GET /api/v1/me": [200, { ...me("member"), id: "u-cai" }], [`DELETE ${PATH}/u-cai`]: [204, null] });
  fireEvent.click((await row("cai@example.com")).getByRole("button", { name: "Salir de la organización" }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText(/queda sin responsable/)).toBeTruthy();
  fireEvent.click(panel.getByRole("button", { name: "Salir de la organización" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("/app"));
  expect(requests.some((r) => r.method === "DELETE")).toBe(true);
});

it("an admin cannot change roles and removes only members", async () => {
  show("admin");
  expect((await row("cai@example.com")).queryByRole("button", { name: "Quitar" })).not.toBeNull();
  expect((await row("bea@example.com")).queryByRole("button", { name: "Quitar" })).toBeNull();
  expect(screen.queryAllByRole("combobox")).toHaveLength(0);
});

it("a member only reads the list", async () => {
  show("member");
  await screen.findByText("cai@example.com");
  expect(screen.queryAllByRole("button", { name: "Quitar" })).toHaveLength(0);
  expect(screen.queryAllByRole("combobox")).toHaveLength(0);
});

it("the API's refusal is shown in Spanish", async () => {
  // Two owners in this list, but the other one has just left.
  show("owner", { [`GET ${PATH}`]: [200, MEMBERS.map((m) => m.user_id === "u-bea" ? { ...m, role: "owner" } : m)], [`DELETE ${PATH}/u-ana`]: [409, { detail: { code: "identity.last_owner" } }] });
  const ana = await row("ana@example.com");
  fireEvent.click(ana.getByRole("button", { name: "Salir de la organización" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Salir de la organización" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/al menos un propietario/);
});

it("does not offer the only owner to leave, and offers it with two (issue 663)", async () => {
  show("owner");
  expect((await row("ana@example.com")).queryByRole("button", { name: /Quitar|Salir/ })).toBeNull();
  expect((await row("cai@example.com")).getByRole("button", { name: "Quitar" })).toBeTruthy();
  cleanup();
  show("owner", { [`GET ${PATH}`]: [200, MEMBERS.map((m) => m.user_id === "u-bea" ? { ...m, role: "owner" } : m)] });
  expect((await row("ana@example.com")).getByRole("button", { name: "Salir de la organización" })).toBeTruthy();
});

it("tells apart two members with the same email by how they sign in", async () => {
  show("owner", { [`GET ${PATH}`]: [200, [MEMBERS[0], { ...MEMBERS[2], sign_in: "email" }, { ...MEMBERS[2], user_id: "u-cai-2", sign_in: "google" }]] });
  const [plain, google] = (await screen.findAllByText("cai@example.com")).map((e) => within(e.closest("tr")!));
  expect(plain!.queryByText("con Google")).toBeNull();
  fireEvent.click(google!.getByRole("button", { name: "Quitar" }));
  expect(screen.getByRole("dialog", { name: "Quitar a cai@example.com (con Google)" })).toBeTruthy();
});
