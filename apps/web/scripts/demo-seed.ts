/**
 * Seeds a realistic demo organization in the LOCAL development stack, through the public API only
 * (no database writes), for sales demos and pilot sessions. Content lives in scripts/demo/data.json.
 *
 * Needs the local stack (fake Cognito on :9000, API on :8000, web on :3000) with draft packs
 * visible. Usage: npx -y node@22 scripts/demo-seed.ts [http://localhost:3000]
 */
import { readFileSync } from "node:fs";
import { chromium, type APIRequestContext } from "@playwright/test";

const base = process.argv[2] ?? "http://localhost:3000";
if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(base)) throw new Error("demo-seed only runs against a local stack");
const demo = JSON.parse(readFileSync(new URL("./demo/data.json", import.meta.url), "utf8"));
const starter = JSON.parse(readFileSync(new URL("../src/content/supplier-questionnaire-starter.json", import.meta.url), "utf8"));
const FRAMEWORK = "ens_rd311_2022";

async function call(api: APIRequestContext, method: "GET" | "POST" | "PUT", path: string, data?: unknown, expected = [200, 201]) {
  const response = await api.fetch(`${base}${path}`, { method, data, headers: { Origin: base } });
  if (!expected.includes(response.status())) throw new Error(`${method} ${path} -> ${response.status()} ${await response.text()}`);
  return response.status() === 204 ? null : response.json();
}

// The same override the Playwright configs read, for machines with their own Chromium.
const browser = await chromium.launch(process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {});
const page = await (await browser.newContext()).newPage();
await page.goto(`${base}/auth/login?via=email&return_to=/app`);
await page.locator("input[name=email]").fill(demo.owner);
await page.locator("input[name=code]").fill("123456");
await page.getByRole("button").click();
await page.waitForURL(`${base}/app**`);
const api = page.request;

const org = (await call(api, "POST", "/api/v1/orgs", { name: demo.organization })).id as string;
const o = `/api/v1/orgs/${org}`;
const f = `${o}/frameworks/${FRAMEWORK}`;

// Scope: the middle level of every axis the pack declares.
const register = await call(api, "GET", `${f}/register`);
const axisValues: Record<string, string | Record<string, string>> = {};
for (const [axis, d] of Object.entries(register.axes as Record<string, { keys: string[]; levels: string[] }>)) {
  const level = d.levels[Math.floor(d.levels.length / 2)]!;
  axisValues[axis] = d.keys.length ? Object.fromEntries(d.keys.map((k) => [k, level])) : level;
}
await call(api, "POST", `${f}/scope`, { axis_values: axisValues });

// Self-assessment: a realistic spread over the first measures.
const today = new Date().toISOString().slice(0, 10);
const codes = (register.items as { code: string }[]).map((i) => i.code).slice(0, demo.assessed);
for (const [i, code] of codes.entries()) {
  const state = i % 10 === 9 ? "not_applicable" : i % 5 === 4 ? "not_implemented" : i % 4 === 3 ? "partially_implemented" : "implemented";
  await call(api, "POST", `${f}/register/${encodeURIComponent(code)}`, {
    applicability: state === "not_applicable" ? "not_applicable" : "applies",
    implementation: state === "not_applicable" ? "not_implemented" : state,
    regularly_reviewed: state === "implemented",
    justification: state === "not_applicable" ? demo.justification : demo.justification_applies,
    performed_by: demo.assessor, performed_on: today, notes: demo.notes,
  });
}
await call(api, "POST", `${f}/assessment-reviews`, { ...demo.review, reviewed_on: today });

for (const p of demo.policies) {
  const policy = await call(api, "POST", `${o}/policies`, { title: p.title, location_url: p.location_url, review_months: p.review_months });
  if (p.version) await call(api, "POST", `${o}/policies/${policy.id}/approvals`, { version: p.version, approver_name: p.approver_name, approved_on: today });
}

const ar = demo.access_review;
const review = await call(api, "POST", `${o}/access-reviews`, { title: ar.title, system: ar.system, accounts: ar.accounts.map(([account, detail]: string[]) => ({ account, detail })) });
for (const entry of review.entries) {
  await call(api, "POST", `${o}/access-reviews/${review.id}/decisions`, { entry_id: entry.id, decision: ar.revoke.includes(entry.account) ? "revoke" : "keep", note: "" });
}
await call(api, "POST", `${o}/access-reviews/${review.id}/close`);

const tr = demo.training;
const closes = new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10);
const campaign = await call(api, "POST", `${o}/training-campaigns`, { title: tr.title, material_url: tr.material_url, closes_on: closes });
const token = new URL(campaign.link).hash.replace("#token=", "");
for (const [full_name, email] of tr.people) await call(api, "POST", "/api/v1/training/acknowledge", { token, full_name, email });
await call(api, "POST", `${o}/training-campaigns/${campaign.id}/close`);

// People, a guided training still open with someone missing, and what an employee reported.
const guided = demo.guided_training;
await call(api, "POST", `${o}/training-people`, { people: guided.people });
const open = await call(api, "POST", `${o}/training-campaigns`, { title: guided.title, guides: guided.guides, audience: "everyone", remind: "monthly", closes_on: closes });
const openToken = new URL(open.link).hash.replace("#token=", "");
for (const { full_name, email, answers } of guided.answered) await call(api, "POST", "/api/v1/training/acknowledge", { token: openToken, full_name, email, answers });
const reports = await call(api, "POST", `${o}/employee-reports/link`);
await call(api, "POST", "/api/v1/employee-reports", { token: new URL(reports.url).hash.replace("#token=", ""), noticed_at: new Date(Date.now() - 3_600_000).toISOString(), ...demo.employee_report });

const inc = demo.incident;
const incident = await call(api, "POST", `${o}/incidents`, { title: inc.title, aware_at: new Date(Date.now() - inc.hours_ago * 3_600_000).toISOString(), significant: false, personal_data: true });
await call(api, "POST", `${o}/incidents/${incident.id}/updates`, { kind: "note", note: inc.note });

const daysFromNow = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);
const supplierIds: Record<string, string> = {};
const named: Record<string, string> = { [`incident:${inc.title}`]: incident.id }; // what the links below name
const { title, intro, questions } = starter;
const questionnaire = await call(api, "POST", `${o}/supplier-questionnaires`, { title, intro, questions });
for (const s of demo.suppliers) {
  const supplier = await call(api, "POST", `${o}/suppliers`, s.profile);
  supplierIds[s.profile.name] = named[`supplier:${s.profile.name}`] = supplier.id;
  for (const { starts_days_ago, ends_in_days, ...document } of s.documents) {
    const added = await call(api, "POST", `${o}/suppliers/${supplier.id}/documents`, { ...document, starts_on: daysFromNow(-starts_days_ago), expires_on: daysFromNow(ends_in_days) });
    if (document.kind === "contract") {
      const contract = added.documents.find((d: { kind: string }) => d.kind === "contract").id;
      await call(api, "PUT", `${o}/suppliers/${supplier.id}/processing`, { ...demo.privacy.processing, document_id: contract });
    }
  }
  if (s.review) await call(api, "POST", `${o}/suppliers/${supplier.id}/reviews`, { ...s.review, reviewed_on: today });
  const a = s.assessment;
  const assessment = await call(api, "POST", `${o}/suppliers/${supplier.id}/assessments`, { questionnaire_id: questionnaire.id, answer_by: daysFromNow(a.answer_in_days) });
  if (!a.answers) continue;
  await call(api, "POST", "/api/v1/supplier-assessment/answers", { token: new URL(assessment.link).hash.replace("#token=", ""), ...a.respondent, answers: a.answers });
  await call(api, "POST", `${o}/supplier-assessments/${assessment.id}/evaluations`, { ...a.evaluation, reviewed_on: today });
  const { due_in_days, ...followup } = a.followup;
  await call(api, "POST", `${o}/suppliers/${supplier.id}/followups`, { ...followup, assessment_id: assessment.id, due_on: daysFromNow(due_in_days) });
}

for (const a of demo.audits) {
  const audit = await call(api, "POST", `${o}/internal-audits`, { ...a.plan, planned_on: daysFromNow(a.planned_in_days), frameworks: [FRAMEWORK] });
  const url = `${o}/internal-audits/${audit.id}`;
  for (const { action_in_days, ...finding } of a.findings) {
    const { findings } = await call(api, "POST", `${url}/findings`, finding);
    if (action_in_days) await call(api, "POST", `${url}/findings/${findings.at(-1).id}/action`, { framework_key: FRAMEWORK, due_on: daysFromNow(action_in_days) });
  }
  if (a.report) await call(api, "POST", `${url}/conclude`, { ...a.report, finished_on: today });
}

// The certification body's audit, its nonconformities followed up, and the next one on the plan's date (external-audits spec).
{
  const x = demo.external_audit;
  const audit = await call(api, "POST", `${o}/internal-audits`, { ...x.plan, planned_on: daysFromNow(-x.finished_days_ago), frameworks: [FRAMEWORK] });
  const url = `${o}/internal-audits/${audit.id}`;
  for (const { finding, cause, correction, check } of x.findings) {
    const one = `${url}/findings/${(await call(api, "POST", `${url}/findings`, finding)).findings.at(-1).id}`;
    await call(api, "POST", `${one}/cause`, { cause });
    const { findings } = await call(api, "POST", `${one}/action`, { framework_key: FRAMEWORK, due_on: daysFromNow(7) });
    await call(api, "POST", `${f}/corrective-actions/${findings.at(-1).action.id}/close`, { outcome: "done", note: correction });
    if (check) await call(api, "POST", `${one}/check`, check);
  }
  await call(api, "POST", `${url}/conclude`, { ...x.report, finished_on: daysFromNow(-x.finished_days_ago), certificate_until: daysFromNow(x.certificate_in_days),
    next_audit: { ...x.next_audit, planned_on: daysFromNow(demo.plan.audit_in_days) } });
}

for (const c of demo.continuity) {
  const service = await call(api, "POST", `${o}/continuity`, c.service);
  named[`continuity:${c.service.name}`] = service.id;
  if (c.approval) await call(api, "POST", `${o}/continuity/${service.id}/approvals`, { ...c.approval, version_id: service.version_id, approved_on: today });
  for (const { days_ago, ...test } of c.tests) await call(api, "POST", `${o}/continuity/${service.id}/tests`, { ...test, tested_on: daysFromNow(-days_ago) });
}

for (const a of demo.assets) named[`asset:${a.name}`] = (await call(api, "POST", `${o}/assets`, a)).id;
await call(api, "POST", `${o}/assets/reviews`, { ...demo.asset_review, reviewed_on: today });
for (const [from_kind, from, to_kind, to] of demo.links) {
  await call(api, "POST", `${o}/record-links`, { from_kind, from_id: named[`${from_kind}:${from}`], to_kind, to_id: named[`${to_kind}:${to}`], linked: true });
}

for (const { due_in_days, value, ...goal } of demo.objectives) {
  const objective = await call(api, "POST", `${o}/objectives`, { ...goal, due_on: daysFromNow(due_in_days), framework_key: goal.source === "manual" ? null : FRAMEWORK });
  if (value !== undefined) await call(api, "POST", `${o}/objectives/${objective.id}/measurements`, { value, measured_on: today });
}

const committee = await call(api, "POST", `${o}/committees`, demo.committee);
const sitting = await call(api, "POST", `${o}/meetings`, { ...demo.management_review, held_on: today, committee_id: committee.id, attendees: demo.committee.members });
for (const { action_in_days, ...decision } of demo.decisions) {
  const { decision_rows } = await call(api, "POST", `${o}/meetings/${sitting.id}/decisions`, decision);
  if (action_in_days) await call(api, "POST", `${o}/meetings/${sitting.id}/decisions/${decision_rows.at(-1).id}/action`, { framework_key: FRAMEWORK, due_on: daysFromNow(action_in_days) });
}

const privacy = demo.privacy;
await call(api, "PUT", `${o}/privacy/profile`, privacy.profile);
for (const { suppliers, screening, assessment, ...fields } of privacy.activities) {
  const activity = await call(api, "POST", `${o}/privacy/activities`, { ...fields, supplier_ids: suppliers.map((name: string) => supplierIds[name]) });
  if (screening) await call(api, "POST", `${o}/privacy/activities/${activity.id}/impact/screenings`, screening);
  if (assessment) await call(api, "POST", `${o}/privacy/activities/${activity.id}/impact/assessments`, assessment);
}
for (const { received_days_ago, answer, ...fields } of privacy.requests) {
  const request = await call(api, "POST", `${o}/privacy/requests`, { ...fields, received_on: daysFromNow(-received_days_ago) });
  if (answer) await call(api, "POST", `${o}/privacy/requests/${request.id}/entries`, { kind: "answered", happened_on: daysFromNow(-answer.days_ago), outcome: answer.outcome, note: answer.note });
}
await call(api, "PUT", `${o}/incidents/${incident.id}/breach`, privacy.breach);
// The plan: an audit date, measures given to a person and general tasks (work-plan spec).
const me = (await call(api, "GET", "/api/v1/me")).id as string;
const { assign, audit_in_days, tasks } = demo.plan;
await call(api, "POST", `${f}/goal`, { followed: true, audit_on: daysFromNow(audit_in_days) });
const given = (register.items as { code: string }[]).slice(assign.from, assign.from + assign.count).map((i) => i.code);
await call(api, "POST", `${f}/assignments`, { requirement_codes: given, owner_user_id: me, due_on: daysFromNow(assign.due_in_days) });
for (const { mine, starts_in_days, due_in_days, ...task } of tasks) {
  await call(api, "POST", `${o}/tasks`, { ...task, owner_user_id: mine ? me : null, starts_on: starts_in_days === undefined ? null : daysFromNow(starts_in_days), due_on: daysFromNow(due_in_days) });
}

const apiToken = await call(api, "POST", `${o}/api-tokens`, demo.api_token); // a unit test checks it against TokenIn
const ingest = await api.fetch(`${base}/api/v1/ingest/evidence`, { method: "POST", headers: { Authorization: `Bearer ${apiToken.token}` }, data: { ...demo.evidence, external_id: `demo-${today}` } });
if (![200, 201, 422].includes(ingest.status())) throw new Error(`ingest -> ${ingest.status()}`);

await browser.close();
console.log(`Demo organization "${demo.organization}" ready: ${base}/app/org?org=${org} (sign in as ${demo.owner}, code 123456)`);
