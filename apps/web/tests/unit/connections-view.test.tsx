// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectionsView } from "@/components/connections-view";
import { isMicrosoftLogin } from "@/lib/api/connections";
import { renderWithProviders, stubApi } from "./render";

/** web-connections spec (#365, #366): the Microsoft 365 connections screen. */
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const membership = (role: "owner" | "admin" | "member") =>
  ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const base = "/api/v1/orgs/primary/connections";
const TENANT = "11111111-2222-4333-8444-555555555555";
const conn = (over: object) => ({
  id: "c1", provider: "m365", status: "pending_setup", display_name: "Contoso M365", allowlist_version: "m365-v1",
  created_at: "2026-11-20T10:00:00Z", verified_at: null, consented: false, tenant_id: null,
  google_subject_set: false, primary_domain: null, provider_name: "Microsoft 365", with_key: false, ...over,
});
const LOGIN = "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize?client_id=x";

it.each([
  ["pending_setup", false, "Waiting to connect", ["Connect Contoso M365 with Microsoft", "Disconnect Contoso M365"]],
  ["pending_setup", true, "Waiting to verify", ["Verify Contoso M365", "Connect Contoso M365 again", "Disconnect Contoso M365"]],
  ["incomplete", true, "Missing permissions", ["Verify Contoso M365", "Connect Contoso M365 again", "Disconnect Contoso M365"]],
  ["verifying", true, "Verifying", ["Disconnect Contoso M365"]],
  ["active", true, "Active", ["Scan now Contoso M365", "Disconnect Contoso M365"]],
] as const)("in %s (consented %s) an admin sees %s and its actions", async (status, consented, label, actions) => {
  stubApi({ [`GET ${base}`]: [200, [conn({ status, consented, tenant_id: consented ? TENANT : null })]] });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  const line = await screen.findByRole("row", { name: /Contoso M365/ });
  expect(within(line).getByText(label)).toBeTruthy();
  const named = within(line).getAllByRole("button").filter((b) => b.hasAttribute("aria-label"));
  expect(named.map((b) => b.getAttribute("aria-label"))).toEqual(actions);
  if (consented) expect(within(line).getByText(TENANT)).toBeTruthy();
});

it("shows members the state and no action", async () => {
  stubApi({ [`GET ${base}`]: [200, [conn({ status: "active", consented: true, tenant_id: TENANT, verified_at: "2026-11-22T09:30:00Z" })]] });
  renderWithProviders(<ConnectionsView org={membership("member")} />);
  const line = await screen.findByRole("row", { name: /Contoso M365/ });
  expect(within(line).getByText("Active")).toBeTruthy();
  expect(within(line).queryAllByRole("button")).toHaveLength(0); // no action
  expect(screen.getByText("Permissions you grant").tagName).toBe("SUMMARY"); // reading is for everyone
  expect(screen.queryByRole("button", { name: "Add" })).toBeNull();
});

it.each([
  ["active", "done"], ["verifying", "pending"], ["pending_setup", "pending"], ["incomplete", "missing"],
  ["over_privileged", "overdue"], ["revoked", "overdue"],
] as const)("draws the %s state with the shared severity (%s)", async (status, severity) => {
  stubApi({ [`GET ${base}`]: [200, [conn({ status, consented: true, tenant_id: TENANT })]] });
  renderWithProviders(<ConnectionsView org={membership("member")} />);
  const line = await screen.findByRole("row", { name: /Contoso M365/ });
  expect(line.querySelector(".badge")?.getAttribute("data-severity")).toBe(severity);
});

it("goes to Microsoft only when the API answers with Microsoft's sign-in URL", async () => {
  const navigate = vi.fn();
  stubApi({
    [`GET ${base}`]: [200, [conn({})]],
    [`POST ${base}/c1/m365/signin`]: [[200, { authorize_url: "https://evil.example/authorize" }], [200, { authorize_url: LOGIN }]],
  });
  renderWithProviders(<ConnectionsView org={membership("owner")} navigate={navigate} />);
  fireEvent.click(await screen.findByRole("button", { name: "Connect Contoso M365 with Microsoft" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(navigate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Connect Contoso M365 with Microsoft" }));
  await vi.waitFor(() => { expect(navigate).toHaveBeenCalledWith(LOGIN); });
});

it("accepts only https://login.microsoftonline.com as the sign-in origin", () => {
  expect(isMicrosoftLogin(LOGIN)).toBe(true);
  for (const url of ["http://login.microsoftonline.com/x", "https://login.microsoftonline.com.evil.example/x",
    "https://evil.example/?https://login.microsoftonline.com", "javascript:alert(1)", "/relative", ""]) {
    expect(isMicrosoftLogin(url), url).toBe(false);
  }
});

it("verifies a consented connection", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, [conn({ consented: true, tenant_id: TENANT })]], [200, [conn({ status: "verifying", consented: true, tenant_id: TENANT })]]],
    [`POST ${base}/c1/verify`]: [202, { id: "s1", status: "queued", trigger: "activation" }],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Verify Contoso M365" }));
  expect(await screen.findByText("Verifying")).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST").map((r) => new URL(r.url).pathname)).toEqual([`${base}/c1/verify`]);
});

it("asks before disconnecting, then disconnects", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, [conn({ status: "active", consented: true, tenant_id: TENANT })]], [200, []]],
    [`DELETE ${base}/c1`]: [200, conn({ status: "disconnected" })],
  });
  renderWithProviders(<ConnectionsView org={membership("owner")} />);
  const ask = await screen.findByRole("button", { name: "Disconnect Contoso M365" });
  expect(ask.className).toBe("dashboard-button"); // the members pattern (DESIGN.md, Buttons)
  fireEvent.click(ask);
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  expect(screen.getByText(/Disconnect Contoso M365\?/).closest(".confirm-row")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Cancel" }).className).toBe("dashboard-button");
  const confirm = screen.getByRole("button", { name: "Yes, disconnect" });
  expect(confirm.className).toBe("button-danger");
  fireEvent.click(confirm);
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "DELETE")) throw new Error("no DELETE"); });
});

it("lists exactly the read-only permissions the API expects, and what the last check found", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [200, [conn({ status: "over_privileged", consented: true, tenant_id: TENANT })]],
    [`GET ${base}/c1`]: [200, {
      ...conn({ status: "over_privileged", consented: true, tenant_id: TENANT }), google_client_id: null, google_verifier_client_id: null,
      expected_access: { permissions: ["AuditLog.Read.All", "User.Read.All"], scan_scopes: [], verifier_scopes: [] },
      last_verification: { missing: [], extra: ["User.ReadWrite.All"], limits: [] },
    }],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  const details = (await screen.findByText("Permissions you grant")).closest("details")!;
  expect(details.className).toContain("row-section"); // the shared disclosure (DESIGN.md)
  expect(details.open).toBe(false);
  expect(requests.some((r) => new URL(r.url).pathname === `${base}/c1`)).toBe(false); // fetched on open
  details.open = true;
  fireEvent(details, new Event("toggle"));
  expect(await screen.findByText("AuditLog.Read.All")).toBeTruthy();
  expect(screen.getByText("User.Read.All")).toBeTruthy();
  expect(screen.getByText(/2 Microsoft Graph permissions, all read-only/)).toBeTruthy();
  expect(screen.getByText("User.ReadWrite.All")).toBeTruthy();
});

it("adds a connection of the chosen service, named after it when the name is left empty", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, []], [200, [conn({})]]],
    [`POST ${base}`]: [201, conn({})],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  expect(await screen.findByText(/No connections yet/)).toBeTruthy();
  expect(screen.queryByText("Coming soon")).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Add a connection" }));
  fireEvent.click(screen.getByRole("button", { name: /^Microsoft 365/ }));
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "POST")) throw new Error("no POST"); });
  expect(await requests.find((r) => r.method === "POST")!.clone().json()).toEqual({ provider: "m365", display_name: "Microsoft 365" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); // closed once saved
  fireEvent.click(await screen.findByRole("button", { name: "Add a connection" }));
  fireEvent.click(screen.getByRole("button", { name: /^Google Workspace/ })); // the list again, not the last form
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  await vi.waitFor(() => { if (requests.filter((r) => r.method === "POST").length < 2) throw new Error("no second POST"); });
  expect(await requests.filter((r) => r.method === "POST")[1]!.clone().json()).toEqual({ provider: "google_workspace", display_name: "Google Workspace" });
});

it("after consent, marks the connection and names the next step", async () => {
  stubApi({ [`GET ${base}`]: [200, [conn({ consented: true, tenant_id: TENANT })]] });
  renderWithProviders(<ConnectionsView org={membership("admin")} focus="c1" />);
  expect(await screen.findByText("Permissions granted for Contoso M365. Verify the connection to start scanning.")).toBeTruthy();
  expect(screen.getByRole("row", { name: /Contoso M365/ }).getAttribute("aria-current")).toBe("true");
});

it("shows a returned error code's message, and the generic one for an unknown code", async () => {
  stubApi({ [`GET ${base}`]: [200, [conn({})]] });
  renderWithProviders(<ConnectionsView org={membership("admin")} focus="c1" error="connections.consent_denied" />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/consent/i);
  cleanup();
  stubApi({ [`GET ${base}`]: [200, [conn({})]] });
  renderWithProviders(<ConnectionsView org={membership("admin")} error="<img src=x onerror=alert(1)>" />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).not.toContain("<img");
  expect(alert.innerHTML).not.toContain("onerror");
});

it("reads in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [conn({ status: "active", consented: true, tenant_id: TENANT })]] });
  renderWithProviders(<ConnectionsView org={membership("owner")} />);
  expect(await screen.findByText("Active")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Scan now Contoso M365" })).toBeTruthy();
  expect(screen.getByText("Never")).toBeTruthy();
});

// Google Workspace (web-connections spec, issue 425).
const google = (over: object) => conn({ id: "g1", provider: "google_workspace", provider_name: "Google Workspace", display_name: "Contoso Workspace", allowlist_version: "google-v1", ...over });
const SCAN_SCOPES = ["https://www.googleapis.com/auth/admin.directory.customer.readonly", "https://www.googleapis.com/auth/admin.directory.user.readonly"];
const VERIFIER_SCOPES = ["https://www.googleapis.com/auth/admin.reports.audit.readonly"];
const googleDetail = (over: object, ids = true) => ({
  ...google(over), google_client_id: ids ? "111111111111111111111" : null, google_verifier_client_id: ids ? "222222222222222222222" : null,
  expected_access: { permissions: [], scan_scopes: SCAN_SCOPES, verifier_scopes: VERIFIER_SCOPES }, last_verification: null,
});

it.each([
  ["pending_provisioning", false, "Waiting for setup", ["Disconnect Contoso Workspace"]],
  ["pending_setup", false, "Waiting to connect", ["Disconnect Contoso Workspace"]],
  ["pending_setup", true, "Waiting to verify", ["Verify Contoso Workspace", "Disconnect Contoso Workspace"]],
  ["incomplete", true, "Missing permissions", ["Verify Contoso Workspace", "Disconnect Contoso Workspace"]],
  ["verifying", true, "Verifying", ["Disconnect Contoso Workspace"]],
  ["active", true, "Active", ["Scan now Contoso Workspace", "Disconnect Contoso Workspace"]],
] as const)("a Google connection in %s (super admin named %s) reads %s with its actions", async (status, named, label, actions) => {
  stubApi({
    [`GET ${base}`]: [200, [google({ status, google_subject_set: named, primary_domain: named ? "example.es" : null })]],
    [`GET ${base}/g1`]: [200, googleDetail({ status }, status !== "pending_provisioning")],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  const line = await screen.findByRole("row", { name: /Contoso Workspace/ });
  expect(within(line).getByText(label)).toBeTruthy();
  const named_ = within(line).getAllByRole("button").filter((b) => b.hasAttribute("aria-label"));
  expect(named_.map((b) => b.getAttribute("aria-label"))).toEqual(actions);
});

it("tells an admin where to authorize both clients, with exact scopes to copy", async () => {
  stubApi({
    [`GET ${base}`]: [200, [google({})]],
    [`GET ${base}/g1`]: [200, googleDetail({})],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  const details = (await screen.findByText("Access in Google Workspace")).closest("details")!;
  expect(details.open).toBe(true); // onboarding: the steps are the next thing to do
  expect(await screen.findByText("111111111111111111111")).toBeTruthy();
  expect(screen.getByText("222222222222222222222")).toBeTruthy();
  expect(screen.getByText(SCAN_SCOPES.join(","))).toBeTruthy(); // exactly, comma-separated
  expect(screen.getByText(VERIFIER_SCOPES.join(","))).toBeTruthy();
  expect(screen.getByText(/Manage Domain Wide Delegation/)).toBeTruthy();
  expect(within(screen.getByRole("row", { name: /Contoso Workspace/ })).getByText("No domain yet")).toBeTruthy();
  for (const name of ["Copy the client ID for reading", "Copy the scopes for reading",
    "Copy the client ID for checking permissions", "Copy the scopes for checking permissions"]) {
    expect(screen.getByRole("button", { name })).toBeTruthy();
  }
});

it("says Grulla is still preparing the accounts before provisioning", async () => {
  stubApi({
    [`GET ${base}`]: [200, [google({ status: "pending_provisioning" })]],
    [`GET ${base}/g1`]: [200, googleDetail({ status: "pending_provisioning" }, false)],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  expect(await screen.findByText(/Grulla is preparing your organization's read-only accounts/)).toBeTruthy();
  expect(screen.queryByText("111111111111111111111")).toBeNull();
  expect(screen.getByRole("textbox", { name: "Super admin email" })).toBeTruthy(); // can name it already
});

it("names the super admin, with the primary domain only for a secondary domain", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [[200, [google({})]], [200, [google({ google_subject_set: true, primary_domain: "example.es" })]]],
    [`GET ${base}/g1`]: [200, googleDetail({})],
    [`PUT ${base}/g1/google`]: [200, google({ google_subject_set: true, primary_domain: "example.es" })],
  });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  const email = await screen.findByRole("textbox", { name: "Super admin email" });
  expect(screen.queryByRole("textbox", { name: "Primary domain" })).toBeNull();
  expect(screen.getByText(/We recommend a super admin who already exists/)).toBeTruthy();
  fireEvent.change(email, { target: { value: "it@second.es" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "It is on a secondary domain" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Primary domain" }), { target: { value: "example.es" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await vi.waitFor(() => { if (!requests.some((r) => r.method === "PUT")) throw new Error("no PUT"); });
  expect(await requests.find((r) => r.method === "PUT")!.clone().json()).toEqual({ email: "it@second.es", primary_domain: "example.es" });
  expect(await screen.findByText("Super admin named (domain example.es).")).toBeTruthy();
  expect(screen.queryByText("it@second.es")).toBeNull(); // the email is never shown back
});

it("shows the primary domain until the customer id is pinned, and Google's wait while verifying", async () => {
  stubApi({
    [`GET ${base}`]: [200, [google({ status: "verifying", google_subject_set: true, primary_domain: "example.es" })]],
    [`GET ${base}/g1`]: [200, googleDetail({ status: "verifying" })],
  });
  renderWithProviders(<ConnectionsView org={membership("member")} />);
  const line = await screen.findByRole("row", { name: /Contoso Workspace/ });
  expect(within(line).getByText("example.es")).toBeTruthy();
  expect(within(line).getByText(/Google may take up to 24 hours/)).toBeTruthy();
  expect(screen.queryByRole("textbox", { name: "Super admin email" })).toBeNull(); // admins only
});

it("names the Google step when disconnecting", async () => {
  stubApi({ [`GET ${base}`]: [200, [google({ status: "active", tenant_id: "C0fixture1", google_subject_set: true, primary_domain: "example.es" })]] });
  renderWithProviders(<ConnectionsView org={membership("owner")} />);
  fireEvent.click(await screen.findByRole("button", { name: "Disconnect Contoso Workspace" }));
  expect(screen.getByText(/To remove the access too, delete Grulla's two entries in domain-wide delegation in the Google Admin console/)).toBeTruthy();
});

it("reads the Google steps in English", async () => {
  stubApi({ [`GET ${base}`]: [200, [google({})]], [`GET ${base}/g1`]: [200, googleDetail({})] });
  renderWithProviders(<ConnectionsView org={membership("admin")} />);
  expect(await screen.findByText("Access in Google Workspace")).toBeTruthy();
  expect(await screen.findByRole("textbox", { name: "Super admin email" })).toBeTruthy();
});
