// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ChatConnect } from "@/components/chat-connect";
import { ChatChannels, ChatMine } from "@/components/chat-panel";
import { keepChatLink, readChatReturn, rememberSlackOrg } from "@/lib/chat-return";
import type { Membership } from "@/lib/org";
import { renderWithProviders, stubApi } from "./render";

const goTo = vi.hoisted(() => vi.fn());
vi.mock("@/lib/navigation", () => ({ goTo }));

const base = "/api/v1/orgs/primary/chat";
const member = (role: Membership["role"], id = "primary", name = "Primaria"): Membership =>
  ({ organization_id: id, organization_name: name, role }) as Membership;
const channel = (over: object = {}) => ({
  id: "c1", platform: "slack", scope: "channel", workspace_name: "Empresa Demo", label: "#cumplimiento",
  kinds: ["due_digest", "incident_clock"], created_at: "2026-12-01T10:00:00Z", paused_at: null, ...over,
});
const chat = (over: object = {}) => [200, { slack: true, teams: true, teams_install_url: null, limit: 5, channels: [], mine: [], ...over }] as [number, unknown];
const sent = (requests: Request[], method: string, end: string) =>
  vi.waitFor(() => { const found = requests.find((r) => r.method === method && r.url.endsWith(end)); if (!found) throw new Error(`no ${method} ${end}`); return found; });

beforeEach(() => { window.sessionStorage.clear(); window.history.replaceState(null, "", "/app/chat"); goTo.mockReset(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

// --- channels -----------------------------------------------------------------------------

it("shows nothing while neither platform is available", async () => {
  const requests = stubApi({ [`GET ${base}`]: chat({ slack: false, teams: false }) });
  const { container } = renderWithProviders(<ChatChannels orgId="primary" />);
  await sent(requests, "GET", base);
  await new Promise((r) => setTimeout(r, 20));
  expect(container.textContent).toBe("");
});

it("goes to Slack to choose the channel and remembers for which organization", async () => {
  const url = "https://slack.com/oauth/v2/authorize?state=s";
  stubApi({ [`GET ${base}`]: chat(), [`POST ${base}/slack/authorize`]: [200, { url }] });
  renderWithProviders(<ChatChannels orgId="primary" />);
  fireEvent.click(await screen.findByRole("button", { name: "Add to Slack" }));
  await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith(url));
  window.history.replaceState(null, "", "/app/chat?code=c&state=s");
  expect(readChatReturn()).toEqual({ from: "slack", orgId: "primary", code: "c", state: "s" });
});

it("offers only the platform that is available, and none at the limit", async () => {
  stubApi({ [`GET ${base}`]: chat({ slack: false, teams_install_url: "https://teams.example/app" }) });
  renderWithProviders(<ChatChannels orgId="primary" />);
  expect((await screen.findByRole("link", { name: "add the Grulla app" })).getAttribute("href")).toBe("https://teams.example/app");
  expect(screen.queryByRole("button", { name: "Add to Slack" })).toBeNull();
  cleanup();
  stubApi({ [`GET ${base}`]: chat({ limit: 1, channels: [channel()] }) });
  renderWithProviders(<ChatChannels orgId="primary" />);
  expect(await screen.findByText(/already has 1 channel, the maximum/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add to Slack" })).toBeNull();
});

it("changes what a channel is told, one choice at a time", async () => {
  const requests = stubApi({ [`GET ${base}`]: chat({ channels: [channel()] }), [`PUT ${base}/c1`]: [200, channel({ kinds: ["due_digest"] })] });
  renderWithProviders(<ChatChannels orgId="primary" />);
  const kinds = within(await screen.findByRole("group", { name: "Notifications for #cumplimiento" }));
  expect(kinds.getAllByRole("checkbox")).toHaveLength(3); // assignments never go to a channel
  fireEvent.click(kinds.getByRole("checkbox", { name: "Incident deadlines" }));
  expect(await (await sent(requests, "PUT", "/c1")).clone().json()).toEqual({ kinds: ["due_digest"] });
});

it("sends a test and shows who has seen each message", async () => {
  stubApi({
    [`GET ${base}`]: chat({ channels: [channel()] }), [`POST ${base}/c1/test`]: [202, channel()],
    [`GET ${base}/c1/deliveries`]: [200, [
      { id: "d3", kind: "test", created_at: "2026-12-03T08:00:00Z", status: "sent", acknowledged_by: [] },
      { id: "d2", kind: "incident_clock", created_at: "2026-12-02T08:00:00Z", status: "sent", acknowledged_by: ["ana@x.es", "luis@x.es"] },
      { id: "d1", kind: "due_digest", created_at: "2026-12-01T08:00:00Z", status: "sent", acknowledged_by: [] },
    ]],
  });
  renderWithProviders(<ChatChannels orgId="primary" />);
  fireEvent.click(await screen.findByRole("button", { name: "Send a test to #cumplimiento" }));
  const items = (await screen.findAllByRole("listitem")).map((i) => i.textContent);
  expect(items[0]).toMatch(/^SentTest message/);
  expect(items[0]).not.toContain("Nobody");
  expect(items[1]).toContain("Seen by: ana@x.es and luis@x.es");
  expect(items[2]).toContain("Nobody has selected “Got it”.");
});

it("says that a channel is paused, and removes it only after confirming", async () => {
  const requests = stubApi({ [`GET ${base}`]: chat({ channels: [channel({ paused_at: "2026-12-03T10:00:00Z" })] }), [`DELETE ${base}/c1`]: [204, null] });
  renderWithProviders(<ChatChannels orgId="primary" />);
  expect(await screen.findByText(/^Since 3 Dec 2026, Grulla has not been able to post there/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove #cumplimiento" }));
  expect(screen.getByText(/To take the app away, uninstall it in Slack or Teams/)).toBeTruthy();
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Yes, remove" }));
  await sent(requests, "DELETE", "/c1");
});

// --- a person's own -------------------------------------------------------------------------

it("explains how to link an account, and what «Enterado» is not", async () => {
  stubApi({ [`GET ${base}`]: chat({ channels: [channel()] }) });
  renderWithProviders(<ChatMine org={member("member")} />);
  expect(await screen.findByText(/You have no linked account/)).toBeTruthy();
  expect(screen.getByText(/Assessing, approving and signing are done in Grulla/)).toBeTruthy();
});

it("offers incident clocks only to those who receive them", async () => {
  const mine = channel({ id: "p1", scope: "person", label: "Ana Pérez", kinds: ["due_digest", "assignment"] });
  stubApi({ [`GET ${base}`]: chat({ mine: [mine] }) });
  renderWithProviders(<ChatMine org={member("member")} />);
  expect((await screen.findAllByRole("checkbox")).map((b) => (b as HTMLInputElement).labels![0]!.textContent)).toEqual(["Coming due", "Measures assigned to you"]);
  cleanup();
  renderWithProviders(<ChatMine org={member("admin")} />);
  expect(await screen.findAllByRole("checkbox")).toHaveLength(3);
});

// --- coming back from a platform ----------------------------------------------------------------

it("keeps a link through sign-in and out of the address bar", () => {
  window.history.replaceState(null, "", "/app/chat#link=sealed");
  expect(keepChatLink()).toBe("sealed");
  expect(window.location.hash).toBe("");
  expect(readChatReturn()).toEqual({ from: "link", link: "sealed" });
  window.history.replaceState(null, "", "/app/org#link=other");
  expect(keepChatLink()).toBeNull(); // only on its own page
});

it("connects a channel only after confirming, to an organization the person manages", async () => {
  window.history.replaceState(null, "", "/app/chat#link=sealed");
  const requests = stubApi({
    "POST /api/v1/chat/link": [200, { platform: "teams", scope: "channel", workspace_name: "Example team", label: "Compliance", organization_id: null }],
    [`POST /api/v1/orgs/second/chat/links`]: [201, channel({ platform: "teams", label: "Compliance", workspace_name: "Example team" })],
  });
  renderWithProviders(<ChatConnect memberships={[member("owner"), member("admin", "second", "Segunda"), member("member", "third", "Tercera")]} />);
  const org = await screen.findByLabelText("Organization");
  expect(within(org).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose one", "Primaria", "Segunda"]);
  expect(requests).toHaveLength(1);
  fireEvent.change(org, { target: { value: "second" } });
  fireEvent.click(screen.getByRole("button", { name: "Connect the channel" }));
  expect(await screen.findByText(/Grulla can now post in Compliance/)).toBeTruthy();
  expect(await requests[1]!.clone().json()).toEqual({ link: "sealed" });
  expect(readChatReturn()).toEqual({ from: "nowhere" });
});

it("links an account to the organization of the message it came from", async () => {
  window.history.replaceState(null, "", "/app/chat#link=sealed");
  stubApi({ "POST /api/v1/chat/link": [200, { platform: "slack", scope: "person", workspace_name: "empresa", label: "ana", organization_id: "second" }] });
  renderWithProviders(<ChatConnect memberships={[member("owner"), member("member", "second", "Segunda")]} />);
  expect(await screen.findByText("Organization: Segunda")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Link my account" })).toBeTruthy();
  cleanup();
  renderWithProviders(<ChatConnect memberships={[member("owner"), member("auditor", "second", "Segunda")]} />);
  expect(await screen.findByText(/does not receive notifications from that organization/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("finishes adding Slack once and says so, or why it could not", async () => {
  rememberSlackOrg("primary");
  window.history.replaceState(null, "", "/app/chat?code=c&state=s");
  const requests = stubApi({ [`POST ${base}/slack`]: [201, channel()] });
  renderWithProviders(<ChatConnect memberships={[member("owner")]} />);
  expect(await screen.findByText(/Grulla can now post in #cumplimiento/)).toBeTruthy();
  expect(requests).toHaveLength(1);
  expect(window.location.search).toBe("");
  cleanup();
  rememberSlackOrg("primary");
  window.history.replaceState(null, "", "/app/chat?error=access_denied&state=s");
  renderWithProviders(<ChatConnect memberships={[member("owner")]} />);
  expect(await screen.findByText(/You cancelled in Slack and nothing has changed/)).toBeTruthy();
  cleanup();
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/app/chat");
  renderWithProviders(<ChatConnect memberships={[member("owner")]} />);
  expect(await screen.findByText("There is nothing to connect")).toBeTruthy();
});
