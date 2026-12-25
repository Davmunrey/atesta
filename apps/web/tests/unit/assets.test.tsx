// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AssetView } from "@/components/asset-view";
import { AssetsView } from "@/components/assets-view";
import type { Asset, AssetDetail, AssetInventory } from "@/lib/api/assets";
import { goTo } from "@/lib/navigation";
import type { Role } from "@/lib/permissions";
import { renderWithProviders, stubApi } from "./render";

vi.mock("@/lib/navigation", () => ({ goTo: vi.fn() }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const api = "/api/v1/orgs/primary";
const base = `${api}/assets`;
const org = (role: Role) => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const method = { asset_types: [{ key: "S", es: "Servicios", en: "Services" }, { key: "HW", es: "Equipos", en: "Hardware" }] };
const server: Asset = { id: "srv", version_id: "v2", name: "ERP server", asset_type: "HW", description: "", owner: "", location: "Madrid", criticality: "critical", ended_on: null, analyses: 1 };
const old: Asset = { ...server, id: "old", name: "Fax", criticality: null, ended_on: "2026-11-30", analyses: 0 };
const review: AssetInventory["reviews"][number] = { id: "r1", reviewer_name: "Ana", reviewed_on: "2026-12-01", note: "Two printers were missing", in_use: 4, unowned: 1, recorded_at: "2026-12-01T09:00:00Z" };
const version = (over: Partial<AssetDetail["versions"][number]>): AssetDetail["versions"][number] => ({ ...server, id: "v2", recorded_at: "2026-12-02T10:00:00Z", ...over });
const detail: AssetDetail = { ...server, versions: [version({}), version({ id: "v1", location: "", recorded_at: "2026-12-01T10:00:00Z" })], used_in: [{ id: "a1", title: "ERP 2026", accepted: true }] };

function list(inventory: Partial<AssetInventory>, role: Role = "member") {
  const found = { assets: [old, server], missing: 0, reviews: [], ...inventory };
  const requests = stubApi({ [`GET ${base}`]: [200, found], [`GET ${api}/risk-method`]: [200, method], [`POST ${base}`]: [201, { ...detail, id: "new" }],
    [`POST ${base}/bring-in`]: [201, found], [`POST ${base}/reviews`]: [201, found] });
  renderWithProviders(<AssetsView org={org(role)} />);
  return requests;
}
const sent = async (requests: Request[], verb = "POST") => { await waitFor(() => expect(requests.some((r) => r.method === verb)).toBe(true)); return requests.find((r) => r.method === verb)!; };
const type = (scope: Pick<typeof screen, "getByLabelText">, label: string, value: string) => fireEvent.change(scope.getByLabelText(label), { target: { value } });

it("lists the assets in use first and says which have no owner", async () => {
  list({});
  const table = within(await screen.findByRole("region", { name: "Asset list" }));
  expect(table.getAllByRole("link").map((l) => l.textContent)).toEqual(["ERP server", "Fax"]);
  expect(table.getAllByText("No owner")).toHaveLength(1); // nobody has to answer for one out of use
  expect(table.getByText("Out of use since 30 Nov 2026")).toBeTruthy();
  expect(await table.findAllByText("Hardware")).toHaveLength(2);
  expect(screen.getByText(/1 asset without an owner/)).toBeTruthy();
});

it("adds an asset and opens it", async () => {
  const requests = list({ assets: [] });
  expect(await screen.findByText("There are no assets yet.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "New asset" }));
  const form = within(screen.getByRole("dialog"));
  await form.findByRole("option", { name: "Hardware" });
  type(form, "Name", "Laptop"); type(form, "Type", "HW");
  fireEvent.click(form.getByRole("button", { name: "Add asset" }));
  expect(await (await sent(requests)).json()).toEqual({ name: "Laptop", asset_type: "HW", description: "", owner: "", location: "", criticality: null, ended_on: null });
  await waitFor(() => expect(goTo).toHaveBeenCalledWith("/app/asset?org=primary&id=new"));
});

it("brings in the assets of earlier analyses", async () => {
  const requests = list({ missing: 3 });
  expect(await screen.findByText("3 assets of your risk analyses are not here")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Bring them in" }));
  expect(new URL((await sent(requests)).url).pathname).toBe(`${base}/bring-in`);
});

it("records a review and shows the earlier ones", async () => {
  const requests = list({ reviews: [review] });
  expect(await screen.findByText(/Ana reviewed 4 assets, 1 without an owner\./)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Record a review" }));
  const form = within(screen.getByRole("dialog"));
  type(form, "Who reviewed it", "Luis"); type(form, "Date", "2026-12-10");
  fireEvent.click(form.getByRole("button", { name: "Record a review" }));
  expect(await (await sent(requests)).json()).toEqual({ reviewer_name: "Luis", reviewed_on: "2026-12-10", note: "" });
});

it("lets an auditor read the inventory and change nothing", async () => {
  list({ missing: 3, reviews: [review] }, "auditor");
  await screen.findByRole("region", { name: "Asset list" });
  expect(screen.queryByRole("button", { name: /New asset|Bring them in|Record a review/ })).toBeNull();
});

it("saves a change on the version the form was opened on, and shows what each one changed", async () => {
  const requests = stubApi({ [`GET ${base}/srv`]: [200, detail], [`GET ${api}/risk-method`]: [200, method], [`PUT ${base}/srv`]: [200, detail], [`GET ${api}/record-links/asset/srv`]: [404, {}] });
  renderWithProviders(<AssetView org={org("member")} assetId="srv" />);
  expect(await screen.findByText("Changed: Where it is")).toBeTruthy();
  expect(screen.getByRole("link", { name: "ERP 2026" }).getAttribute("href")).toBe("/app/risk-analysis?org=primary&id=a1");
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  type(screen, "Owner (optional)", "Systems");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await (await sent(requests, "PUT")).json()).toEqual({ name: "ERP server", asset_type: "HW", description: "", owner: "Systems", location: "Madrid", criticality: "critical", ended_on: null, version_id: "v2" });
});
