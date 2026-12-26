// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AcceptInvite } from "@/components/accept-invite";
import { INVITE_KEY } from "@/lib/invite";
import { goTo } from "@/lib/navigation";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
const ME = { id: "u", email: "eva@example.com", email_verified: true, memberships: [] };
const TOKEN = "secret-token-value-1234567890";
const PREVIEW = "POST /api/v1/invitations/preview";
const OFFER = { organization_name: "Acme Demo", invited_by: "Ana Prueba", role: "auditor", access_expires_on: "2027-02-28" };

beforeEach(() => {
  sessionStorage.clear();
  window.history.replaceState(null, "", `/invite#token=${TOKEN}`);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.mocked(goTo).mockReset();
});

const LINK = "POST /api/v1/invitations/link";
const OUT = { "GET /api/v1/me": [401, { detail: { code: "auth.invalid_token" } }] as [number, unknown] };

it("a signed-out visitor reads who invites before signing in, and the token waits (issue 716)", async () => {
  const requests = stubApi({ ...OUT, [LINK]: [200, { ...OFFER, sent_to: "e***@example.com" }] });
  renderWithProviders(<AcceptInvite />);
  expect(await screen.findByRole("heading", { name: "Join Acme Demo" })).toBeTruthy();
  expect(screen.getByText(/The invitation was sent to e\*\*\*@example.com/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Sign in to accept" }).getAttribute("href")).toBe("/auth/login?return_to=%2Finvite");
  expect(await requests.find((r) => r.url.endsWith("/link"))!.json()).toEqual({ token: TOKEN });
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN);
  expect(window.location.hash).toBe("");
});

it("says that the organization asks for Microsoft or Google, before and after signing in (issue 846)", async () => {
  stubApi({ ...OUT, [LINK]: [200, { ...OFFER, sent_to: "e***@example.com", company_sign_in_only: true }] });
  renderWithProviders(<AcceptInvite />);
  expect(await screen.findByText("Acme Demo asks you to sign in with Microsoft or Google.")).toBeTruthy();
  cleanup();
  stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [403, { detail: { code: "identity.company_sign_in_required" } }] });
  renderWithProviders(<AcceptInvite />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/only lets in who signs in with Microsoft or Google/);
  expect(screen.getByRole("link", { name: "Sign out and choose another way" }).getAttribute("href")).toBe("/auth/logout");
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN); // the company account still needs it
});

it("a signed-out visitor with a spent link is told, and one the server failed can still sign in", async () => {
  stubApi({ ...OUT, [LINK]: [410, { detail: { code: "identity.invitation_invalid" } }] });
  renderWithProviders(<AcceptInvite />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/is not valid/);
  await vi.waitFor(() => expect(sessionStorage.getItem(INVITE_KEY)).toBeNull());
  cleanup();
  window.history.replaceState(null, "", `/invite#token=${TOKEN}`);
  stubApi({ ...OUT, [LINK]: [502, {}] });
  renderWithProviders(<AcceptInvite />);
  expect(await screen.findByRole("link", { name: "Sign in to accept" })).toBeTruthy();
});

it("saves the person's name before accepting, only when they gave one", async () => {
  const requests = stubApi({
    "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER], "PATCH /api/v1/me": [200, { display_name: "Eva" }],
    "POST /api/v1/invitations/accept": [200, { organization_id: "org-9", role: "member" }],
  });
  renderWithProviders(<AcceptInvite />);
  fireEvent.change(await screen.findByLabelText("Your name (optional)"), { target: { value: " Eva " } });
  fireEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalled());
  const writes = requests.filter((r) => r.method === "PATCH" || r.url.endsWith("/accept"));
  expect(writes.map((r) => r.method)).toEqual(["PATCH", "POST"]);
  expect(await writes[0]!.json()).toEqual({ display_name: "Eva" });
});

it("accepting posts the token in the body, then forgets it and opens the org", async () => {
  const requests = stubApi({
    "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER],
    "POST /api/v1/invitations/accept": [200, { organization_id: "org-9", role: "member" }],
  });
  renderWithProviders(<AcceptInvite />);
  fireEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/org?org=org-9"));
  const post = requests.find((r) => r.url.endsWith("/accept"))!;
  expect(new URL(post.url).search).toBe("");
  expect(await post.json()).toEqual({ token: TOKEN });
  expect(sessionStorage.getItem(INVITE_KEY)).toBeNull();
});

it("a wrong account keeps the token so another sign-in can use it", async () => {
  stubApi({
    "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER],
    "POST /api/v1/invitations/accept": [403, { detail: { code: "identity.email_mismatch" } }],
  });
  renderWithProviders(<AcceptInvite />);
  fireEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/a different email/);
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN);
});

it("too many requests keep the token: the same button works a few seconds later", async () => {
  stubApi({
    "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER],
    "POST /api/v1/invitations/accept": [429, { detail: { code: "request.too_many" } }],
  });
  renderWithProviders(<AcceptInvite />);
  fireEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Wait a few seconds/);
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN);
});

it("a dead invitation is forgotten", async () => {
  stubApi({
    "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER],
    "POST /api/v1/invitations/accept": [410, { detail: { code: "identity.invitation_invalid" } }],
  });
  renderWithProviders(<AcceptInvite />);
  fireEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
  await screen.findByRole("alert");
  expect(sessionStorage.getItem(INVITE_KEY)).toBeNull();
});

it("without a token it says so", async () => {
  window.history.replaceState(null, "", "/invite");
  stubApi({ "GET /api/v1/me": [200, ME] });
  renderWithProviders(<AcceptInvite />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/is not valid/);
});

it("says who invites, to what and until when before accepting (#622)", async () => {
  const requests = stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER] });
  renderWithProviders(<AcceptInvite />);
  expect(await screen.findByRole("heading", { name: "Join Acme Demo" })).toBeTruthy();
  expect(screen.getByText("Ana Prueba")).toBeTruthy();
  expect(screen.getByText("External auditor")).toBeTruthy();
  expect(screen.getByText(/ask about its measures/)).toBeTruthy();
  expect(screen.getByText("28 February 2027")).toBeTruthy();
  const read = requests.find((r) => r.url.endsWith("/preview"))!;
  expect(new URL(read.url).search).toBe("");
  expect(await read.json()).toEqual({ token: TOKEN });
});

it("offers nothing to accept when the invitation is not for this account, and keeps the token (#622)", async () => {
  stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [403, { detail: { code: "identity.email_mismatch" } }] });
  renderWithProviders(<AcceptInvite />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/a different email/);
  expect(screen.queryByRole("button", { name: "Accept invitation" })).toBeNull();
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN);
});

it("a failure of the server says nothing about the link: the person can try again (#622)", async () => {
  stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [[502, {}], [200, OFFER]] });
  renderWithProviders(<AcceptInvite />);
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "Accept invitation" })).toBeTruthy();
  expect(sessionStorage.getItem(INVITE_KEY)).toBe(TOKEN);
});

it("forgets an invitation that is spent before accepting (#622)", async () => {
  stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [410, { detail: { code: "identity.invitation_invalid" } }] });
  renderWithProviders(<AcceptInvite />);
  await screen.findByRole("alert");
  await vi.waitFor(() => expect(sessionStorage.getItem(INVITE_KEY)).toBeNull());
});

it("a cut or a failure of the server while accepting keeps the invitation (#775)", async () => {
  for (const answer of ["cut", 500] as const) {
    sessionStorage.clear();
    window.history.replaceState(null, "", `/invite#token=${TOKEN}`);
    const accept = "POST /api/v1/invitations/accept";
    stubApi({ "GET /api/v1/me": [200, ME], [PREVIEW]: [200, OFFER], [accept]: [500, { detail: { code: "server.error" } }] });
    if (answer === "cut") {
      const working = globalThis.fetch;
      vi.stubGlobal("fetch", (request: Request) => request.url.endsWith("/accept") ? Promise.reject(new TypeError("Failed to fetch")) : working(request));
    }
    renderWithProviders(<AcceptInvite />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept invitation" }));
    await screen.findByRole("alert");
    expect(sessionStorage.getItem(INVITE_KEY), String(answer)).toBe(TOKEN);
    cleanup();
  }
});
