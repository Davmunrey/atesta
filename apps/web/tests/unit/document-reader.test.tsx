// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DocumentReader } from "@/components/document-reader";
import type { Candidate, DocumentReading, Finding } from "@/lib/api/document-readings";
import type { SupplierSummary } from "@/lib/api/suppliers";
import { renderWithProviders, stubApi } from "./render";

// Reading a document and proposing its data (document-reading spec).
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const base = "/api/v1/orgs/primary";
const org = (role: "owner" | "member" | "auditor" = "owner") => ({ organization_id: "primary", organization_name: "Synthetic Team", role, access_expires_on: null, closure_erase_after: null });
const says = (value: string, page: number | null = 1, over: Partial<Candidate> = {}): Candidate => ({ value, page, quote: `texto ${value}`, basis: "stated", ...over });
const is = (value: string, page: number | null = 1, over: Partial<Candidate> = {}): Finding => ({ value: says(value, page, over), options: [] });
const none: Finding = { value: null, options: [] };
const reading = (kind: DocumentReading["kind"], fields: Partial<DocumentReading["fields"]>, over: Partial<DocumentReading> = {}): DocumentReading => ({
  kind, fields: { title: none, party: none, issuer: none, scope: none, starts_on: none, expires_on: none, version: none, approver: none, approved_on: none, ...fields },
  terms: [], supplier: null, party_suppliers: {}, ours: false, control: null, pages: 2, pages_read: 2, truncated: false, sha256: "a".repeat(64), ...over,
});
const supplier = (id: string, name: string): SupplierSummary => ({
  id, name, service: "Correo", criticality: "critical", cloud: true, personal_data: false, data_location: "", subcontractors: "", security_contact: "",
  review_months: 12, ended_on: null, created_at: "2026-01-01T00:00:00Z", last_review: null, next_review_on: null, contracts: 0, certificates: 0, expired: 0, next_expiry_on: null, risk: null, risk_outdated: false,
});
const certificate = reading("certificate", { title: is("ISO/IEC 27001:2022"), party: is("Nube Ejemplo"), issuer: is("Certifica Ejemplo", 2), starts_on: is("2026-03-01"), expires_on: is("2029-02-28", 2, { basis: "calculated" }) },
  { supplier: { id: "s1", name: "Nube Ejemplo" }, control: { key: "ctl.x", title_es: "Seguridad de los proveedores", title_en: "Supplier security" } });
const register = { [`GET ${base}/suppliers`]: [200, [supplier("s1", "Nube Ejemplo"), supplier("s2", "Gestoría")]] as [number, unknown], [`GET ${base}/suppliers/s1`]: [404, {}] as [number, unknown] };
const choose = (name = "doc.pdf", content = "%PDF") => fireEvent.change(screen.getByLabelText("Documento"), { target: { files: [new File([content], name)] } });
const posts = (requests: Request[], path: string) => requests.filter((r) => r.method === "POST" && new URL(r.url).pathname === `${base}${path}`);
const value = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).value;

it("proposes a certificate's data with their page and records them only when confirmed, once", async () => {
  const requests = stubApi({ ...register, [`POST ${base}/document-readings`]: [200, certificate], [`POST ${base}/suppliers/s1/documents`]: [201, {}] });
  renderWithProviders(<DocumentReader org={org("member")} purpose="supplier" />);
  choose();
  expect(await screen.findByText(/^Parece un certificado\. Hemos encontrado 5 de 6 datos/)).toBeTruthy();
  const confirm = await screen.findByRole("button", { name: "Añadir a Nube Ejemplo" });
  expect(value("Nombre del documento")).toBe("ISO/IEC 27001:2022");
  expect(screen.getByText("Página 2: «texto Certifica Ejemplo»")).toBeTruthy();
  expect(screen.getByText("Fecha calculada. Página 2: «texto 2029-02-28»")).toBeTruthy();
  expect(screen.getByText("No lo hemos encontrado en el documento.")).toBeTruthy();
  expect(posts(requests, "/suppliers/s1/documents")).toHaveLength(0);
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  expect(await screen.findByText("Nube Ejemplo ya tiene registrado «ISO/IEC 27001:2022».")).toBeTruthy();
  const sent = posts(requests, "/suppliers/s1/documents");
  expect(sent).toHaveLength(1);
  expect(await sent[0]!.json()).toMatchObject({ kind: "certificate", issuer: "Certifica Ejemplo", starts_on: "2026-03-01", expires_on: "2029-02-28", location_url: null, terms: [] });
});

it("makes the person choose when the document gives several values, and says when they change one", async () => {
  const several: Finding = { value: null, options: [says("2026-04-03"), says("2026-03-04")] };
  stubApi({ ...register, [`POST ${base}/document-readings`]: [200, { ...certificate, fields: { ...certificate.fields, starts_on: several } }] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  expect(await screen.findByText("El documento da varios valores. Elige el correcto:")).toBeTruthy();
  const start = screen.getByLabelText(/^(Empieza|Fecha de inicio|Desde|En vigor desde)/) as HTMLInputElement;
  expect(start.value).toBe("");
  const option = screen.getByRole("button", { name: "4 mar 2026" });
  fireEvent.click(option);
  expect(start.value).toBe("2026-03-04");
  expect(option.getAttribute("aria-pressed")).toBe("true");
  fireEvent.change(screen.getByLabelText("Nombre del documento"), { target: { value: "Otro" } });
  expect(screen.getByText("Lo has cambiado. El documento dice: ISO/IEC 27001:2022")).toBeTruthy();
});

it("ticks only the clauses it recognised, each with its words", async () => {
  const contract = reading("contract", { title: is("Contrato marco"), starts_on: is("2026-01-01") }, { supplier: { id: "s1", name: "Nube Ejemplo" }, terms: [{ term: "exit", page: 2, quote: "devolverá los datos" }] });
  const requests = stubApi({ ...register, [`POST ${base}/document-readings`]: [200, contract], [`POST ${base}/suppliers/s1/documents`]: [201, {}] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Añadir a Nube Ejemplo" }));
  expect(screen.getByText("Página 2: «devolverá los datos»")).toBeTruthy();
  await waitFor(() => expect(posts(requests, "/suppliers/s1/documents")).toHaveLength(1));
  expect(await posts(requests, "/suppliers/s1/documents")[0]!.json()).toMatchObject({ kind: "contract", issuer: "", terms: ["exit"], expires_on: null });
});

it("warns when the document is of another supplier than the one that was open", async () => {
  stubApi({ ...register, [`POST ${base}/document-readings`]: [200, certificate] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" supplierId="s2" />);
  choose();
  expect(await screen.findByText("El documento parece de «Nube Ejemplo», no del proveedor que tenías abierto.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Añadir a Gestoría" })).toBeTruthy();
});

it("offers to record a supplier that is not in the register, with its name filled in", async () => {
  stubApi({ [`GET ${base}/suppliers`]: [200, []], [`POST ${base}/document-readings`]: [200, { ...certificate, supplier: null }] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Registrar un proveedor nuevo" }));
  expect(value("Nombre del proveedor")).toBe("Nube Ejemplo");
  expect(screen.queryByRole("button", { name: /^Añadir a / })).toBeNull();
});

it("shows every company that may be the supplier, and picks or records the one the person says", async () => {
  const party: Finding = { value: null, options: [says("Nube Ejemplo, S.L."), says("Papeles Norte")] };
  stubApi({ ...register, [`POST ${base}/document-readings`]: [200, { ...certificate, supplier: null, party_suppliers: { "Nube Ejemplo, S.L.": { id: "s1", name: "Nube Ejemplo" } }, fields: { ...certificate.fields, party } }] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  expect(await screen.findByText("El documento nombra a varias empresas. Elige cuál es el proveedor:")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Papeles Norte" }));
  expect(value("Nombre del proveedor")).toBe("Papeles Norte");
  fireEvent.click(screen.getByRole("button", { name: "Nube Ejemplo, S.L." }));
  expect(screen.getByRole("button", { name: "Añadir a Nube Ejemplo" })).toBeTruthy();
});

it("lets the person record a new supplier when the one proposed is another company", async () => {
  stubApi({ ...register, [`POST ${base}/document-readings`]: [200, certificate] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  await screen.findByRole("button", { name: "Añadir a Nube Ejemplo" });
  fireEvent.change(screen.getByLabelText("Nombre del documento"), { target: { value: "Corregido" } });
  fireEvent.click(screen.getByRole("button", { name: "Registrar un proveedor nuevo" }));
  expect(value("Nombre del proveedor")).toBe("Nube Ejemplo");
  expect(screen.queryByRole("button", { name: /^Añadir a / })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(screen.getByRole("button", { name: "Añadir a Nube Ejemplo" })).toBeTruthy();
  expect(value("Nombre del documento")).toBe("Corregido"); // cancelling loses nothing
});

it("asks what the document is when it cannot tell, and reads it again as that", async () => {
  const requests = stubApi({ ...register, [`POST ${base}/document-readings`]: [[200, reading(null, {})], [200, certificate]] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  const kinds = await screen.findByRole("group", { name: "Léelo como:" });
  fireEvent.click(within(kinds).getByRole("button", { name: "Certificado" }));
  expect(await screen.findByText(/^Parece un certificado/)).toBeTruthy();
  expect(await posts(requests, "/document-readings")[1]!.text()).toContain("certificate");
});

it("refuses a file it cannot read before sending it, and shows the API's refusal", async () => {
  const requests = stubApi({ ...register, [`POST ${base}/document-readings`]: [422, { detail: { code: "documents.no_text" } }] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose("foto.png");
  expect(await screen.findByText(/^Atesta lee documentos PDF y Word/)).toBeTruthy();
  expect(posts(requests, "/document-readings")).toHaveLength(0);
  choose();
  expect(await screen.findByText(/imagen escaneada/)).toBeTruthy();
});

it("reads the same file again after a failure, and says when the end was not read", async () => {
  const requests = stubApi({ ...register, [`POST ${base}/document-readings`]: [[503, { detail: { code: "documents.busy" } }], [200, { ...certificate, pages: 0, pages_read: 0, truncated: true }]] });
  renderWithProviders(<DocumentReader org={org()} purpose="supplier" />);
  choose();
  fireEvent.click(await screen.findByRole("button", { name: "Volver a intentarlo" }));
  expect(await screen.findByText(/no hemos leído el final/)).toBeTruthy();
  expect(posts(requests, "/document-readings")).toHaveLength(2);
});

const policy = reading("policy", { title: is("Política de seguridad"), version: is("2.1"), approver: is("Ana Ejemplo"), approved_on: is("2026-05-04") });

it("records the approval of a new policy, and a second try does not add the policy again", async () => {
  const requests = stubApi({
    [`GET ${base}/policies`]: [200, []], [`POST ${base}/document-readings`]: [200, policy], [`POST ${base}/policies`]: [201, { id: "p1" }],
    [`POST ${base}/policies/p1/approvals`]: [[500, {}], [201, {}]],
  });
  renderWithProviders(<DocumentReader org={org("owner")} purpose="policy" />);
  choose();
  const confirm = await screen.findByRole("button", { name: "Registrar la aprobación" });
  fireEvent.change(screen.getByLabelText(/^Enlace/), { target: { value: "https://example.test/p" } });
  fireEvent.click(confirm);
  await screen.findByRole("alert");
  await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(confirm);
  expect(await screen.findByText("Se ha registrado la versión 2.1 de «Política de seguridad» como aprobada.")).toBeTruthy();
  expect(posts(requests, "/policies")).toHaveLength(1);
  expect(await posts(requests, "/policies/p1/approvals")[1]!.json()).toEqual({ version: "2.1", approver_name: "Ana Ejemplo", approved_on: "2026-05-04", sha256: "a".repeat(64) });
});

it("sends a policy written in Atesta to its own page instead of approving it here", async () => {
  const mine = { id: "p9", title: "Política de seguridad", location_url: null, template_key: "x", review_months: 12, created_at: "2026-01-01T00:00:00Z", text_number: 2, latest: null, next_review_on: null, retired: null };
  stubApi({ [`GET ${base}/policies`]: [200, [mine]], [`POST ${base}/document-readings`]: [200, policy] });
  renderWithProviders(<DocumentReader org={org("owner")} purpose="policy" />);
  choose();
  expect((await screen.findByRole("link", { name: "Abrir la política" })).getAttribute("href")).toBe("/app/policy?org=primary&id=p9");
  expect(screen.queryByLabelText("Política del registro")).toBeNull();
});

it("leaves policies to administrators and everything to those who can write", () => {
  stubApi({});
  renderWithProviders(<DocumentReader org={org("member")} purpose="policy" />);
  expect(screen.getByText("Solo un propietario o administrador registra la aprobación de una política.")).toBeTruthy();
  expect(screen.queryByLabelText("Documento")).toBeNull();
  cleanup();
  renderWithProviders(<DocumentReader org={org("auditor")} purpose="supplier" />);
  expect(screen.getByText("Tu acceso es de solo lectura.")).toBeTruthy();
});
