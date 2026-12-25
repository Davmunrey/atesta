// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PublicTrust } from "@/components/trust-page";
import { TrustView } from "@/components/trust-view";
import type { PublicTrustPage, TrustPage } from "@/lib/api/trust-page";
import { renderWithProviders, stubApi } from "./render";

let address: string | null = "abc";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(address ? { id: address } : {}) }));

// The public trust page (trust-page spec).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); address = "abc"; });

const url = "/api/v1/orgs/primary/trust-page";
const org = (role: "owner" | "admin" | "member" | "auditor") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const empty: PublicTrustPage = { organization_name: "Synthetic Team", intro: "", contact_email: "", updated_on: "2026-12-25T10:00:00Z", frameworks: [], certificates: [], policies: [], controls: [] };
const shown: PublicTrustPage = { ...empty, intro: "<img src=x onerror=alert(1)> **safe**", contact_email: "security@example.com", frameworks: [{ name: "Framework A", status: "released" }],
  certificates: [{ title: "Certificate X", issuer: "Body Y", valid_until: "2027-06-01", url: "https://body.example/x" }],
  policies: [{ title: "Access policy", approved_on: "2026-10-01" }], controls: [{ title_es: "Copias", title_en: "Backups" }] };
const nothing = { intro: "", contact_email: "", frameworks: [], certificates: [], policies: [], controls: [] };
const editor = (over: Partial<TrustPage> = {}): TrustPage => ({ version: 0, published: false, can_publish: true, address: null, picked: nothing, left_out: [], preview: empty,
  frameworks: [{ key: "fw", name: "Framework A", status: "released" }], policies: [{ id: "p1", title: "Access policy", approved_on: "2026-10-01" }], controls: [{ key: "ctl.a", title_es: "Copias", title_en: "Backups" }], ...over });
/** What a person does when they come back to the tab: the page is asked for again. */
async function reload(requests: Request[]) {
  const before = requests.length;
  fireEvent(window, new Event("visibilitychange"));
  await waitFor(() => expect(requests.length).toBeGreaterThan(before));
  await waitFor(() => expect(document.querySelector("[aria-busy=true]")).toBeNull());
}
const show = (ui: React.ReactNode) => renderWithProviders(ui);

it("shows in public what was picked, as text, and says what it is not", async () => {
  stubApi({ "GET /api/v1/trust/abc": [200, shown] });
  const { container } = show(<PublicTrust />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Synthetic Team");
  expect(screen.getByText(shown.intro)).toBeTruthy();
  expect(container.querySelector("img")).toBeNull();
  for (const text of ["Framework A", "Certificate X", "Access policy", "Backups"]) expect(screen.getByText(text)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Check at body.example" }).getAttribute("rel")).toContain("noreferrer");
  expect(screen.getByText(/It is not a certification or an audit\./)).toBeTruthy();
  expect(screen.getByText("Stated by the organization. Confirm them with the issuer.")).toBeTruthy();
});

it("says which framework is not validated yet, to the reader and to who picks it", async () => {
  stubApi({ "GET /api/v1/trust/abc": [200, { ...shown, frameworks: [{ name: "Framework A", status: "released" }, { name: "Framework B", status: "draft" }] }] });
  show(<PublicTrust />);
  const [a, b] = await screen.findAllByText(/^Framework [AB]/, { selector: "li" });
  expect(a?.textContent).toBe("Framework A");
  expect(b?.textContent).toContain("Grulla has not validated its content for this framework yet");
});

it("leaves out the sections with nothing to show", async () => {
  stubApi({ "GET /api/v1/trust/abc": [200, empty] });
  show(<PublicTrust />);
  await screen.findByRole("heading", { level: 1 });
  expect(screen.queryAllByRole("heading", { level: 2 })).toHaveLength(0);
});

it("explains an address that shows nothing", async () => {
  stubApi({ "GET /api/v1/trust/abc": [404, { detail: { code: "compliance.trust_page_not_found" } }] });
  show(<PublicTrust />);
  expect((await screen.findByRole("alert")).textContent).toContain("no longer published");
  cleanup();
  address = null;
  show(<PublicTrust />);
  expect(screen.getByRole("alert").textContent).toContain("incomplete");
});

it("picks nothing beforehand, saves what the admin picks and only then lets it be published", async () => {
  const picked = { ...nothing, intro: "Hello", controls: ["ctl.a"], certificates: [{ title: "Certificate X", issuer: "Body Y", valid_until: "2027-06-01", url: null }] };
  const saved = editor({ version: 1, address: "https://app.example.test/trust?id=abc", picked, preview: shown });
  const requests = stubApi({ [`GET ${url}`]: [200, editor()], [`PUT ${url}`]: [200, saved], [`POST ${url}/publish`]: [200, { ...saved, published: true }] });
  show(<TrustView org={org("admin")} />);
  const form = within(await screen.findByRole("form", { name: "What it shows" }));
  expect(form.getAllByRole<HTMLInputElement>("checkbox").every((x) => !x.checked)).toBe(true);
  expect(screen.queryByRole("button", { name: "Publish" })).toBeNull(); // nothing saved yet
  fireEvent.change(form.getByLabelText("Introduction"), { target: { value: "Hello" } });
  fireEvent.click(form.getByLabelText("Backups"));
  fireEvent.click(form.getByRole("button", { name: "Add a certificate" }));
  const one = within(form.getByRole("group", { name: "Certificate 1" }));
  fireEvent.change(one.getByLabelText("Certificate"), { target: { value: "Certificate X" } });
  fireEvent.change(one.getByLabelText("Issued by"), { target: { value: "Body Y" } });
  fireEvent.change(one.getByLabelText("Valid until"), { target: { value: "2027-06-01" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  const publish = await screen.findByRole<HTMLButtonElement>("button", { name: "Publish" });
  expect(publish.disabled).toBe(false);
  expect(await requests.find((r) => r.method === "PUT")!.json()).toEqual({ ...picked, version: 0 });
  fireEvent.change(screen.getByLabelText("Introduction"), { target: { value: "Hello again" } });
  expect(publish.disabled).toBe(true); // what is published is what was saved and seen
  expect(screen.getByText("Save your changes first.")).toBeTruthy();
  cleanup();
  stubApi({ [`GET ${url}`]: [200, saved], [`POST ${url}/publish`]: [200, { ...saved, published: true }] });
  show(<TrustView org={org("admin")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Publish" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Publish the page" }));
  expect(await screen.findByRole("link", { name: "https://app.example.test/trust?id=abc" })).toBeTruthy();
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("button", { name: "Save and update the public page" })).toBeTruthy();
});

it("lets a trial prepare the page and says when it can be published", async () => {
  stubApi({ [`GET ${url}`]: [200, editor({ version: 1, can_publish: false, address: "https://app.example.test/trust?id=abc" })] });
  show(<TrustView org={org("owner")} />);
  expect(await screen.findByText(/You can publish it once your organization has a plan/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Publish|New address/ })).toBeNull();
});

it("says what was left out and why, and lets it be taken away", async () => {
  const page = editor({ version: 3, published: true, address: "https://app.example.test/trust?id=abc", picked: { ...nothing, controls: ["ctl.b"] },
    left_out: [{ kind: "control", key: "ctl.b", reason: "not_supported", title_es: "Accesos", title_en: "Access" }] });
  const requests = stubApi({ [`GET ${url}`]: [200, page], [`PUT ${url}`]: [409, { detail: { code: "compliance.trust_page_changed" } }] });
  show(<TrustView org={org("owner")} />);
  expect(await screen.findByText("Access: your records do not support it today")).toBeTruthy();
  const box = screen.getByLabelText<HTMLInputElement>("Access (your records do not support it today)");
  expect(box.checked).toBe(true);
  fireEvent.click(box);
  fireEvent.click(screen.getByRole("button", { name: "Save and update the public page" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Someone else changed this page");
  expect((await requests.find((r) => r.method === "PUT")!.json()).controls).toEqual([]);
  expect(box.checked).toBe(false); // what was typed is still there
});

it("keeps what is being typed when somebody else saves, and says so on saving", async () => {
  const requests = stubApi({ [`GET ${url}`]: [[200, editor({ version: 1 })], [200, editor({ version: 2, picked: { ...nothing, intro: "Theirs" } })]],
    [`PUT ${url}`]: [409, { detail: { code: "compliance.trust_page_changed" } }] });
  show(<TrustView org={org("admin")} />);
  const intro = await screen.findByLabelText<HTMLTextAreaElement>("Introduction");
  fireEvent.change(intro, { target: { value: "Mine" } });
  await reload(requests);
  expect(intro.value).toBe("Mine");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Someone else changed this page");
  expect((await requests.find((r) => r.method === "PUT")!.json()).version).toBe(1);
});

it("shows what somebody else saved when nothing is being typed", async () => {
  const requests = stubApi({ [`GET ${url}`]: [[200, editor({ version: 1 })], [200, editor({ version: 2, picked: { ...nothing, intro: "Theirs" } })]] });
  show(<TrustView org={org("admin")} />);
  const intro = await screen.findByLabelText<HTMLTextAreaElement>("Introduction");
  await reload(requests);
  await waitFor(() => expect(intro.value).toBe("Theirs"));
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Publish" }).disabled).toBe(false);
});

it("keeps what is typed while a save is on its way", async () => {
  stubApi({ [`GET ${url}`]: [200, editor()], [`PUT ${url}`]: [200, editor({ version: 1, picked: { ...nothing, intro: "One" } })] });
  show(<TrustView org={org("admin")} />);
  const intro = await screen.findByLabelText<HTMLTextAreaElement>("Introduction");
  fireEvent.change(intro, { target: { value: "One" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.change(intro, { target: { value: "One and two" } });
  expect((await screen.findByRole<HTMLButtonElement>("button", { name: "Publish" })).disabled).toBe(true);
  expect(intro.value).toBe("One and two");
});

it("lets a member read it and an auditor not even ask", async () => {
  stubApi({ [`GET ${url}`]: [200, editor({ version: 1, address: "https://app.example.test/trust?id=abc" })] });
  show(<TrustView org={org("member")} />);
  expect(await screen.findByRole("heading", { name: "Preview" })).toBeTruthy();
  expect(screen.queryByRole("form")).toBeNull();
  expect(screen.queryByRole("button", { name: /Publish|Withdraw|New address/ })).toBeNull();
  cleanup();
  const requests = stubApi({});
  show(<TrustView org={org("auditor")} />);
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(requests).toHaveLength(0);
});
