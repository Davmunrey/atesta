// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ControlEvidence } from "@/components/control-evidence";
import { renderWithProviders, stubApi } from "./render";

const path = "/api/v1/orgs/primary/controls/ctl.paper/evidence";
const proof = { id: "proof-1", kind: "attestation", title: "Acta sintética", statement: "<b>Texto literal</b>", reference_url: "https://example.test/policy", created_by: null, created_at: "2026-11-14T12:00:00Z", collected_at: "2026-11-14T12:00:00Z" };
const members = { "GET /api/v1/orgs/primary/members": [200, []] as [number, unknown] };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const render = (canRecord = true) => renderWithProviders(<ControlEvidence orgId="primary" controlKey="ctl.paper" canRecord={canRecord} />);
const open = () => fireEvent.click(screen.getByRole("button", { name: "View evidence" }));

it("loads only on demand, with an explicit empty state", async () => {
  const calls = stubApi({ ...members, [`GET ${path}`]: [200, { total: 0, items: [] }] });
  render();
  expect(calls).toHaveLength(0);
  open();
  expect(await screen.findByText("There is no evidence for this control yet.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Record evidence" })).toBeTruthy();
});

it("lets an auditor read the evidence, with no way to add any and without asking for the members", async () => {
  const calls = stubApi({ [`GET ${path}`]: [200, { total: 1, items: [proof], file_uploads: { enabled: true, max_bytes: 1, types: [] } }] });
  render(false); open();
  expect(await screen.findByText("Acta sintética")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Record evidence|Upload file/ })).toBeNull();
  expect(calls.map((c) => new URL(c.url).pathname)).toEqual([path]);
});

it("records a statement and refreshes the list without rendering HTML", async () => {
  const calls = stubApi({ ...members, [`GET ${path}`]: [[200, { total: 0, items: [] }], [200, { total: 1, items: [proof] }]], [`POST ${path}`]: [201, proof] });
  render(); open();
  fireEvent.click(await screen.findByRole("button", { name: "Record evidence" }));
  fireEvent.change(screen.getByLabelText("Evidence name"), { target: { value: "  Acta sintética  " } });
  fireEvent.change(screen.getByLabelText("What it demonstrates"), { target: { value: "  <b>Texto literal</b>  " } });
  fireEvent.click(screen.getByRole("button", { name: "Save evidence" }));
  expect(await screen.findByText("Evidence recorded. The review is decided separately.")).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Record evidence" })));
  expect(await screen.findByText("<b>Texto literal</b>")).toBeTruthy();
  const body = await calls.find((c) => c.method === "POST")!.json();
  expect(body).toMatchObject({ title: "Acta sintética", statement: "<b>Texto literal</b>", reference_url: null });
  expect(body.submission_id).toMatch(/^[a-f0-9-]{36}$/);
});

it("keeps input and the submission id when retrying an uncertain failure", async () => {
  const calls = stubApi({ ...members, [`GET ${path}`]: [200, { total: 0, items: [] }], [`POST ${path}`]: [[503, {}], [201, proof]] });
  render(); open();
  fireEvent.click(await screen.findByRole("button", { name: "Record evidence" }));
  fireEvent.change(screen.getByLabelText("Evidence name"), { target: { value: "Test" } });
  fireEvent.change(screen.getByLabelText("What it demonstrates"), { target: { value: "Synthetic only" } });
  fireEvent.click(screen.getByRole("button", { name: "Save evidence" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect((screen.getByLabelText("What it demonstrates") as HTMLTextAreaElement).value).toBe("Synthetic only");
  fireEvent.click(screen.getByRole("button", { name: "Hide evidence" }));
  open();
  expect((screen.getByLabelText("What it demonstrates") as HTMLTextAreaElement).value).toBe("Synthetic only");
  fireEvent.click(screen.getByRole("button", { name: "Save evidence" }));
  await screen.findByText("Evidence recorded. The review is decided separately.");
  const posts = calls.filter((c) => c.method === "POST");
  expect(await posts[0]!.json()).toEqual(await posts[1]!.json());
});

it("offers a retry after a list failure", async () => {
  stubApi({ ...members, [`GET ${path}`]: [[503, {}], [200, { total: 1, items: [proof] }]] });
  render(); open();
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.getByText("Acta sintética")).toBeTruthy());
});

it("moves focus into the form and restores it on cancel", async () => {
  stubApi({ ...members, [`GET ${path}`]: [200, { total: 0, items: [] }] });
  render(); open();
  fireEvent.click(await screen.findByRole("button", { name: "Record evidence" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Evidence name"));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Record evidence" })));
});

it("moves focus to the result region after changing pages", async () => {
  const calls = stubApi({ ...members, [`GET ${path}`]: [[200, { total: 21, items: [proof] }], [200, { total: 21, items: [{ ...proof, id: "second", title: "Segunda página" }] }]] });
  render(); open();
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  await screen.findByText("Segunda página");
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("region", { name: "Evidence pages" })));
  expect(calls.some((r) => new URL(r.url).searchParams.get("offset") === "20")).toBe(true);
});
