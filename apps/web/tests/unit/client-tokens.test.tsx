// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ClientTokens } from "@/components/client-tokens";
import { saveFile } from "@/lib/download";
import type { Membership } from "@/lib/org";
vi.mock("@/lib/download", () => ({ saveFile: vi.fn() }));
import { renderWithProviders, stubApi } from "./render";

// One token for each client, made in one step (api-integrators spec, part D).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.mocked(saveFile).mockReset(); });
const client = (id: string, name = `Client ${id}`): Membership => ({ organization_id: id, organization_name: name, role: "admin", access_expires_on: null, closure_erase_after: null });
const path = (id: string) => `/api/v1/orgs/${id}/api-tokens`;
const secret = (id: string) => `grulla_${id.repeat(43)}`;
const made = (id: string) => ({ id: `t-${id}`, name: "Reports", prefix: "grulla_xxxxx", scopes: ["reports:read"], rate_limit_per_minute: 60, read_only: true, created_by_email: "ana@example.com",
  created_at: "2026-12-26T10:00:00Z", expires_at: "2027-03-26T10:00:00Z", last_used_at: null, revoked_at: null, stopped: false, token: secret(id) });
const forbidden: [number, unknown] = [403, { detail: { code: "identity.forbidden" } }];

function fill() {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Reports" } });
  fireEvent.click(screen.getByRole("checkbox", { name: /^Read reports/ }));
}
const list = () => (screen.getByLabelText("Tokens created") as HTMLTextAreaElement).value;

it("makes one token per client picked, and keeps the ones that failed ready to try again", async () => {
  const requests = stubApi({ [`POST ${path("a")}`]: [201, made("a")], [`POST ${path("b")}`]: [forbidden, [201, made("b")]] });
  renderWithProviders(<ClientTokens clients={["a", "b", "c"].map((id) => client(id))} />);
  fill();
  expect((screen.getByRole("button", { name: "Select at least one client" }) as HTMLButtonElement).disabled).toBe(true);
  for (const id of ["a", "b"]) fireEvent.click(screen.getByRole("checkbox", { name: `Client ${id}` }));
  fireEvent.click(screen.getByRole("button", { name: "Create 2 tokens, one per client" }));
  const failed = (await screen.findByText(/Could not create it for 1 client/)).closest<HTMLElement>("div")!;
  expect(within(failed).getByRole("listitem").textContent).toContain("Client b");
  expect(list()).toContain(secret("a"));
  expect(["a", "b", "c"].map((id) => (screen.getByRole("checkbox", { name: `Client ${id}` }) as HTMLInputElement).checked)).toEqual([false, true, false]);
  fireEvent.click(screen.getByRole("button", { name: "Create 1 token" }));
  await waitFor(() => expect(list()).toContain(secret("b")));
  expect(list()).toContain(secret("a")); // the first ones are not lost by trying again
  const posts = requests.filter((r) => r.method === "POST");
  expect(posts.map((r) => new URL(r.url).pathname)).toEqual([path("a"), path("b"), path("b")]);
  expect(await posts[0]!.json()).toEqual({ name: "Reports", expires_in_days: 90, scopes: ["reports:read"], rate_limit_per_minute: 60 });
});

it("sends one request per client for a double press", async () => {
  const requests = stubApi({ [`POST ${path("a")}`]: [201, made("a")] });
  renderWithProviders(<ClientTokens clients={[client("a")]} />);
  fill();
  fireEvent.click(screen.getByRole("button", { name: "Select all" }));
  const form = screen.getByLabelText("Name").closest("form")!;
  fireEvent.submit(form); fireEvent.submit(form);
  await screen.findByLabelText("Tokens created");
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
});

it("asks for a permission before it creates anything", async () => {
  const requests = stubApi({});
  renderWithProviders(<ClientTokens clients={[client("a")]} />);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Reports" } });
  fireEvent.click(screen.getByRole("button", { name: "Select all" }));
  fireEvent.click(screen.getByRole("button", { name: "Create 1 token" }));
  expect(await screen.findByText("Choose at least one permission.")).toBeTruthy();
  expect(requests).toEqual([]);
});

it("saves the list as a spreadsheet that runs no client's name as a formula, and asks before losing it", async () => {
  stubApi({ [`POST ${path("a")}`]: [201, made("a")] });
  const leaving = () => { const e = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; };
  renderWithProviders(<ClientTokens clients={[client("a", '=HYPERLINK("x"), S.L.')]} />);
  fill();
  expect(leaving()).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Select all" }));
  fireEvent.click(screen.getByRole("button", { name: "Create 1 token" }));
  await screen.findByLabelText("Tokens created");
  expect(document.activeElement).toBe(screen.getByLabelText("Tokens created")); // it is below the form
  expect(leaving()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Download the list" }));
  const [file, name] = vi.mocked(saveFile).mock.calls[0]!;
  expect(name).toMatch(/^api-tokens-\d{4}-\d\d-\d\d\.csv$/);
  const text = await new Promise<string>((done) => { const r = new FileReader(); r.onload = () => done(String(r.result)); r.readAsText(file); });
  expect(text.replace("\uFEFF", "").split("\r\n")).toEqual(["Organization,Organization ID,Name,Token,Expires on", `"'=HYPERLINK(""x""), S.L.",a,Reports,${secret("a")},2027-03-26`, ""]);
  expect(leaving()).toBe(false);
});

it("says that a token may exist when no answer came, instead of making a second one", async () => {
  stubApi({ [`POST ${path("a")}`]: [503, {}], [`POST ${path("b")}`]: [201, made("b")] });
  renderWithProviders(<ClientTokens clients={[client("a"), client("b")]} />);
  fill();
  fireEvent.click(screen.getByRole("button", { name: "Select all" }));
  fireEvent.click(screen.getByRole("button", { name: "Create 2 tokens, one per client" }));
  expect(await screen.findByText(/^No answer for 1 client: its token may have been created/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Integrations of Client a (new tab)" }).getAttribute("href")).toBe("/app/integrations?org=a");
  expect((screen.getByRole("checkbox", { name: "Client a" }) as HTMLInputElement).checked).toBe(false);
  expect(screen.queryByText(/Could not create it/)).toBeNull();
});

it("copies names that a spreadsheet reads as text, and stops when the page is left", async () => {
  const requests = stubApi({ [`POST ${path("a")}`]: [201, made("a")], [`POST ${path("b")}`]: [201, made("b")] });
  const page = renderWithProviders(<ClientTokens clients={[client("a", "=1+1\tx"), client("b")]} />);
  fill();
  fireEvent.click(screen.getByRole("checkbox", { name: /=1/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create 1 token" }));
  await screen.findByLabelText("Tokens created");
  expect(list()).toBe(`'=1+1 x\t${secret("a")}`);
  fireEvent.click(screen.getByRole("button", { name: "Select all" }));
  fireEvent.submit(screen.getByLabelText("Name").closest("form")!);
  page.unmount();
  await new Promise((done) => setTimeout(done, 50));
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(2); // the second round stopped at its first
});
