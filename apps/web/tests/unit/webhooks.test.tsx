// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { WebhooksPanel } from "@/components/webhooks-panel";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const base = "/api/v1/orgs/primary/webhooks";
const hook = (over: object = {}) => ({
  id: "w1", url: "https://hooks.example.com/in", description: "SIEM", events: ["incident.created", "scan.failed"], created_at: "2026-12-01T10:00:00Z",
  failing_since: null, paused_at: null, paused_reason: null, previous_secret_until: null, ...over,
});
const state = (endpoints: object[], enabled = true) => [200, { enabled, limit: 5, endpoints }] as [number, unknown];
const delivery = (over: object = {}) => ({
  id: "d1", event_id: "e1", event_type: "incident.created", occurred_at: "2026-12-02T10:00:00Z", status: "failed", attempts: 9,
  next_attempt_at: null, last_status_code: 500, last_error: "http_status", finished_at: "2026-12-04T10:00:00Z", ...over,
});
const until = (requests: Request[], method: string, end: string) =>
  vi.waitFor(() => { const found = requests.find((r) => r.method === method && r.url.endsWith(end)); if (!found) throw new Error(`no ${method} ${end}`); return found; });

it("shows nothing while webhooks are off", async () => {
  const requests = stubApi({ [`GET ${base}`]: state([], false) });
  const { container } = renderWithProviders(<WebhooksPanel orgId="primary" />);
  await until(requests, "GET", base);
  await new Promise((r) => setTimeout(r, 20));
  expect(container.textContent).toBe("");
});

it("adds an address with at least one notice and shows its secret once", async () => {
  const requests = stubApi({
    [`GET ${base}`]: [state([]), state([hook()])],
    [`POST ${base}`]: [201, { endpoint: hook(), secret: "whsec_c2VjcmV0" }],
  });
  renderWithProviders(<WebhooksPanel orgId="primary" />);
  fireEvent.click(await screen.findByRole("button", { name: "New webhook" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "SIEM" } });
  fireEvent.change(screen.getByLabelText("Receiver address"), { target: { value: "https://hooks.example.com/in" } });
  fireEvent.click(screen.getByRole("button", { name: "Add the address" }));
  expect(await screen.findByText("Choose at least one notification.")).toBeTruthy();
  expect(requests.some((r) => r.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("checkbox", { name: "A scan fails or is blocked" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "An incident is recorded" }));
  fireEvent.click(screen.getByRole("button", { name: "Add the address" }));
  fireEvent.click(screen.getByRole("button", { name: "Add the address" })); // a double click
  expect(await screen.findByDisplayValue("whsec_c2VjcmV0")).toBeTruthy();
  expect(requests.filter((r) => r.method === "POST")).toHaveLength(1);
  expect(await requests.find((r) => r.method === "POST")!.clone().json()).toEqual({ description: "SIEM", url: "https://hooks.example.com/in", events: ["incident.created", "scan.failed"] });
  expect(within(await screen.findByRole("table")).queryByText(/whsec_/)).toBeNull();
  const panel = screen.getByRole("dialog");
  fireEvent.click(panel); // the backdrop
  fireEvent(panel, new Event("cancel", { cancelable: true })); // Escape
  expect(screen.getByDisplayValue("whsec_c2VjcmV0")).toBeTruthy(); // shown once: only its button takes it away
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "New webhook" })); // and then another can be added
  expect(screen.queryByDisplayValue("whsec_c2VjcmV0")).toBeNull();
  expect(screen.getByRole("button", { name: "Add the address" })).toBeTruthy();
});

it("says why an address is paused and turns it back on", async () => {
  const requests = stubApi({
    [`GET ${base}`]: state([hook({ paused_at: "2026-12-03T10:00:00Z", paused_reason: "gone" })]),
    [`POST ${base}/w1/resume`]: [200, hook()],
  });
  renderWithProviders(<WebhooksPanel orgId="primary" />);
  expect(await screen.findByText("Paused")).toBeTruthy();
  expect(screen.getByText(/^Since 3 Dec 2026.*no longer exists \(410\)/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Send a test/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Turn on SIEM" }));
  await until(requests, "POST", "/w1/resume");
});

it("sends a test, then shows what happened to each notice and sends one again", async () => {
  const requests = stubApi({
    [`GET ${base}`]: state([hook()]),
    [`POST ${base}/w1/test`]: [202, delivery({ id: "d2", event_type: "webhook.test" })],
    [`GET ${base}/w1/deliveries`]: [200, [
      delivery({ id: "d2", event_type: "webhook.test", status: "pending", attempts: 1, last_status_code: null, last_error: "timeout", next_attempt_at: "2026-12-05T10:00:00Z", finished_at: null }),
      delivery(),
    ]],
    [`POST ${base}/w1/deliveries/d1/resend`]: [409, { detail: { code: "notifications.webhook_pending" } }],
  });
  renderWithProviders(<WebhooksPanel orgId="primary" />);
  await screen.findByRole("table");
  expect(requests.some((r) => r.url.endsWith("/deliveries"))).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Send a test to SIEM" }));
  const [test, failed] = (await screen.findAllByRole("listitem")).map((item) => item.textContent);
  expect(test).toMatch(/^PendingTest notification.*1 attempt · no response in 10 seconds · next attempt: 5 Dec 2026/);
  expect(failed).toMatch(/^FailedAn incident is recorded.*9 attempts · HTTP response 500/);
  expect(screen.getAllByRole("button", { name: /^Send again/ })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: /^Send again: An incident is recorded/ }));
  expect(await screen.findByText(/still pending/)).toBeTruthy();
});

it("removes an address only after confirming", async () => {
  const requests = stubApi({ [`GET ${base}`]: state([hook()]), [`DELETE ${base}/w1`]: [204, null] });
  renderWithProviders(<WebhooksPanel orgId="primary" />);
  fireEvent.click(await screen.findByRole("button", { name: "Remove SIEM" }));
  expect(requests.some((r) => r.method === "DELETE")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Remove the address" }));
  await until(requests, "DELETE", "/w1");
});

it("hides the form at the limit", async () => {
  stubApi({ [`GET ${base}`]: state(["1", "2", "3", "4", "5"].map((id) => hook({ id }))) });
  renderWithProviders(<WebhooksPanel orgId="primary" />);
  expect(await screen.findByText(/already has 5 addresses, the maximum/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add the address" })).toBeNull();
});
