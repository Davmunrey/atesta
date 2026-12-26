// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { DossierDocument } from "@/components/dossier-view";
import { OwnSample } from "@/components/public/own-sample";
import { RepeatedDraws } from "@/components/public/repeated-draws";
import { VerifyCopy } from "@/components/public/verify-copy";
import { VerifiableCopies } from "@/components/verifiable-copies";
import type { Dossier } from "@/lib/api/dossier";
import { checkCopy, inGroups, type VerifiedCopy } from "@/lib/verifiable-copy";
import fixture from "../fixtures/verifiable-copy.json";
import { renderWithProviders, stubApi } from "./render";

// A format 1 copy as the API signed it, with every kind of record. It must open for good: never regenerate it.
const KEYS = "GET /api/v1/dossier-copy-keys";
const [key] = fixture.keys as Parameters<typeof checkCopy>[1];
const text = (file: object) => JSON.stringify(file);
const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
const decode = (part: string) => JSON.parse(Buffer.from(part, "base64url").toString()) as VerifiedCopy;
const changed = { ...fixture.complete, payload: encode({ ...decode(fixture.complete.payload), organization: "Otra S.A." }) };

beforeAll(() => { // jsdom's File does not read itself
  for (const [name, read] of [["text", (b: ArrayBuffer) => new TextDecoder().decode(b)], ["arrayBuffer", (b: ArrayBuffer) => b]] as const)
    if (!(name in File.prototype)) Object.defineProperty(File.prototype, name, { configurable: true, value(this: File) {
      return new Promise((done) => { const r = new FileReader(); r.onload = () => done(read(r.result as ArrayBuffer)); r.readAsArrayBuffer(this); });
    } });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const open = (label: string, content: string, name = "copia.json") =>
  fireEvent.change(screen.getByLabelText(label), { target: { files: [new File([content], name)] } });

it("tells the six answers apart, and gives the content of an authentic copy only", async () => {
  expect(await checkCopy(text(fixture.complete), [key!])).toMatchObject({ state: "authentic", copy: { format: 1, contents: "complete" }, sha256: expect.stringMatching(/^[0-9a-f]{64}$/) });
  expect(await checkCopy(text(changed), [key!])).toEqual({ state: "changed" });
  expect(await checkCopy(text({ ...fixture.complete, signature: fixture.applicability.signature }), [key!])).toEqual({ state: "changed" });
  expect(await checkCopy(text(fixture.complete), [{ ...key!, kid: "another" }])).toEqual({ state: "unknownKey" });
  for (const other of ["", "%PDF-1.7", "[]", "null", text({ payload: "a" }), text({ ...fixture.complete, payload: 1 }),
    text({ ...fixture.complete, protected: encode({ alg: "none", kid: key!.kid, typ: "dossier-copy" }) }),
    text({ ...fixture.complete, protected: encode({ alg: "ES256", kid: key!.kid, typ: "JWT" }) })])
    expect(await checkCopy(other, [key!]), other.slice(0, 40)).toEqual({ state: "notACopy" });
});

it("says that a copy of a later format is authentic, without showing it", async () => {
  const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const { x, y } = await crypto.subtle.exportKey("jwk", pair.publicKey);
  const file = { protected: encode({ alg: "ES256", kid: "new", typ: "dossier-copy" }), payload: encode({ format: 2 }) };
  const signature = Buffer.from(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, pair.privateKey, new TextEncoder().encode(`${file.protected}.${file.payload}`))).toString("base64url");
  expect(await checkCopy(text({ ...file, signature }), [{ ...key!, kid: "new", x: x!, y: y! }])).toMatchObject({ state: "newer" });
});

it("shows an authentic copy from its signed content, and sends nothing about the file", async () => {
  const requests = stubApi({ [KEYS]: [200, { keys: fixture.keys }] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.complete));
  expect(await screen.findByText("Authentic")).toBeTruthy();
  expect(screen.getByText(/^It came from Grulla on 25 December 2026 \(.+\) and nobody has changed it\.$/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Recurring records (last 12 months)" })).toBeTruthy();
  expect(screen.getByText("Consultora Ejemplo")).toBeTruthy();
  const { sha256 } = await checkCopy(text(fixture.complete), [key!]) as { sha256: string };
  expect(screen.getByText(inGroups(sha256))).toBeTruthy();
  expect(requests.map((r) => `${r.method} ${new URL(r.url).pathname}`)).toEqual([KEYS]);
  expect(await requests[0]!.text()).toBe("");
});

it("shows nothing of a changed file, not even after an authentic one", async () => {
  stubApi({ [KEYS]: [200, { keys: fixture.keys }] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.applicability));
  expect(await screen.findByText("Authentic")).toBeTruthy();
  expect(screen.getByText(/^This is an extract/)).toBeTruthy();
  expect(screen.queryByText("Check the evidence too")).toBeNull();
  open("Check another copy", text(changed), "other.json");
  expect(await screen.findByText("This file is not the one Grulla issued.")).toBeTruthy();
  expect(screen.queryByText("Signed content")).toBeNull();
  expect(screen.queryByText(/Otra S\.A\./)).toBeNull();
});

it("never reads as a failed check when the keys do not arrive, and can try again", async () => {
  stubApi({ [KEYS]: [[500, {}], [200, { keys: [] }], [200, { keys: fixture.keys }]] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.complete));
  expect(await screen.findByText("Not checked")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.getByText("Not checked")).toBeTruthy());
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Authentic")).toBeTruthy();
});

it("compares a document with the ones the copy lists", async () => {
  stubApi({ [KEYS]: [200, { keys: fixture.keys }] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.complete));
  await screen.findByText("Authentic");
  open("Documents you received", fixture.document, "renombrado.pdf");
  expect(await screen.findByText("It is the same document")).toBeTruthy();
  expect(screen.getByText("It matches “politica.pdf” byte for byte, recorded with the date 22 November 2026 under measures op.acc.6 and org.1.")).toBeTruthy();
  open("Documents you received", `${fixture.document}.`, "otro.pdf");
  expect(await screen.findByText("Not in this copy")).toBeTruthy();
  expect(screen.queryByText("It is the same document")).toBeNull();
});

/** Records every field that is read and is not there. */
function watched<T>(value: T, path: string, absent: Set<string>): T {
  if (typeof value !== "object" || value === null) return value;
  return new Proxy(value, { get(target, name, self) {
    if (typeof name === "string" && !Array.isArray(target) && !(name in target)) absent.add(`${path}.${name}`);
    const found: unknown = Reflect.get(target, name, self);
    return typeof found === "function" || typeof name === "symbol" ? found : watched(found, Array.isArray(target) ? path : `${path}.${name}`, absent);
  } });
}

// Fields the page learnt to read after format 1 was fixed: optional there, and listed in the API's `SHOWN`.
const LATER = ["dossier.framework_status", "dossier.routines.trainings.completed", "dossier.samples", "dossier.summary.review_overlap", "dossier.summary.routines.access_removals_pending", "dossier.routines.access_reviews.removals_pending", "dossier.summary.routines.access_removals_contradicted", "dossier.routines.access_reviews.removals_read", "dossier.routines.access_reviews.removals_contradicted", ...["assessed_by", "assessed_at", "controls.observed_at", "controls.reviewed_by", "controls.evidence.recorded_by", "one_person", "old_evidence"].map((f) => `dossier.requirements.${f}`)];

it.each(["complete", "applicability"] as const)("draws the %s copy without reading a field that it does not hold", (contents) => {
  const copy = decode(fixture[contents].payload);
  const absent = new Set<string>();
  for (const language of ["es", "en"] as const) {
    renderWithProviders(<DossierDocument d={watched(copy.dossier, "dossier", absent)} language={language} organization={copy.organization} prepared={null} />);
    cleanup();
  }
  expect([...absent].filter((f) => !LATER.includes(f))).toEqual([]);
});

const org = { organization_id: "primary", organization_name: "Pruebas S.L.", role: "owner" as const, access_expires_on: null, closure_erase_after: null };
const url = "/api/v1/orgs/primary/frameworks/ens/dossier/copies";
const panel = (role: "owner" | "auditor" = "owner", language: "en" | "es" = "en") => {
  renderWithProviders(<VerifiableCopies org={{ ...org, role } as Parameters<typeof VerifiableCopies>[0]["org"]} frameworkKey="ens" frameworkName="ENS" language={language} />);
  fireEvent.click(screen.getByRole("button", { name: "Verifiable copy" }));
  return within(screen.getByRole("dialog"));
};

it("issues a copy, saves its file and gives the message to send with it", async () => {
  const summary = { issued_at: "2026-12-25T09:30:00Z", contents: "applicability", sha256: "ab".repeat(32) };
  const requests = stubApi({ [`GET ${url}`]: [[200, { available: true, copies: [] }], [200, { available: true, copies: [summary] }]],
    [`POST ${url}`]: [201, { ...summary, file: fixture.applicability }] });
  const saved: string[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
  const dialog = panel();
  expect(await dialog.findByText("None yet.")).toBeTruthy();
  fireEvent.click(dialog.getByRole("radio", { name: /Only the statement of applicability/ }));
  fireEvent.click(dialog.getByRole("button", { name: "Create and download" }));
  const ready = await dialog.findByRole("group", { name: /Copy downloaded/ });
  expect(document.activeElement).toBe(ready);
  expect(await requests.find((r) => r.method === "POST")!.json()).toEqual({ contents: "applicability" });
  expect(saved).toEqual(["verifiable-applicability-ens-pruebas-s-l-2026-12-25.json"]);
  expect(within(ready).getByText(/^Here is the statement of applicability of Pruebas S\.L\. \(ENS\)\. .+\/verify: open the file there/)).toBeTruthy();
  expect(await dialog.findByText(inGroups(summary.sha256))).toBeTruthy();
  fireEvent.click(dialog.getByRole("button", { name: "Create another copy" }));
  await waitFor(() => expect(document.activeElement).toBe(dialog.getByRole("radio", { name: /Only the statement of applicability/ })));
});

it("saves the file even if the panel closes first, and keeps the copy on screen when the list fails to refresh", async () => {
  const summary = { issued_at: "2026-12-25T09:30:00Z", contents: "complete", sha256: "cd".repeat(32) };
  const routes = { [`GET ${url}`]: [[200, { available: true, copies: [] }], [500, {}]], [`POST ${url}`]: [201, { ...summary, file: fixture.complete }] } as Parameters<typeof stubApi>[0];
  const requests = stubApi(routes);
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  const dialog = panel();
  fireEvent.click(await dialog.findByRole("button", { name: "Create and download" }));
  expect(await dialog.findByRole("group", { name: /Copy downloaded/ })).toBeTruthy();
  await waitFor(() => expect(requests.filter((r) => r.method === "GET")).toHaveLength(2));
  await new Promise((done) => setTimeout(done, 50));
  expect(dialog.getByRole("button", { name: "Download again" })).toBeTruthy();
  cleanup();
  expect(click).toHaveBeenCalledTimes(1);

  stubApi(routes);
  const closing = panel();
  fireEvent.click(await closing.findByRole("button", { name: "Create and download" }));
  cleanup();
  await waitFor(() => expect(click).toHaveBeenCalledTimes(2));
});

it("reads an old copy as it stood on the day it was issued", () => {
  const { dossier: d } = decode(fixture.complete.payload) as Extract<VerifiedCopy, { contents: "complete" }>;
  const objective = { ...d.routines.objectives[0]!, outcome: null, on_target: true, due_on: "2025-02-01" };
  const old = { ...d, generated_at: "2025-01-10T09:00:00Z", routines: { ...d.routines, objectives: [objective] } };
  renderWithProviders(<DossierDocument d={old} language="en" organization="Pruebas S.L." prepared={null} />);
  expect(screen.getByText(/On target/)).toBeTruthy();
  expect(screen.queryByText(/Overdue since/)).toBeNull();
});

it("lets an auditor read the list and says who issues, and says when there is no key", async () => {
  stubApi({ [`GET ${url}`]: [[200, { available: true, copies: [] }], [200, { available: false, copies: [] }]] });
  const asAuditor = panel("auditor");
  expect(await asAuditor.findByText("Only an owner or an administrator can create them.")).toBeTruthy();
  expect(asAuditor.queryByRole("button", { name: "Create and download" })).toBeNull();
  cleanup();
  expect(await panel().findByText("This installation cannot issue verifiable copies yet.")).toBeTruthy();
});

it("draws measures from the signed content, repeats a draw with its seed, and sends nothing (issue 824)", async () => {
  const requests = stubApi({ [KEYS]: [200, { keys: fixture.keys }] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.complete));
  const section = within(await screen.findByRole("region", { name: "Draw your own sample" }));
  const drawn = async (seed: string) => {
    fireEvent.change(section.getByLabelText("Seed (optional)"), { target: { value: seed } });
    fireEvent.click(section.getByRole("button", { name: "Draw" }));
    if (seed) await section.findByText(seed); else await section.findByText(/^[0-9a-f]{16}$/);
    return section.getAllByRole("listitem").map((li) => li.textContent);
  };
  fireEvent.change(section.getByLabelText("How many measures"), { target: { value: "1" } });
  const first = await drawn("ours");
  expect(first).toHaveLength(1);
  expect(first[0]).toMatch(/Read from a connected system|Only what people|Nothing recorded/);
  await drawn("");
  expect(await drawn("ours")).toEqual(first);
  expect(document.querySelector(section.getAllByRole("link")[0]!.getAttribute("href")!.replaceAll(".", "\\."))).toBeTruthy(); // its record, below
  expect(requests).toHaveLength(1); // the public keys
});

it("links a drawn measure only to a record that exists, and counts no file with malware (issue 824)", async () => {
  const dossier = decode(fixture.complete.payload).dossier as Dossier;
  const [first] = dossier.requirements.filter((r) => r.controls.some((c) => c.evidence.length > 0));
  const blocked = first!.controls.map((c) => ({ ...c, manual: true, observed_status: null, review: null, evidence: c.evidence.map((e) => ({ ...e, scan_status: "threats_found" as const })) }));
  const base = { ...first!, decision: "applies" as const, has_evidence: false };
  const requirements = [{ ...base, code: "with.row", controls: blocked }, { ...base, code: "no.row", controls: [], expected_evidence: null }];
  renderWithProviders(<OwnSample dossier={{ ...dossier, requirements }} organization="Acme" language="en" />);
  fireEvent.click(screen.getByRole("button", { name: "Draw" }));
  const [withRow, noRow] = await screen.findAllByRole("listitem");
  expect(within(withRow!).getByRole("link", { name: "with.row" })).toBeTruthy();
  expect(withRow!.textContent).toContain("Nothing recorded");
  expect(noRow!.textContent).toContain("no.row");
  expect(within(noRow!).queryByRole("link")).toBeNull();
});

it("compares several documents at once", async () => {
  stubApi({ [KEYS]: [200, { keys: fixture.keys }] });
  renderWithProviders(<VerifyCopy />);
  open("Verifiable copy", text(fixture.complete));
  await screen.findByText("Authentic");
  fireEvent.change(screen.getByLabelText("Documents you received"), { target: { files: [new File(["a"], "a.pdf"), new File(["b"], "b.pdf")] } });
  expect(await screen.findByText(/matches “a\.pdf”/)).toBeTruthy();
  expect(screen.getByText(/matches “b\.pdf”/)).toBeTruthy();
});

it("repeats the draw of the auditor's samples, and says when the measures are others (issue 825)", async () => {
  const population = "op.acc.1 op.acc.2 op.exp.1 op.exp.2 op.exp.3 mp.info.1 org.1 org.2".split(" ");
  const sample = (id: string, codes: string[]) => ({ id, title: id, created_at: "2026-11-20T10:00:00Z", method: "drawn" as const, seed: "seed-1", population, measures: codes.map((code) => ({ code, state: "open" as const })) });
  const real = ["org.1", "org.2", "op.acc.1", "mp.info.1", "op.exp.3"];
  renderWithProviders(<RepeatedDraws samples={[sample("Drawn", real), sample("Picked", [...real.slice(1), "op.acc.2"]), { ...sample("Chosen", real), method: "chosen", seed: null }]} />);
  expect(await screen.findByText("“Drawn”: the seed gives the same measures.")).toBeTruthy();
  expect(screen.getByText("“Picked”: the seed gives other measures. Ask the auditor.")).toBeTruthy();
  expect(screen.queryByText(/Chosen/)).toBeNull();
});
