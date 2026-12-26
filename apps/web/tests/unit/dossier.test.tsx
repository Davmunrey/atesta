// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DossierView } from "@/components/dossier-view";
import { downloaded, renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });
const auditor = { organization_id: "primary", organization_name: "Synthetic Team", role: "auditor" as const, access_expires_on: "2027-01-01", closure_erase_after: null };
const url = "/api/v1/orgs/primary/frameworks/ens/dossier";
const dossier = {
  framework_key: "ens", framework_name: "ENS · RD 311/2022", framework_version: "draft6", framework_status: "released", catalog_version: "abc123", generated_at: "2026-11-23T12:00:00Z",
  statement: "Not a certification", signer: { name: null, role: null, date: null, signature: null },
  summary: {
    counts: { key: "ens", name: "ENS", status: "released", total: 73, assessed: 10, implemented: 6, partial: 2, not_implemented: 1, not_applicable: 1, to_confirm: 0, has_axes: true, scope_defined: true,
      review_on: null, overdue: 2, unowned_open: 0, open_by_owner: {}, last_assessed_at: null },
    review: { reviewer_name: "Ana Pérez", reviewer_role: "Security lead", reviewed_on: "2026-11-20", conclusions: "Avance correcto.", corrective_actions: "", recorded_by: "u1", recorded_at: "2026-11-20T10:00:00Z" },
    corrective_actions: [{ id: "a1", title: "Activar MFA", detail: "", requirement_code: "R1", created_at: "2026-11-20T10:00:00Z", status: "done", owner_user_id: null, due_on: "2026-12-01",
      history: [{ status: "done", owner_user_id: null, due_on: "2026-12-01", note: "Activado en todas las cuentas", recorded_by: "u1", recorded_at: "2026-11-28T10:00:00Z" }] }],
    routines: { policies_due: 1, policies_unapproved: 0, access_reviews_overdue: 0, trainings_unclosed: 0, incident_clocks_overdue: 0, suppliers_due: 0, suppliers_unreviewed: 1, supplier_documents_due: 0, audits_due: 0, audit_findings_without_action: 1, continuity_unapproved: 1, continuity_reviews_due: 0, continuity_untested: 0, continuity_tests_due: 0, risk_reviews_due: 0, register_risks_due: 0, register_risks_unevaluated: 2, privacy_requests_overdue: 0, privacy_register_due: 0, impact_assessments_undecided: 0, breaches_undocumented: 0 },
  },
  applicability: [{ code: "op.acc.6", title_es: "Mecanismo de autenticación", decision: "applies", decided_by_person: true, rule: null, level: null, justification: "Usuarios internos.", implementation: "implemented" }],
  groups_es: [{ prefix: "op.acc", title: "Control de acceso", title_en: null }],
  requirements: [{ code: "op.acc.6", title_es: "Mecanismo de autenticación", title_en: null, source: "https://example.test", decision: "applies", implementation: "implemented", justification: "", has_evidence: true,
    controls: [{ key: "ctl.admin_mfa", title_es: "MFA de admins", title_en: "Administrator MFA", manual: false, observed_status: "pass", review: null,
      evidence: [{ title: "Prueba de restauración", statement: "Restauración correcta.", reference_url: "https://ci.example.test/run/1", collected_at: "2026-11-22T08:00:00Z", source_type: "api", file_name: null, sha256: null, scan_status: null }], evidence_total: 1 }] }],
  routines: { processing_activities: [], privacy_requests: [], policies: [], access_reviews: [], trainings: [], incidents: [], objectives: [], meetings: [], continuity: [{ id: "c1", version_id: "v1", created_at: "2026-10-01T00:00:00Z", name: "Tienda en línea", purpose: "Vender", impact_4h: "low", impact_1d: "moderate", impact_3d: "severe", impact_1w: "severe",
    tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 90, depends_on: "", leader: "Marta Ejemplo", plan: "Restaurar la copia.", plan_url: null, review_months: 12, test_months: 6, ended_on: null, approval: null, next_review_on: null, next_test_on: "2027-05-05",
    last_test: { id: "t1", tested_on: "2026-11-05", kind: "restore", scenario: "Copia del lunes", outcome: "with_problems", recovery_minutes: 600, data_loss_minutes: 60, improvements: "Automatizar", rto_minutes: 480, rpo_minutes: 90, recorded_at: "2026-11-05T00:00:00Z" } }], audits: [{ id: "a1", title: "Control de accesos", scope: "Altas y bajas", criteria: "Política de accesos", frameworks: [], auditor: "", planned_on: "2026-11-01", cancelled_reason: "",
    created_at: "2026-10-01T00:00:00Z", major: 1, minor: 0, observations: 2, without_action: 1,
    report: { finished_on: "2026-11-05", auditor: "Marta Ejemplo", independence: "No administra los sistemas auditados.", conclusion: "Las bajas no se tramitan a tiempo.", report_url: null, recorded_at: "2026-11-05T00:00:00Z" } }],
    suppliers: [{ id: "s1", name: "Example Cloud", service: "Email", criticality: "critical", contracts: 1, certificates: 0, expired: 1,
    last_review: { reviewed_on: "2026-11-01", outcome: "with_measures", impact: "i", measures: "m", recorded_at: "2026-11-01T00:00:00Z" }, next_review_on: "2027-11-01" }],
    risks: [{ id: "r1", title: "Impago", category: "financial", above_appetite: true, evaluation: { treatment: "mitigate", evaluated_on: "2026-12-01", review_on: "2027-06-01" } },
      { id: "r2", title: "Multa", category: "legal", above_appetite: null, evaluation: null }],
    risk_analyses: [{ id: "a1", title: "ERP 2026", method_name: "Método", threats: 3, acceptance: { approver_name: "Marta Ruiz", accepted_on: "2026-12-01", review_on: "2027-12-01" } }] },
};

it("gathers the management summary, applicability and evidence by requirement", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const summary = await screen.findByRole("region", { name: "Management summary" });
  expect(within(summary).getByText("73")).toBeTruthy();
  expect(within(summary).getByText(/Ana Pérez \(Security lead\), 20 November 2026/)).toBeTruthy();
  expect(within(summary).getByText("1 policy to review")).toBeTruthy();
  expect(within(summary).getByText(/Activar MFA · Done/).textContent).toContain("Activado en todas las cuentas");
  const evidence = screen.getByRole("region", { name: "Evidence by requirement" });
  expect(within(evidence).getByText(/Check passed/)).toBeTruthy();
  expect(within(evidence).getByText(/Sent by a tool/)).toBeTruthy();
  expect(screen.getByText(/It is not a certification/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Print or save as PDF" })).toBeTruthy();
});

it("reads in English, keeping official Spanish titles marked", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  expect(await screen.findByRole("region", { name: "Management summary" })).toBeTruthy();
  const title = screen.getByRole("region", { name: "Evidence by requirement" }).querySelector("h4 [lang='es']");
  expect(title?.textContent).toBe("Mecanismo de autenticación");
  expect(screen.getByText("Administrator MFA")).toBeTruthy();
});

it("shows the expected evidence of a requirement that has no controls yet, opened only while printing", async () => {
  const withEvidence = { ...dossier, requirements: [...dossier.requirements, { code: "org.1", title_es: "Security policy", title_en: null, source: null, decision: "undecided", implementation: null, justification: "", controls: [],
    expected_evidence: { reviewed_by: null, items: [{ es: "Política aprobada por la dirección.", en: "Policy approved by management.", ref: { guide: "CCN-STIC 808", edition: "2026-04", section: "6.2.1 (org.1)", page: 18 } }] } }] };
  stubApi({ [`GET ${url}`]: [200, withEvidence] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  const disclosure = within(evidence).getByText("Policy approved by management.").closest("details")!;
  expect(disclosure.hasAttribute("open")).toBe(false);
  window.dispatchEvent(new Event("beforeprint"));
  expect(disclosure.hasAttribute("open")).toBe(true);
  window.dispatchEvent(new Event("afterprint"));
  expect(disclosure.hasAttribute("open")).toBe(false);
  expect(within(disclosure).getByText("Reference: CCN-STIC 808 (April 2026), section 6.2.1 (org.1), p. 18")).toBeTruthy();
});

it("lists the active suppliers with their last review and counts what is pending", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Example Cloud (Email)")).closest("li")!;
  expect(item.textContent).toBe("Example Cloud (Email): criticality: Critical · 1 contract and 0 certificates in force · 1 expired document · reviewed on 1 Nov 2026: Acceptable with measures · next review: 1 Nov 2027");
  expect(screen.getByText("1 supplier never reviewed")).toBeTruthy();
});

it("lists the internal audits with who audited, their independence and the conclusion", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Control de accesos (Altas y bajas)")).closest("li")!;
  expect(item.textContent).toBe("Control de accesos (Altas y bajas): finished on 5 Nov 2026; audited by Marta Ejemplo · independence: No administra los sistemas auditados."
    + " · 1 major, 0 minor and 2 observations · 1 nonconformity with no corrective action\nLas bajas no se tramitan a tiempo.");
  expect(screen.getByText("1 audit nonconformity with no corrective action")).toBeTruthy();
});

it("lists each service with its objectives, approval and last test", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Tienda en línea (Vender)")).closest("li")!;
  expect(item.textContent).toBe("Tienda en línea (Vender): recovery within 8 hours, data loss of up to 90 minutes · Not approved · tested on 5 Nov 2026: Worked with problems · recovered in 10 hours · data loss of 1 hour");
  expect(screen.getByText("1 service whose continuity plan is not approved")).toBeTruthy();
});

it("names the evidence each manual review cites, and says when a review cites none (issue 321)", async () => {
  const review = { id: "r1", control_key: "ctl.paper", status: "pass" as const, rationale: "Acta.", valid_until: "2027-10-01", reviewed_by: "u1",
    reviewed_at: "2026-10-02T09:30:00Z", expired: false, evidence: [{ id: "e1", title: "Acta del comité", kind: "attestation", collected_at: "2026-10-01T10:00:00Z" }] };
  const paper = { key: "ctl.paper", title_es: "Policy", title_en: "Policy", manual: true, observed_status: "manual", review, evidence: [], evidence_total: 0 };
  const old = { ...paper, key: "ctl.old", title_es: "Antigua", review: { ...review, evidence: [], evidence_total: 0 } };
  const withReviews = { ...dossier, requirements: [{ ...dossier.requirements[0]!, controls: [paper, old] }] };
  stubApi({ [`GET ${url}`]: [200, withReviews] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  expect(within(evidence).getByText("Cites one item of evidence: Acta del comité.")).toBeTruthy();
  expect(within(evidence).getByText("The review cites no evidence.")).toBeTruthy();
});

it("says what each review found and whether it still holds, with its reasons, on screen and in the files (#668)", async () => {
  const review = { id: "r1", control_key: "ctl.a", status: "fail" as const, rationale: "No hay registro de la prueba.", valid_until: "2027-10-01", reviewed_by: "u1",
    reviewed_at: "2026-10-02T09:30:00Z", expired: false, evidence: [] };
  const failed = { key: "ctl.a", title_es: "Copias", title_en: "Backups", manual: true, observed_status: "manual", review, evidence: [], evidence_total: 0 };
  const expired = { ...failed, key: "ctl.b", title_es: "Access", review: { ...review, status: "pass" as const, valid_until: "2026-11-01", expired: true } };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [{ ...dossier.requirements[0]!, controls: [failed, expired] }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  const lines = ["Not implemented, as reviewed on 2 Oct 2026. Valid until 1 Oct 2027.",
    "The review expired on 1 Nov 2026 and no longer counts as proof. The review of 2 Oct 2026 said “Implemented”.", "No hay registro de la prueba."];
  for (const line of lines) expect(evidence.textContent).toContain(line);
  const { text } = await downloaded("md");
  for (const line of lines) expect(text).toContain(line);
});

it("names the measures recorded as implemented that their review in force contradicts, and no others (#672)", async () => {
  const review = { id: "r1", control_key: "ctl.a", status: "fail" as const, rationale: "x", valid_until: "2027-10-01", reviewed_by: "u1", reviewed_at: "2026-10-02T09:30:00Z", expired: false, evidence: [] };
  const measure = (code: string, over: Partial<typeof review>, implementation = "implemented") => ({ ...dossier.requirements[0]!, code, implementation,
    controls: [{ key: "ctl.a", title_es: "Copias", title_en: "Backups", manual: true, observed_status: "manual", review: { ...review, ...over }, evidence: [], evidence_total: 0 }] });
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [measure("org.1", {}), measure("org.2", { expired: true }), measure("org.3", {}, "partial")] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const line = (await screen.findByText("1 measure is recorded as implemented, but its current review says it is not:")).closest("p")!;
  expect(within(line).getAllByRole("link").map((a) => a.textContent)).toEqual(["org.1"]);
  expect((await downloaded("md")).text).toContain("1 measure is recorded as implemented, but its current review says it is not: org.1");
});

it("shows an uploaded document with its hash, does not count a blocked one, and says when it lists only the newest (#668)", async () => {
  const file = { title: "Minutes", statement: null, reference_url: null, collected_at: "2026-11-22T08:00:00Z", source_type: "upload", file_name: "acta.pdf", sha256: "ab12", scan_status: "no_threats_found" as const };
  const blocked = { ...file, title: "Otra", file_name: "otra.pdf", scan_status: "threats_found" as const };
  const control = { ...dossier.requirements[0]!.controls[0]!, evidence: [file, blocked], evidence_total: 25 };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [{ ...dossier.requirements[0]!, controls: [control] }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  expect(evidence.querySelector(".dossier-pieces")!.textContent).toBe("1 piece of evidence or more · latest, 22 Nov 2026");
  const lines = ["File acta.pdf. SHA-256: ab12.", "Blocked by the malware scan: it does not count as evidence.", "The 2 most recent of 25 are shown."];
  for (const line of lines) expect(evidence.textContent).toContain(line);
  const { text } = await downloaded("csv");
  for (const line of lines) expect(text).toContain(line);
});

it("lists its sections first, and leaves the catalog and the signature for the end (#636)", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const index = await screen.findByRole("navigation", { name: "Contents" });
  const links = within(index).getAllByRole("link");
  expect(links.map((l) => l.textContent)).toEqual(["Management summary", "Statement of applicability", "Evidence by requirement", "Recurring records (last 12 months)", "Signature and technical details"]);
  for (const link of [...links, screen.getByRole("link", { name: "See the evidence for op.acc.6" })]) expect(document.getElementById(link.getAttribute("href")!.slice(1)), link.textContent!).toBeTruthy();
  const closing = screen.getByRole("region", { name: "Signature and technical details" });
  expect(within(closing).getByText("abc123")).toBeTruthy();
  expect(within(closing).getByRole("group", { name: "Management signature" })).toBeTruthy();
});

it("downloads what the page shows, in every format (#635)", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  await screen.findByRole("navigation", { name: "Contents" });
  const md = await downloaded("md");
  expect(md.name).toBe("auditor-dossier-ens-rd-311-2022-synthetic-team-2026-11-23.md");
  // Every heading of the page, in its order, is a heading of the file.
  const headings = [...document.querySelectorAll(".dossier-pages :is(h2, h3, h4)")].slice(1).map((h) => h.textContent!.replace(/ op\.acc$/, " (op.acc)"));
  expect([...md.text.matchAll(/^##+ (.*)$/gm)].map((m) => m[1])).toEqual(headings);
  for (const text of ["It is not a certification", "Ana Pérez (Security lead)", "Activar MFA · Done", "Activado en todas las cuentas", "Restauración correcta.", "Example Cloud (Email): criticality: Critical", "abc123"]) expect(md.text).toContain(text);
  const csv = await downloaded("csv");
  expect(csv.text).toContain("op.acc.6,Mecanismo de autenticación,Applies,Implemented,,,Administrator MFA,Check passed,2026-11-22,Sent by a tool,,Prueba de restauración,Restauración correcta.,https://ci.example.test/run/1");
  expect((await downloaded("xlsx")).text).toContain("Evidence by requirement");
  expect((await downloaded("docx")).text).toContain("Mecanismo de autenticación");
});

it("keeps explanations behind the help button, and prints them (#647)", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  for (const name of ["Auditor dossier", "Management summary", "Evidence by requirement"]) expect(await screen.findByRole("button", { name: `Help: ${name}` })).toBeTruthy();
  expect([...document.querySelectorAll(".print-only")].map((p) => p.textContent)).toEqual([expect.stringContaining("Recorded counts and dates; not a compliance score."), expect.stringContaining("For each requirement, its common measures with the latest scan observation, the current review and the recorded evidence.")]);
  expect(screen.getByText(/It is not a certification/).className).toBe("notice"); // never behind a button
});

it("keeps the official order and every measure, whatever its headings and controls (#635, #636)", async () => {
  const [first] = dossier.requirements;
  const item = { es: "Minutes", en: "Minutes", ref: { guide: "Guía", edition: "2026-04", section: "1", page: 2 } };
  const requirements = ["6.1.1", "6.1.2", "6.2"].map((code) => ({ ...first!, code, controls: [], expected_evidence: { items: [item], reviewed_by: null, reviewed_on: null } }));
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements, groups_es: [{ prefix: "6", title: "Planificación", title_en: null }, { prefix: "6.1", title: "Risks", title_en: null }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  await screen.findByRole("navigation", { name: "Contents" });
  expect([...document.querySelectorAll(".dossier-requirement h4 .font-mono")].map((e) => e.textContent)).toEqual(["6.1.1", "6.1.2", "6.2"]);
  const { text } = await downloaded("xlsx");
  expect(text).toContain("What the guide suggests");
  expect(text.match(/>6\.2</g)).toHaveLength(2); // its row among the evidence, and what the guide suggests
  expect(text).toContain("Activado en todas las cuentas");
});

it("downloads in English when the page is in English (#635)", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  await screen.findByRole("navigation", { name: "Contents" });
  const { text } = await downloaded("md");
  expect(text).toContain("## Management summary");
  expect(text).toContain("Administrator MFA");
});

it("counts the measures as the report does, and unfolds the index and the reasons on demand", async () => {
  const counts = { ...dossier.summary.counts, to_confirm: 1 };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, summary: { ...dossier.summary, counts } }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const summary = await screen.findByRole("region", { name: "Management summary" });
  expect(within(summary).getByText("Measures to assess").nextSibling?.textContent).toBe("72");
  expect(within(summary).getByText("Not applicable, to confirm").nextSibling?.textContent).toBe("1");
  const statement = document.querySelector<HTMLElement>(".dossier-soa")!;
  expect(statement.querySelector("[data-assessment='implemented'] svg")).toBeTruthy();
  fireEvent.click(within(statement).getByRole("button", { name: "Show decisions and justifications" }));
  expect(statement.dataset.full).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Show the contents" }));
  expect(screen.getByRole("button", { name: "Hide the contents" }).getAttribute("aria-expanded")).toBe("true");
});

it("keeps one closed row per measure, names first the implemented ones without evidence, and opens them to print", async () => {
  const [first] = dossier.requirements;
  const shared = { ...first!.controls[0]!, key: "ctl.other" }; // the same statement on another control counts once
  const requirements = [{ ...first!, controls: [first!.controls[0]!, shared] }, { ...first!, code: "op.acc.7", has_evidence: false, controls: [{ ...shared, evidence: [], evidence_total: 0 }] },
    { ...first!, code: "op.acc.8", implementation: "not_implemented", has_evidence: false, controls: [{ ...shared, evidence: [], evidence_total: 0 }] }];
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  const rows = [...evidence.querySelectorAll<HTMLDetailsElement>(".dossier-requirement")];
  const open = () => rows.map((r) => r.open);
  expect(rows.map((r) => r.querySelector(".dossier-pieces")!.textContent)).toEqual(["1 piece of evidence · latest, 22 Nov 2026", "No evidence", "No evidence"]);
  expect(open()).toEqual([false, false, false]);
  expect(within(evidence).getByText("1 implemented measure without evidence:").parentElement!.textContent).toBe("1 implemented measure without evidence: op.acc.7");
  fireEvent.click(within(evidence).getByRole("link", { name: "op.acc.7" }));
  expect(open()).toEqual([false, true, false]);
  window.dispatchEvent(new Event("beforeprint"));
  expect(open()).toEqual([true, true, true]);
  window.dispatchEvent(new Event("afterprint"));
  expect(open()).toEqual([false, true, false]);
  fireEvent.click(within(evidence).getByRole("button", { name: "Open all" }));
  expect(open()).toEqual([true, true, true]);
  expect((await downloaded("md")).text).toContain("1 implemented measure without evidence: op.acc.7");
});

it("says that a framework is not validated, on the page and in its files, in both languages", async () => {
  stubApi({ [`GET ${url}`]: [200, { ...dossier, framework_status: "draft" }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  expect(await screen.findByText(/^Grulla has not validated this framework yet/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Language of the document"), { target: { value: "es" } });
  expect(screen.getByText(/^Grulla aún no ha validado este marco/)).toBeTruthy();
  expect((await downloaded("md")).text).toContain("Grulla aún no ha validado este marco");
});

it("says nothing about validation when the framework is released", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  await screen.findByText(/It is not a certification/);
  expect(screen.queryByText(/has not validated/)).toBeNull();
});

it("says who assessed, reviewed and added each piece, and when each check was made (issue 812)", async () => {
  const ana = { name: "Ana Pérez", role: "admin" as const };
  const review = { id: "r1", control_key: "ctl.a", status: "pass" as const, rationale: "Acta.", valid_until: "2027-10-01", reviewed_by: "u1", reviewed_at: "2026-10-02T09:30:00Z", expired: false, evidence: [] };
  const [first] = dossier.requirements;
  const scanned = { ...first!.controls[0]!, observed_at: "2026-11-21T08:00:00Z", evidence: [{ ...first!.controls[0]!.evidence[0]!, source_type: "user", recorded_by: { name: null, role: null } }] };
  const manual = { key: "ctl.a", title_es: "Copias", title_en: "Backups", manual: true, observed_status: "manual", review, reviewed_by: { name: null, role: "owner" }, evidence: [], evidence_total: 0 };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [{ ...first!, assessed_by: ana, assessed_at: "2026-11-20T08:00:00Z", controls: [scanned, manual] }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  const lines = ["Assessed by Ana Pérez (admin) on 20 Nov 2026.", "Check passed, in the scan of 21 Nov 2026", "Recorded in Grulla · someone who is no longer in the organization", "Reviewed by someone who gave no name (owner)."];
  for (const line of lines) expect(evidence.textContent).toContain(line);
  const file = (await downloaded("md")).text;
  for (const line of lines) expect(file).toContain(line);
});

it("says that a connected system had nothing to check, which is not a pass (issue 810)", async () => {
  const [first] = dossier.requirements;
  const empty = { ...first!.controls[0]!, observed_status: "nothing_to_check", observed_at: "2026-11-21T08:00:00Z" };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [{ ...first!, controls: [empty] }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  expect(evidence.textContent).toContain("Nothing to check, in the scan of 21 Nov 2026");
  expect(evidence.textContent).not.toContain("Check passed");
});

it("says when one person assessed, reviewed and proved a measure, and recorded the review of it all (issue 813)", async () => {
  const [first] = dossier.requirements;
  stubApi({ [`GET ${url}`]: [200, { ...dossier, summary: { ...dossier.summary, review_overlap: { assessed: 10, by_reviewer: 7 } }, requirements: [{ ...first!, one_person: true }, { ...first!, code: "op.acc.7", one_person: false }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  const overlap = "Whoever recorded this review also assessed 7 of the 10 measures assessed.";
  expect(within(evidence).getByText(/that one person assessed, reviewed and proved:/).parentElement!.textContent).toBe("1 implemented measure that one person assessed, reviewed and proved: op.acc.6");
  expect(screen.getByRole("region", { name: "Management summary" }).textContent).toContain(overlap);
  const { text } = await downloaded("md");
  expect(text).toContain(overlap);
  expect(text).toContain("1 implemented measure that one person assessed, reviewed and proved: op.acc.6");
});

it("marks an implemented measure whose newest evidence was over a year old that day (issue 814)", async () => {
  const [first] = dossier.requirements;
  stubApi({ [`GET ${url}`]: [200, { ...dossier, requirements: [{ ...first!, old_evidence: true }] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidence by requirement" });
  expect(within(evidence).getByText(/implemented measure whose newest/).parentElement!.textContent).toBe("1 implemented measure whose newest evidence is over a year old: op.acc.6");
  expect(evidence.querySelector(".dossier-pieces")!.textContent).toBe("1 piece of evidence · latest, 22 Nov 2026 · over a year old");
});

it("says what became of the accounts to remove (issue 815)", async () => {
  const review = { id: "r1", title: "Q4", system: "Microsoft 365", due_on: null, created_at: "2026-11-01T00:00:00Z", closed_at: "2026-11-10T12:00:00Z", total: 12, keep: 8, revoke: 4, pending: 0, removed: 2, kept_after_all: 1, removals_pending: 1 };
  const summary = { ...dossier.summary, routines: { ...dossier.summary.routines, access_removals_pending: 1 } };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, summary, routines: { ...dossier.routines, access_reviews: [review] } }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Q4 (Microsoft 365)")).closest("li")!;
  expect(item.textContent).toBe("Q4 (Microsoft 365): 12 accounts reviewed (keep: 8; revoke: 4); closed on 10 Nov 2026 · 2 of 4 removals recorded · 1 kept after all, with its reason · 1 with no record");
  expect(screen.getByText("1 account to remove with no record of what became of it")).toBeTruthy();
});

it("counts each account to remove once: read, still listed, recorded, kept or neither (issue 858)", async () => {
  const review = { id: "r1", title: "Q4", system: "Microsoft 365", due_on: null, created_at: "2026-11-01T00:00:00Z", closed_at: "2026-11-10T12:00:00Z", total: 9, keep: 3, revoke: 6, pending: 0, removed: 4, kept_after_all: 1, removals_pending: 1, removals_read: 2, removals_contradicted: 1 };
  const summary = { ...dossier.summary, routines: { ...dossier.summary.routines, access_removals_contradicted: 1 } };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, summary, routines: { ...dossier.routines, access_reviews: [review] } }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Q4 (Microsoft 365)")).closest("li")!;
  expect(item.textContent).toContain("2 of 6 no longer in the accounts read from the system · 1 recorded as removed and still listed in a later reading · 1 of 6 removals recorded · 1 kept after all, with its reason · 1 with no record");
  expect(screen.getByText("1 account recorded as removed that a later reading of the system still lists")).toBeTruthy();
});

it("says what an external auditor sampled and concluded, on the page and in the files (issue 825)", async () => {
  const sample = { id: "s1", title: "First sample", created_at: "2026-11-20T10:00:00Z", method: "drawn", seed: "s1", population: ["R1", "R2", "R3", "R4"],
    measures: [{ code: "R1", state: "sufficient" }, { code: "R2", state: "insufficient" }, { code: "R3", state: "open" }] };
  stubApi({ [`GET ${url}`]: [200, { ...dossier, samples: [sample] }] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const section = within(await screen.findByRole("region", { name: "Samples of the external auditor" }));
  expect(section.getByText(/3 measures drawn at random from the 4 that applied/)).toBeTruthy();
  expect(section.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["1 not enough: R2", "1 still open: R3", "1 enough: R1"]);
  expect(screen.getByRole("link", { name: "Samples of the external auditor" })).toBeTruthy(); // the index
});

it("has no section for samples without one", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  await screen.findByRole("heading", { name: "Recurring records (last 12 months)" });
  expect(screen.queryByText("Samples of the external auditor")).toBeNull();
});

const readings = { readings: 340, failed: 4, empty: 0, to_judge: 0, first_at: "2025-12-01T06:00:00Z", last_at: "2026-11-23T06:00:00Z", gap_from: "2026-03-01T06:00:00Z", gap_until: "2026-03-08T06:00:00Z", stretches: 12,
  failures: [{ since: "2026-05-01T06:00:00Z", until: "2026-05-03T06:00:00Z" }, { since: "2026-11-22T06:00:00Z", until: null }] };
const overPeriod = (months: number, found: object | null = readings) => ({ ...dossier, period: { months, since: "2025-11-23", controls: 1, read: found ? 1 : 0, failed: found ? 1 : 0 },
  requirements: dossier.requirements.map((r) => ({ ...r, controls: r.controls.map((c) => ({ ...c, readings: found })) })) });

it("says how each automated control did over the period, and changes the period", async () => {
  const requests = stubApi({ [`GET ${url}`]: [[200, overPeriod(12)], [200, overPeriod(3, null)]] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  expect(await screen.findByText("In the last 12 months, Grulla read 1 of 1 automated control behind these measures. 1 failed at some point.")).toBeTruthy();
  expect(screen.getByText("Read 340 times in the period, from 1 Dec 2025 to 23 Nov 2026. 4 readings failed, in 12 stretches: 10 earlier, 1 May 2026 to 3 May 2026 and since 22 Nov 2026. Longest time without a reading: 7 days, from 1 Mar 2026 to 8 Mar 2026.")).toBeTruthy();
  expect(screen.getByText(/^1 implemented measure with a control that failed at some point/).parentElement?.textContent).toContain("op.acc.6");
  fireEvent.change(screen.getByLabelText("Period"), { target: { value: "3" } });
  expect(await screen.findByText("No reading in the last 3 months.")).toBeTruthy();
  expect(requests.filter((r) => r.url.includes("/dossier")).map((r) => new URL(r.url).search)).toEqual(["?months=12", "?months=3"]);
});
