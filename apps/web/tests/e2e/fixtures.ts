import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

/** One name per region, nothing outside them and no skipped heading level (issue 664): axe calls these
 *  moderate best practices, so a suite that keeps only serious faults would let them through. */
const STRUCTURE = ["region", "landmark-unique", "heading-order"];

/** The rules a console page breaks: the serious ones, and every fault in its structure. */
export async function axeFaults(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "best-practice"]).analyze();
  return violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "") || STRUCTURE.includes(v.id)).map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

/** A synthetic dossier for e2e routes that need one without a recorded catalog. */
export const dossier = {
  framework_key: "synthetic_alpha", framework_name: "Synthetic framework", framework_version: "1", catalog_version: "a".repeat(64),
  generated_at: "2026-11-23T12:00:00Z", statement: "Not a certification", signer: { name: null, role: null, date: null, signature: null },
  summary: {
    counts: { key: "synthetic_alpha", name: "Synthetic", total: 3, assessed: 1, implemented: 1, partial: 0, not_implemented: 0, not_applicable: 0, to_confirm: 0,
      has_axes: false, scope_defined: false, review_on: null, overdue: 0, unowned_open: 0, open_by_owner: {}, last_assessed_at: null },
    review: null,
    corrective_actions: [{ id: "a1", title: "Activar el segundo factor en todas las cuentas de administración del inquilino", detail: "", requirement_code: "m.cat",
      created_at: "2026-11-20T08:00:00Z", status: "done", owner_user_id: null, due_on: "2026-12-01",
      history: [{ status: "done", owner_user_id: null, due_on: "2026-12-01", note: "Activado y comprobado.", recorded_by: "u1", recorded_at: "2026-11-22T08:00:00Z" }] }],
    routines: { policies_due: 0, policies_unapproved: 1, access_reviews_overdue: 0, trainings_unclosed: 0, incident_clocks_overdue: 0, suppliers_due: 0, suppliers_unreviewed: 1, supplier_documents_due: 0 },
  },
  applicability: [{ code: "m.cat", title_es: "Medida sintética con un título bastante largo para comprobar el ajuste", decision: "applies", decided_by_person: true,
    rule: null, level: null, justification: "Aplica a todos los sistemas del alcance declarado por la organización.", implementation: "implemented" }],
  groups_es: [{ prefix: "m", title: "Medidas sintéticas", title_en: null }],
  requirements: [{ code: "m.cat", title_es: "Medida sintética", title_en: null, source: "https://example.test", decision: "applies", implementation: "implemented", justification: "", has_evidence: true,
    controls: [{ key: "ctl.paper", title_es: "Política", title_en: "Policy", manual: true, observed_status: "manual", review: null,
      evidence: [{ title: "Política de seguridad", statement: "Aprobada por el comité.", reference_url: "https://intranet.example.test/politicas/seguridad-de-la-informacion-v2.pdf",
        collected_at: "2026-11-22T08:00:00Z", source_type: "user", file_name: null, sha256: null, scan_status: null }], evidence_total: 1 }] }],
  routines: { policies: [], access_reviews: [], trainings: [], incidents: [], suppliers: [{ id: "s1", name: "Proveedor de nube con un nombre bastante largo", service: "Alojamiento", criticality: "critical",
    contracts: 1, certificates: 0, expired: 1, last_review: null, next_review_on: null }] },
};
