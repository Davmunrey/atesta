// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RecordLinkPanels } from "@/components/record-links";
import type { LinkedKind, LinkedRecord, RecordLinks, StoppedService } from "@/lib/api/record-links";
import type { Role } from "@/lib/permissions";
import { actions, renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const base = "/api/v1/orgs/primary/record-links";
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const cloud: LinkedRecord = { kind: "supplier", id: "s1", name: "Example Cloud", ended: false };
const server: LinkedRecord = { kind: "asset", id: "a1", name: "ERP server", ended: true };
const outage: LinkedRecord = { kind: "incident", id: "i1", name: "Mail outage", ended: true };
const shop: StoppedService = { id: "c1", name: "Shop", tolerated_minutes: 1440, rto_minutes: 480, approved: true, last_test: "worked", through: ["ERP server", "Portal"] };

function show(kind: LinkedKind, found: Partial<RecordLinks>, role: Role = "member") {
  const requests = stubApi({ [`GET ${base}/${kind}/x`]: [200, { links: [], linked_from: [], choices: [], stops: [], ...found }], [`POST ${base}`]: [201, {}] });
  renderWithProviders(<RecordLinkPanels org={org(role)} kind={kind} id="x" />);
  return requests;
}
const sent = async (requests: Request[]) => { await waitFor(() => expect(requests.some((r) => r.method === "POST")).toBe(true)); return requests.find((r) => r.method === "POST")!.json(); };

it("says what stops if a supplier fails, through what, and whether its plan holds", async () => {
  show("supplier", { stops: [{ ...shop, id: "c2", name: "Support", tolerated_minutes: 240, rto_minutes: 60, approved: false, last_test: null, through: [] }, shop,
    { ...shop, id: "c3", name: "Payroll", last_test: null }, { ...shop, id: "c4", name: "Web", last_test: "failed" }], linked_from: [outage] });
  await screen.findByRole("link", { name: "Shop" });
  const list = within(screen.getByRole("region", { name: "What stops if this supplier fails" }));
  expect(list.getAllByRole("link").map((l) => l.textContent)).toEqual(["Support", "Shop", "Payroll", "Web"]);
  expect(list.getByText("It tolerates 4 hours without service. Its plan recovers it in 1 hour.")).toBeTruthy();
  expect(list.getAllByText("Through ERP server and Portal")).toHaveLength(3);
  for (const state of ["Plan not approved", "The last test worked", "Plan not tested", "The last test failed"]) expect(list.getByText(state)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Mail outage" }).getAttribute("href")).toBe("/app/incident?org=primary&id=i1");
  expect(actions()).toHaveLength(0); // a supplier is named by others
});

it("says where to link when nothing depends on the supplier", async () => {
  show("supplier", {});
  expect(await screen.findByText(/No service is linked to this supplier/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "See the services" }).getAttribute("href")).toBe("/app/continuity?org=primary");
  expect(screen.queryByRole("heading", { name: "Named by" })).toBeNull();
});

it("links a record chosen from those there are, by kind", async () => {
  const requests = show("continuity", { choices: [{ ...server, ended: false }, cloud] });
  fireEvent.click(await screen.findByRole("button", { name: "Link a record" }));
  const form = within(screen.getByRole("dialog"));
  expect(form.getAllByRole("group").map((g) => g.getAttribute("label"))).toEqual(["Suppliers", "Assets"]);
  fireEvent.change(form.getByLabelText("Record"), { target: { value: "asset:a1" } });
  fireEvent.click(form.getByRole("button", { name: "Link" }));
  expect(await sent(requests)).toEqual({ from_kind: "continuity", from_id: "x", to_kind: "asset", to_id: "a1", linked: true });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("points to the registers when there is nothing to link", async () => {
  show("asset", {});
  fireEvent.click(await screen.findByRole("button", { name: "Link a record" }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText("There are no other suppliers or assets to link. Record it first.")).toBeTruthy();
  expect(panel.getByRole("link", { name: "Suppliers" }).getAttribute("href")).toBe("/app/suppliers?org=primary");
});

it("takes a link away, also from what is no longer in use", async () => {
  const requests = show("incident", { links: [server] });
  expect(await screen.findByText(/no longer in use/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Unlink ERP server" }));
  expect(await sent(requests)).toEqual({ from_kind: "incident", from_id: "x", to_kind: "asset", to_id: "a1", linked: false });
});

it("lets an auditor read and change nothing", async () => {
  show("incident", { links: [cloud], stops: [shop] }, "auditor");
  expect(await screen.findByRole("link", { name: "Example Cloud" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Shop" })).toBeTruthy();
  expect(actions()).toHaveLength(0);
});

it("shows a risk its incidents, and nothing when it has none", async () => {
  show("risk", { linked_from: [outage] });
  expect(await screen.findByRole("heading", { name: "Incidents about this risk" })).toBeTruthy();
  expect(screen.getByText(/closed/)).toBeTruthy();
  cleanup();
  const requests = show("risk", {});
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(screen.queryByRole("heading")).toBeNull();
});
