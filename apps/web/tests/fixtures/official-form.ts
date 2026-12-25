import type { FormRecord, OfficialForm } from "../../src/lib/api/forms";

/** A small invented form (official-forms spec): two tables, one pointing to the other. */
export const form = {
  id: "synthetic.form", title_es: "Registro sintético", title_en: "Synthetic register", sources: [], package: {}, bring_in: { supplier: [], contract: [] },
  options: { country: [{ code: "x:ES", es: null, en: null }], activity: [{ code: "x:1", es: null, en: "clearing" }] },
  tables: [
    { code: "T.01", title_es: "Proveedores", title_en: "Providers", requirement: "anx.t01", columns: [
      { code: "c1", title_es: "Código", title_en: "Code", type: "text", key: true },
      { code: "c2", title_es: "Razón social", title_en: "Legal name", type: "text", required: true },
      { code: "c3", title_es: "País", title_en: "Country", type: "choice", options: "country" },
      { code: "c4", title_es: "Matriz", title_en: "Parent", type: "reference", table: "T.01", field: "c1" },
      { code: "c5", title_es: "Actividad", title_en: "Activity", type: "choice", options: "activity" }] },
    { code: "T.02", title_es: "Acuerdos", title_en: "Agreements", requirement: "anx.t02", columns: [
      { code: "c1", title_es: "Proveedor", title_en: "Provider", type: "reference", table: "T.01", field: "c1", key: true },
      { code: "c2", title_es: "País del proveedor", title_en: "Provider's country", type: "choice", options: "country", via: "c1", field: "c3" },
      { code: "c3", title_es: "Coste", title_en: "Cost", type: "money" },
      { code: "c4", title_es: "Fecha", title_en: "Date", type: "date", required_when: [{ column: "c3", values: [], negated: true }] }] },
  ],
} as unknown as OfficialForm;

export const row = { id: "r1", table: "T.01", version: 3, values: { c2: "Nube Ejemplo", c5: "x:1" }, shown: { c2: "Nube Ejemplo", c5: "x:1" }, origin: "supplier" as const, origin_name: "Nube Ejemplo", recorded_at: "2026-12-24T10:00:00Z" };
export const blocked: FormRecord = { rows: [row], findings: [
  { table: "T.01", problem: "missing", blocking: true, row_id: "r1", column: "c1" }, { table: "T.02", problem: "missing", blocking: false, row_id: "r9", column: "c4" }] };
