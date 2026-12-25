import type { AuthorityReport, ReportSet } from "../../src/lib/api/authority-reports";

/** A small invented report (incident-reports spec) with two stages and one field of each type. */
const at = { sheet: "S", column: "A" };
export const set = {
  options: {
    stage: [{ code: "first", es: "Primer aviso", en: "First notice" }, { code: "last", es: "Informe final", en: "Final report" }],
    kind: [{ code: "attack", es: "Ataque", en: "Attack" }, { code: "other", es: "Otros", en: "Other" }],
    currency: [{ code: "EUR", es: null, en: null }],
  },
  reports: [{
    id: "synthetic", about: "incident", title_es: "Informe sintético", title_en: "Synthetic report", stages: ["first", "last"], stage_field: "1.1",
    workbook: { authority: "Autoridad", title: "Plantilla.xlsx", url: "https://authority.example/Plantilla.xlsx", sha256: "0", code_row: 2, first_row: 4 },
    groups: [
      { requirement: "anx1", title_es: "Entidad", title_en: "Entity", fields: [
        { ...at, code: "1.1", title_es: "Tipo de informe", title_en: "Type of report", type: "choice", options: "stage", required_in: ["first", "last"] },
        { ...at, code: "1.2", title_es: "Nombre", title_en: "Name", type: "text", required_in: ["first", "last"] },
        { ...at, code: "1.3", title_es: "Código LEI", title_en: "LEI code", type: "lei" },
        { ...at, code: "1.4", title_es: "Moneda", title_en: "Currency", type: "choice", options: "currency" },
        { ...at, code: "1.5", title_es: "Detección", title_en: "Detection", type: "datetime", required_in: ["first"] }] },
      { requirement: "anx2", title_es: "Causas", title_en: "Causes", fields: [
        { ...at, code: "2.1", title_es: "Tipo", title_en: "Kind", type: "choices", options: "kind", required_in: ["last"] },
        { ...at, code: "2.2", title_es: "Cuáles", title_en: "Which", type: "long_text", required_in: ["last"], note_es: "si hay otros", note_en: "if there are others", when: [{ field: "2.1", values: ["other"] }] },
        { ...at, code: "2.3", title_es: "Duración", title_en: "Duration", type: "duration", required_in: ["last"] },
        { ...at, code: "2.4", title_es: "Pérdidas", title_en: "Losses", type: "money" },
        { ...at, code: "2.5", title_es: "Clientes afectados", title_en: "Clients affected", type: "percent" }] },
    ],
  }],
} as unknown as ReportSet;

export const report: AuthorityReport = {
  id: "rep1", framework_key: "synthetic", report: "synthetic", incident_id: "inc1", incident_title: "Caída del portal", stage: "first", missing: 1, missing_fields: ["1.2"], version: 3,
  answers: { "1.1": "first", "1.5": "2026-12-24T08:30:17Z" }, created_at: "2026-12-24T09:00:00Z", recorded_at: "2026-12-24T09:05:00Z",
};
export const offer = { framework_key: "synthetic", framework_name: "Marco sintético", report: "synthetic", about: "incident" as const, title_es: "Informe sintético", title_en: "Synthetic report" };
