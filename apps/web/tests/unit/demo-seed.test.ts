import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import contract from "@/lib/api/openapi.json";
import starter from "@/content/supplier-questionnaire-starter.json";
import demo from "../../scripts/demo/data.json";

// The demo seed (docs/runbooks/demo.md) talks to the real API; a required field added to a
// request body must fail here, not in a live demo (#342: scopes became required).
type Schema = { required?: string[]; properties?: Record<string, { enum?: string[]; $ref?: string; items?: { $ref?: string }; minimum?: number; maximum?: number; maxLength?: number }>; enum?: string[] };
const schemas = (contract as unknown as { components: { schemas: Record<string, Schema> } }).components.schemas;

function conforms(body: Record<string, unknown>, name: string) {
  const schema = schemas[name]!;
  expect(Object.keys(body).filter((k) => !(k in (schema.properties ?? {})))).toEqual([]);
  expect((schema.required ?? []).filter((k) => !(k in body))).toEqual([]);
}

it("sends the API token body the contract requires, scopes included", () => {
  conforms(demo.api_token, "TokenIn");
  const scopes = schemas[schemas.TokenIn!.properties!.scopes!.items!.$ref!.split("/").pop()!]!.enum!;
  expect(demo.api_token.scopes.every((s) => scopes.includes(s))).toBe(true);
  expect(demo.api_token.scopes).toEqual(["evidence:write"]); // the seed then ingests evidence with it
  const seed = readFileSync(join(__dirname, "../../scripts/demo-seed.ts"), "utf8");
  expect(seed).toMatch(/call\(api, "POST", `\$\{o\}\/api-tokens`, demo\.api_token\)/);
});

it("sends supplier bodies the contract accepts", () => {
  for (const s of demo.suppliers) {
    conforms(s.profile, "SupplierIn");
    for (const d of s.documents) {
      const sent = Object.fromEntries(Object.entries(d).filter(([k]) => k !== "starts_days_ago" && k !== "ends_in_days")); // the seed turns them into dates
      conforms({ ...sent, starts_on: "2026-01-01", expires_on: "2026-12-31" }, "SupplierDocumentIn");
    }
    const a = s.assessment;
    if (a.answers) {
      expect(a.answers.map((x) => x.question)).toEqual(starter.questions.map((_, i) => i + 1)); // one answer per question of the template it sends
      conforms({ token: "", ...a.respondent, answers: a.answers }, "SubmitIn");
      conforms({ ...a.evaluation, reviewed_on: "2026-01-01" }, "SupplierEvaluationIn");
    }
    if (s.review) conforms({ ...s.review, reviewed_on: "2026-01-01" }, "SupplierReviewIn");
  }
});

it("sends internal audit bodies the contract accepts", () => {
  for (const a of demo.audits) {
    conforms({ ...a.plan, planned_on: "2026-01-01", frameworks: ["ens_rd311_2022"] }, "AuditNewIn");
    for (const f of a.findings) conforms(Object.fromEntries(Object.entries(f).filter(([k]) => k !== "action_in_days")), "AuditFindingIn"); // the seed turns it into a date
    if (a.report) conforms({ ...a.report, finished_on: "2026-01-01" }, "AuditReportIn");
  }
  const { plan, findings, report, next_audit } = demo.external_audit;
  conforms({ ...plan, planned_on: "2026-01-01", frameworks: ["ens_rd311_2022"] }, "AuditNewIn");
  for (const { finding, cause, check } of findings) {
    conforms(finding, "AuditFindingIn");
    conforms({ cause }, "FindingCauseIn");
    if (check) conforms(check, "FindingCheckIn");
  }
  conforms({ ...report, finished_on: "2026-01-01", certificate_until: "2027-01-01" }, "AuditReportIn");
  conforms({ ...next_audit, planned_on: "2026-06-01" }, "NextAuditIn");
});

it("sends business continuity bodies the contract accepts", () => {
  for (const c of demo.continuity) {
    conforms(c.service, "ContinuityIn");
    if (c.approval) conforms({ ...c.approval, version_id: crypto.randomUUID(), approved_on: "2026-01-01" }, "ContinuityApprovalIn");
    for (const x of c.tests) conforms({ ...Object.fromEntries(Object.entries(x).filter(([k]) => k !== "days_ago")), tested_on: "2026-01-01" }, "ContinuityTestIn"); // the seed turns it into a date
  }
});

it("sends objective and meeting bodies the contract accepts", () => {
  for (const { value, ...rest } of demo.objectives) {
    const goal = Object.fromEntries(Object.entries(rest).filter(([k]) => k !== "due_in_days"));
    conforms({ ...goal, due_on: "2027-01-01", framework_key: goal.source === "manual" ? null : "ens_rd311_2022" }, "ObjectiveIn");
    if (value !== undefined) conforms({ value, measured_on: "2026-01-01" }, "MeasurementIn");
  }
  conforms(demo.committee, "CommitteeIn");
  conforms({ ...demo.management_review, held_on: "2026-01-01", committee_id: "c", attendees: demo.committee.members }, "MeetingIn");
  for (const d of demo.decisions) conforms(Object.fromEntries(Object.entries(d).filter(([k]) => k !== "action_in_days")), "MeetingDecisionIn"); // the seed turns it into a date
});

it("sends task bodies the contract accepts", () => {
  const seeds = new Set(["mine", "starts_in_days", "due_in_days"]); // the seed turns them into a person and dates
  for (const task of demo.plan.tasks) conforms({ ...Object.fromEntries(Object.entries(task).filter(([k]) => !seeds.has(k))), owner_user_id: null, starts_on: null, due_on: "2026-12-31" }, "NewTaskIn");
});

it("sends an ingestion body the contract accepts", () => {
  conforms({ ...demo.evidence, external_id: "demo-2026-11-23" }, "IngestIn");
});

it("sends privacy bodies the contract accepts", () => {
  const without = (body: object, ...keys: string[]) => Object.fromEntries(Object.entries(body).filter(([k]) => !keys.includes(k)));
  const { profile, processing, activities, requests, breach } = demo.privacy;
  conforms(profile, "PrivacyProfileIn");
  conforms({ ...processing, document_id: null }, "SupplierProcessingIn");
  for (const a of activities) {
    conforms({ ...without(a, "suppliers", "screening", "assessment"), supplier_ids: [] }, "ActivityIn");
    if (a.screening) conforms(a.screening, "ImpactScreeningIn");
    if (a.assessment) conforms(a.assessment, "ImpactAssessmentIn");
  }
  for (const r of requests) {
    conforms({ ...without(r, "received_days_ago", "answer"), received_on: "2026-01-01" }, "PrivacyRequestIn");
    if (r.answer) conforms({ ...without(r.answer, "days_ago"), kind: "answered", happened_on: "2026-01-02" }, "RequestEntryIn");
  }
  conforms(breach, "BreachIn");
});
