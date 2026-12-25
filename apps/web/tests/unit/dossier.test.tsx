// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DossierView } from "@/components/dossier-view";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const auditor = { organization_id: "primary", organization_name: "Synthetic Team", role: "auditor" as const, access_expires_on: "2027-01-01", closure_erase_after: null };
const url = "/api/v1/orgs/primary/frameworks/ens/dossier";
const dossier = {
  framework_key: "ens", framework_name: "ENS · RD 311/2022", framework_version: "draft6", catalog_version: "abc123", generated_at: "2026-11-23T12:00:00Z",
  statement: "Not a certification", signer: { name: null, role: null, date: null, signature: null },
  summary: {
    counts: { key: "ens", name: "ENS", total: 73, assessed: 10, implemented: 6, partial: 2, not_implemented: 1, not_applicable: 1, has_axes: true, scope_defined: true,
      review_on: null, overdue: 2, unowned_open: 0, open_by_owner: {}, last_assessed_at: null },
    review: { reviewer_name: "Ana Pérez", reviewer_role: "Responsable de seguridad", reviewed_on: "2026-11-20", conclusions: "Avance correcto.", corrective_actions: "", recorded_by: "u1", recorded_at: "2026-11-20T10:00:00Z" },
    corrective_actions: [{ id: "a1", title: "Activar MFA", detail: "", requirement_code: "R1", created_at: "2026-11-20T10:00:00Z", status: "done", owner_user_id: null, due_on: "2026-12-01",
      history: [{ status: "done", owner_user_id: null, due_on: "2026-12-01", note: "Activado en todas las cuentas", recorded_by: "u1", recorded_at: "2026-11-28T10:00:00Z" }] }],
    routines: { policies_due: 1, policies_unapproved: 0, access_reviews_overdue: 0, trainings_unclosed: 0, incident_clocks_overdue: 0, suppliers_due: 0, suppliers_unreviewed: 1, supplier_documents_due: 0, audits_due: 0, audit_findings_without_action: 1, continuity_unapproved: 1, continuity_reviews_due: 0, continuity_untested: 0, continuity_tests_due: 0, risk_reviews_due: 0, register_risks_due: 0, register_risks_unevaluated: 2, privacy_requests_overdue: 0, privacy_register_due: 0, impact_assessments_undecided: 0, breaches_undocumented: 0 },
  },
  applicability: [{ code: "op.acc.6", title_es: "Mecanismo de autenticación", decision: "applies", decided_by_person: true, rule: null, level: null, justification: "Usuarios internos.", implementation: "implemented" }],
  requirements: [{ code: "op.acc.6", title_es: "Mecanismo de autenticación", title_en: null, source: "https://example.test", decision: "applies", implementation: "implemented", justification: "",
    controls: [{ key: "ctl.admin_mfa", title_es: "MFA de administradores", title_en: "Administrator MFA", manual: false, observed_status: "pass", review: null,
      evidence: [{ title: "Prueba de restauración", statement: "Restauración correcta.", reference_url: "https://ci.example.test/run/1", collected_at: "2026-11-22T08:00:00Z", source_type: "api" }] }] }],
  routines: { processing_activities: [], privacy_requests: [], policies: [], access_reviews: [], trainings: [], incidents: [], objectives: [], meetings: [], continuity: [{ id: "c1", version_id: "v1", created_at: "2026-10-01T00:00:00Z", name: "Tienda en línea", purpose: "Vender", impact_4h: "low", impact_1d: "moderate", impact_3d: "severe", impact_1w: "severe",
    tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 90, depends_on: "", leader: "Marta Ejemplo", plan: "Restaurar la copia.", plan_url: null, review_months: 12, test_months: 6, ended_on: null, approval: null, next_review_on: null, next_test_on: "2027-05-05",
    last_test: { id: "t1", tested_on: "2026-11-05", kind: "restore", scenario: "Copia del lunes", outcome: "with_problems", recovery_minutes: 600, data_loss_minutes: 60, improvements: "Automatizar", rto_minutes: 480, rpo_minutes: 90, recorded_at: "2026-11-05T00:00:00Z" } }], audits: [{ id: "a1", title: "Control de accesos", scope: "Altas y bajas", criteria: "Política de accesos", frameworks: [], auditor: "", planned_on: "2026-11-01", cancelled_reason: "",
    created_at: "2026-10-01T00:00:00Z", major: 1, minor: 0, observations: 2, without_action: 1,
    report: { finished_on: "2026-11-05", auditor: "Marta Ejemplo", independence: "No administra los sistemas auditados.", conclusion: "Las bajas no se tramitan a tiempo.", report_url: null, recorded_at: "2026-11-05T00:00:00Z" } }],
    suppliers: [{ id: "s1", name: "Nube Ejemplo", service: "Correo", criticality: "critical", contracts: 1, certificates: 0, expired: 1,
    last_review: { reviewed_on: "2026-11-01", outcome: "with_measures", impact: "i", measures: "m", recorded_at: "2026-11-01T00:00:00Z" }, next_review_on: "2027-11-01" }],
    risks: [{ id: "r1", title: "Impago", category: "financial", above_appetite: true, evaluation: { treatment: "mitigate", evaluated_on: "2026-12-01", review_on: "2027-06-01" } },
      { id: "r2", title: "Multa", category: "legal", above_appetite: null, evaluation: null }],
    risk_analyses: [{ id: "a1", title: "ERP 2026", method_name: "Método", threats: 3, acceptance: { approver_name: "Marta Ruiz", accepted_on: "2026-12-01", review_on: "2027-12-01" } }] },
};

it("gathers the management summary, applicability and evidence by requirement", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const summary = await screen.findByRole("region", { name: "Resumen para dirección" });
  expect(within(summary).getByText("73")).toBeTruthy();
  expect(within(summary).getByText(/Ana Pérez \(Responsable de seguridad\), 20 de noviembre de 2026/)).toBeTruthy();
  expect(within(summary).getByText("1 política por revisar")).toBeTruthy();
  expect(within(summary).getByText(/Activar MFA · Hecha/).textContent).toContain("Activado en todas las cuentas");
  const evidence = screen.getByRole("region", { name: "Evidencias por requisito" });
  expect(within(evidence).getByText(/Comprobación superada/)).toBeTruthy();
  expect(within(evidence).getByText(/Enviada por una herramienta/)).toBeTruthy();
  expect(screen.getByText(/No es una certificación/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Imprimir o guardar en PDF" })).toBeTruthy();
});

it("reads in English, keeping official Spanish titles marked", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />, "en");
  expect(await screen.findByRole("region", { name: "Management summary" })).toBeTruthy();
  const title = screen.getByRole("region", { name: "Evidence by requirement" }).querySelector("h3 [lang='es']");
  expect(title?.textContent).toBe("Mecanismo de autenticación");
  expect(screen.getByText("Administrator MFA")).toBeTruthy();
});

it("shows the expected evidence of a requirement that has no controls yet, opened only while printing", async () => {
  const withEvidence = { ...dossier, requirements: [...dossier.requirements, { code: "org.1", title_es: "Política de seguridad", title_en: null, source: null, decision: "undecided", implementation: null, justification: "", controls: [],
    expected_evidence: { reviewed_by: null, items: [{ es: "Política aprobada por la dirección.", en: "Policy approved by management.", ref: { guide: "CCN-STIC 808", edition: "2026-04", section: "6.2.1 (org.1)", page: 18 } }] } }] };
  stubApi({ [`GET ${url}`]: [200, withEvidence] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidencias por requisito" });
  const disclosure = within(evidence).getByText("Política aprobada por la dirección.").closest("details")!;
  expect(disclosure.hasAttribute("open")).toBe(false);
  window.dispatchEvent(new Event("beforeprint"));
  expect(disclosure.hasAttribute("open")).toBe(true);
  window.dispatchEvent(new Event("afterprint"));
  expect(disclosure.hasAttribute("open")).toBe(false);
  expect(within(disclosure).getByText("Referencia: CCN-STIC 808 (abril de 2026), apartado 6.2.1 (org.1), pág. 18")).toBeTruthy();
});

it("lists the active suppliers with their last review and counts what is pending", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Nube Ejemplo")).closest("li")!;
  expect(item.textContent).toBe("Nube Ejemplo (Correo): criticidad: Crítica · 1 contrato y 0 certificados en vigor · 1 documento vencido · revisado el 1 nov 2026: Aceptable con medidas · próxima revisión: 1 nov 2027");
  expect(screen.getByText("1 proveedor sin ninguna revisión")).toBeTruthy();
});

it("lists the internal audits with who audited, their independence and the conclusion", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Control de accesos")).closest("li")!;
  expect(item.textContent).toBe("Control de accesos (Altas y bajas): terminada el 5 nov 2026; auditoría de Marta Ejemplo · independencia: No administra los sistemas auditados."
    + " · 1 mayor, 0 menores y 2 observaciones · 1 no conformidad sin acción correctoraLas bajas no se tramitan a tiempo.");
  expect(screen.getByText("1 no conformidad de auditoría sin acción correctora")).toBeTruthy();
});

it("lists each service with its objectives, approval and last test", async () => {
  stubApi({ [`GET ${url}`]: [200, dossier] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const item = (await screen.findByText("Tienda en línea")).closest("li")!;
  expect(item.textContent).toBe("Tienda en línea (Vender): recuperación en 8 horas, pérdida de datos máxima de 90 minutos · Sin aprobar · probado el 5 nov 2026: Funcionó con problemas · recuperado en 10 horas · pérdida de datos de 1 hora");
  expect(screen.getByText("1 servicio con la continuidad sin aprobar")).toBeTruthy();
});

it("names the evidence each manual review cites, and says when a review cites none (issue 321)", async () => {
  const review = { id: "r1", control_key: "ctl.paper", status: "pass" as const, rationale: "Acta.", valid_until: "2027-10-01", reviewed_by: "u1",
    reviewed_at: "2026-10-02T09:30:00Z", expired: false, evidence: [{ id: "e1", title: "Acta del comité", kind: "attestation", collected_at: "2026-10-01T10:00:00Z" }] };
  const paper = { key: "ctl.paper", title_es: "Política", title_en: "Policy", manual: true, observed_status: "manual", review, evidence: [] };
  const old = { ...paper, key: "ctl.old", title_es: "Antigua", review: { ...review, evidence: [] } };
  const withReviews = { ...dossier, requirements: [{ ...dossier.requirements[0]!, controls: [paper, old] }] };
  stubApi({ [`GET ${url}`]: [200, withReviews] });
  renderWithProviders(<DossierView org={auditor} frameworkKey="ens" />);
  const evidence = await screen.findByRole("region", { name: "Evidencias por requisito" });
  expect(within(evidence).getByText("Cita una evidencia: Acta del comité.")).toBeTruthy();
  expect(within(evidence).getByText("La revisión no cita evidencias.")).toBeTruthy();
});
