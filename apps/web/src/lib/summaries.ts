import type { ApiToken } from "@/lib/api/tokens";
import type { RiskAnalysisSummary } from "@/lib/api/risk";
import type { RiskRegister } from "@/lib/api/risk-register";
import type { AccessReviewSummary, Incident, Policy, TrainingCampaign } from "@/lib/api/routines";
import type { AuditSummary } from "@/lib/api/audits";
import type { ContinuitySummary } from "@/lib/api/continuity";
import type { SupplierSummary } from "@/lib/api/suppliers";

/**
 * Executive summaries for records pages (ui-polish spec): counts from the list the page already
 * loads, so management reads the state without scanning rows. Dates compare as ISO days.
 */
export function policySummary(policies: Policy[], today: string) {
  const overdue = policies.filter((p) => p.latest && p.next_review_on && p.next_review_on < today).length;
  const unapproved = policies.filter((p) => !p.latest).length;
  return { total: policies.length, current: policies.length - overdue - unapproved, overdue, unapproved, changed: policies.filter(hasUnapprovedChanges).length };
}

/** A text newer than the approved one: the approved version stays in force meanwhile (written-policies spec). */
export function hasUnapprovedChanges(policy: Pick<Policy, "latest" | "text_number">): boolean {
  return Boolean(policy.latest && policy.text_number && policy.latest.text_number !== policy.text_number);
}

export function reviewSummary(reviews: AccessReviewSummary[], today: string) {
  const open = reviews.filter((r) => !r.closed_at);
  return {
    total: reviews.length, open: open.length, closed: reviews.length - open.length,
    pending: open.reduce((n, r) => n + r.pending, 0),
    late: open.filter((r) => r.due_on !== null && r.due_on !== undefined && r.due_on < today).length,
  };
}

export function trainingSummary(campaigns: TrainingCampaign[]) {
  return { total: campaigns.length, open: campaigns.filter((c) => !c.closed_at).length, acknowledged: campaigns.reduce((n, c) => n + c.acknowledged, 0) };
}

/** `running`: open incidents whose next notice is still within its deadline; `nextDue` the soonest. */
export function incidentSummary(incidents: Pick<Incident, "closed_at" | "overdue" | "next_due_at">[]) {
  const open = incidents.filter((i) => !i.closed_at);
  const running = open.filter((i) => i.overdue === 0 && i.next_due_at);
  const nextDue = running.map((i) => i.next_due_at!).sort((a, b) => new Date(a).getTime() - new Date(b).getTime())[0] ?? null;
  return { open: open.length, closed: incidents.length - open.length, overdue: open.filter((i) => i.overdue > 0).length, running: running.length, nextDue };
}

/** Suppliers that have not ended; `uncovered` are the critical ones with no contract in force. */
export function supplierSummary(suppliers: SupplierSummary[], today: string) {
  const active = suppliers.filter((s) => !s.ended_on);
  return {
    active: active.length,
    unreviewed: active.filter((s) => !s.next_review_on).length,
    overdue: active.filter((s) => s.next_review_on && s.next_review_on < today).length,
    expired: active.reduce((n, s) => n + s.expired, 0),
    uncovered: active.filter((s) => s.criticality === "critical" && s.contracts === 0).length,
  };
}

/** Internal audits: those still to be done, and nonconformities of concluded ones that nobody answered. */
export function auditSummary(audits: AuditSummary[], today: string) {
  const planned = audits.filter((a) => !a.report && !a.cancelled_reason);
  return {
    planned: planned.length,
    overdue: planned.filter((a) => a.planned_on < today).length,
    unanswered: audits.reduce((n, a) => n + (a.report ? a.without_action : 0), 0),
  };
}

/** Business continuity: what each service that has not ended still needs. An unapproved plan is not asked for a first test. */
export function continuitySummary(services: ContinuitySummary[], today: string) {
  const active = services.filter((s) => !s.ended_on);
  return {
    active: active.length,
    unapproved: active.filter((s) => !s.approval).length,
    reviews: active.filter((s) => s.next_review_on !== null && s.next_review_on < today).length,
    untested: active.filter((s) => s.approval && !s.last_test).length,
    tests: active.filter((s) => s.next_test_on !== null && s.next_test_on < today).length,
    // What the last test showed counts until a later one works.
    failed: active.filter((s) => s.last_test?.outcome === "failed").length,
    problems: active.filter((s) => s.last_test?.outcome === "with_problems").length,
  };
}

/** Analyses in force: an accepted one that a later copy replaced needs nothing. */
export function riskSummary(analyses: Pick<RiskAnalysisSummary, "acceptance" | "superseded">[], today: string) {
  return {
    open: analyses.filter((a) => !a.acceptance).length,
    overdue: analyses.filter((a) => a.acceptance && !a.superseded && a.acceptance.review_on < today).length,
  };
}

/** Open risks and accepted analyses. `above` counts what is over the limit with nobody
 *  having accepted that under it. */
export function registerSummary({ risks, analyses }: Pick<RiskRegister, "risks" | "analyses">) {
  const open = risks.filter((r) => r.status === "open");
  return {
    unevaluated: open.filter((r) => !r.evaluation).length,
    above: open.filter((r) => r.needs_decision).length + analyses.filter((a) => a.needs_decision).length,
    overdue: open.filter((r) => r.review_overdue).length + analyses.filter((a) => a.review_overdue).length,
  };
}

export function tokenSummary(tokens: ApiToken[], now: Date) {
  const active = tokens.filter((t) => !t.revoked_at && new Date(t.expires_at) > now).length;
  const used = tokens.map((t) => t.last_used_at).filter((d): d is string => Boolean(d)).sort();
  return { active, inactive: tokens.length - active, lastUsed: used.at(-1) ?? null };
}

export function overdueTrainings(campaigns: Pick<TrainingCampaign, "closed_at" | "closes_on">[], today: string) {
  return campaigns.filter((c) => !c.closed_at && c.closes_on < today).length;
}
