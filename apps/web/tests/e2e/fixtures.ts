import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { settled } from "@atesta/ui/e2e-polish";

/** One name per region, nothing outside them and no skipped heading level (issue 664): axe calls these
 *  moderate best practices, so a suite that keeps only serious faults would let them through. */
const STRUCTURE = ["region", "landmark-unique", "heading-order"];

/** The rules a console page breaks: the serious ones, and every fault in its structure. */
export async function axeFaults(page: Page): Promise<string[]> {
  await settled(page);
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "best-practice"]).analyze();
  return violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "") || STRUCTURE.includes(v.id)).map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

/** A synthetic dossier for e2e routes that need one without a recorded catalog. */
export const dossier = {
  framework_key: "synthetic_alpha", framework_name: "Synthetic framework", framework_version: "1", catalog_version: "a".repeat(64),
  generated_at: "2026-11-23T12:00:00Z", statement: "Not a certification", signer: { name: null, role: null, date: null, signature: null },
  summary: {
    counts: { key: "synthetic_alpha", name: "Synthetic", status: "released", total: 3, assessed: 1, implemented: 1, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 0,
      has_axes: false, scope_defined: false, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {}, last_assessed_at: null },
    review: null,
    corrective_actions: [{ id: "a1", title: "Activar el segundo factor en todas las cuentas de administración del inquilino", detail: "", requirement_code: "m.cat",
      created_at: "2026-11-20T08:00:00Z", status: "done", owner_user_id: null, due_on: "2026-12-01",
      history: [{ status: "done", owner_user_id: null, due_on: "2026-12-01", note: "Activado y comprobado.", recorded_by: "u1", recorded_at: "2026-11-22T08:00:00Z" }] }],
    routines: { policies_due: 0, policies_unapproved: 1, access_reviews_overdue: 0, trainings_unclosed: 0, incident_clocks_overdue: 0, suppliers_due: 0, suppliers_unreviewed: 1, supplier_documents_due: 0, audits_due: 0, audit_findings_without_action: 0, continuity_unapproved: 1, continuity_reviews_due: 0, continuity_untested: 0, continuity_tests_due: 0, risk_reviews_due: 0, register_risks_due: 0, register_risks_unevaluated: 0, privacy_requests_overdue: 0, privacy_register_due: 0, impact_assessments_undecided: 0, breaches_undocumented: 0 },
  },
  applicability: [{ code: "m.cat", title_es: "Measure sintética con un título bastante largo para comprobar el ajuste", decision: "applies", decided_by_person: true,
    rule: null, level: null, justification: "Aplica a todos los sistemas del alcance declarado por la organización.", implementation: "implemented" }],
  groups_es: [{ prefix: "m", title: "Medidas sintéticas", title_en: null }],
  requirements: [{ code: "m.cat", title_es: "Measure sintética", title_en: null, source: "https://example.test", decision: "applies", implementation: "implemented", justification: "", has_evidence: true,
    controls: [{ key: "ctl.paper", title_es: "Policy", title_en: "Policy", manual: true, observed_status: "manual", review: null,
      evidence: [{ title: "Security policy", statement: "Aprobada por el comité.", reference_url: "https://intranet.example.test/politicas/seguridad-de-la-informacion-v2.pdf",
        collected_at: "2026-11-22T08:00:00Z", source_type: "user", file_name: null, sha256: null, scan_status: null }], evidence_total: 1 }] }],
  routines: { processing_activities: [], privacy_requests: [], policies: [], access_reviews: [], trainings: [], incidents: [], objectives: [], meetings: [], continuity: [{ id: "c1", version_id: "v1", created_at: "2026-10-01T00:00:00Z", name: "Tienda en línea", purpose: "Vender", impact_4h: "low", impact_1d: "moderate", impact_3d: "severe", impact_1w: "severe",
    tolerated_minutes: 1440, rto_minutes: 480, rpo_minutes: 90, depends_on: "", leader: "Marta Ejemplo", plan: "Restaurar la copia.", plan_url: null, review_months: 12, test_months: 6, ended_on: null, approval: null, next_review_on: null, next_test_on: "2027-05-05",
    last_test: { id: "t1", tested_on: "2026-11-05", kind: "restore", scenario: "Copia del lunes", outcome: "with_problems", recovery_minutes: 600, data_loss_minutes: 60, improvements: "Automatizar", rto_minutes: 480, rpo_minutes: 90, recorded_at: "2026-11-05T00:00:00Z" } }], audits: [{ id: "a1", title: "Control de accesos", scope: "Altas y bajas", criteria: "Política de accesos", frameworks: [], auditor: "", planned_on: "2026-11-01", cancelled_reason: "",
    created_at: "2026-10-01T00:00:00Z", major: 1, minor: 0, observations: 2, without_action: 1,
    report: { finished_on: "2026-11-05", auditor: "Marta Ejemplo", independence: "No administra los sistemas auditados.", conclusion: "Las bajas no se tramitan a tiempo.", report_url: null, recorded_at: "2026-11-05T00:00:00Z" } }],
    suppliers: [{ id: "s1", name: "Proveedor de nube con un nombre bastante largo", service: "Alojamiento", criticality: "critical",
    contracts: 1, certificates: 0, expired: 1, last_review: null, next_review_on: null }], risk_analyses: [], risks: [] },
};
