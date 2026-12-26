import type { ApiToken } from "@/lib/api/tokens";
import type { RiskAnalysisSummary } from "@/lib/api/risk";
import type { RiskRegister } from "@/lib/api/risk-register";
import type { AccessReviewSummary, Incident, Policy, TrainingCampaign } from "@/lib/api/routines";
import type { AuditSummary } from "@/lib/api/audits";
import type { ContinuitySummary } from "@/lib/api/continuity";
import type { MeetingSummary, ObjectiveSummary } from "@/lib/api/governance";
import type { PrivacyRequestSummary, ProcessingRegister } from "@/lib/api/privacy";
import type { SupplierSummary } from "@/lib/api/suppliers";
import type { Report } from "@/lib/api/report";
import { isoToday } from "@/lib/today";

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

/** When the last of these records closed. "None open" alone says nothing about how old the last one is. */
export function lastClosed(records: { closed_at: string | null }[]): string | null {
  return records.map((r) => r.closed_at).filter((d): d is string => d !== null).sort((a, b) => Date.parse(a) - Date.parse(b)).at(-1) ?? null;
}

const YEAR = 365 * 86_400_000;

export function reviewSummary(reviews: AccessReviewSummary[], today: string) {
  const open = reviews.filter((r) => !r.closed_at);
  const recent = reviews.filter((r) => r.closed_at !== null && Date.parse(today) - Date.parse(r.closed_at) <= YEAR);
  return {
    total: reviews.length, open: open.length, closed: reviews.length - open.length,
    pending: open.reduce((n, r) => n + r.pending, 0),
    /** Decided to be removed in a review closed in the last 12 months, as the queue asks: with no record of
     *  what became of them (issue 815), or still listed after it (issue 858). */
    unproved: recent.reduce((n, r) => n + r.removals_pending, 0),
    contradicted: recent.reduce((n, r) => n + r.removals_contradicted, 0),
    lastClosed: lastClosed(reviews),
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

/** Suppliers that have not ended; `rejected` are still in use after a review that did not accept them, and `uncovered` are the critical ones with no contract in force. */
export function supplierSummary(suppliers: SupplierSummary[], today: string) {
  const active = suppliers.filter((s) => !s.ended_on);
  return {
    active: active.length,
    unreviewed: active.filter((s) => !s.next_review_on).length,
    overdue: active.filter((s) => s.next_review_on && s.next_review_on < today).length,
    expired: active.reduce((n, s) => n + s.expired, 0),
    rejected: active.filter((s) => s.last_review?.outcome === "not_acceptable").length,
    uncovered: active.filter((s) => s.criticality === "critical" && s.contracts === 0).length,
  };
}

/** Audits: those still to be done, and nonconformities of concluded ones that nobody answered or checked. */
export function auditSummary(audits: AuditSummary[], today: string) {
  const planned = audits.filter((a) => !a.report && !a.cancelled_reason);
  return {
    planned: planned.length,
    overdue: planned.filter((a) => a.planned_on < today).length,
    unanswered: audits.reduce((n, a) => n + (a.report ? a.without_action : 0), 0),
    toCheck: audits.reduce((n, a) => n + (a.report ? a.to_check : 0), 0),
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

/** Governance: open objectives past their date or their next value, and meetings held with no approved minutes. */
export function governanceSummary(
  objectives: Pick<ObjectiveSummary, "outcome" | "due_on" | "next_check_on" | "on_target">[], meetings: Pick<MeetingSummary, "approval" | "cancelled" | "held_on">[], today: string,
) {
  const open = objectives.filter((o) => !o.outcome);
  const late = open.filter((o) => o.due_on < today);
  return {
    late: late.length,
    unmeasured: open.filter((o) => !late.includes(o) && o.next_check_on && o.next_check_on < today).length,
    offTarget: open.filter((o) => !late.includes(o) && o.on_target === false).length,
    unapproved: meetings.filter((m) => !m.approval && !m.cancelled && m.held_on < today).length,
  };
}

/** What management reads first (management-report spec, amendment 2). `worse` compares the month with the one before;
 *  `decide` is as of today, like the records it counts. Counts only: nothing here grades anyone (ADR-005). */
export function reportOpening(r: Report) {
  const due = (kind: Report["due"][number]["kind"]) => r.due.filter((d) => d.kind === kind);
  const day = (d: Report["due"][number]) => d.due_on ?? (d.due_at ? isoToday(new Date(d.due_at)) : null);
  return {
    fewer: r.frameworks.map((f) => ({ key: f.key, name: f.name, value: f.months.at(-2)!.implemented - f.months.at(-1)!.implemented })).filter((f) => f.value > 0),
    incidents: { now: r.done.incidents_recorded, before: r.history.at(-1)!.done.incidents_recorded },
    late: r.work_overdue + r.due.filter((d) => d.overdue && day(d)?.startsWith(r.month)).length,
    policies: due("policy_unapproved").length,
    plans: due("continuity_unapproved").length,
    minutes: due("meeting").filter((d) => d.overdue).length,
    above: r.register_risks?.undecided ?? 0,
    risks: r.risks.filter((x) => !x.accepted_on && x.incomplete === 0).length,
    objectives: due("objective").filter((d) => d.overdue).length,
  };
}

export function tokenSummary(tokens: ApiToken[], now: Date) {
  const active = tokens.filter((t) => !t.revoked_at && !t.stopped && new Date(t.expires_at) > now).length;
  const used = tokens.map((t) => t.last_used_at).filter((d): d is string => Boolean(d)).sort();
  return { active, inactive: tokens.length - active, lastUsed: used.at(-1) ?? null };
}

export function overdueTrainings(campaigns: Pick<TrainingCampaign, "closed_at" | "closes_on">[], today: string) {
  return campaigns.filter((c) => !c.closed_at && c.closes_on < today).length;
}

/** The record of processing and the rights requests (privacy-register spec): what a person still has to do. */
export function privacySummary(register: ProcessingRegister, requests: PrivacyRequestSummary[], today: string) {
  const current = register.activities.filter((a) => !a.ended_on);
  const open = requests.filter((r) => !r.answered_on);
  return {
    current: current.length, open: open.length,
    overdue: open.filter((r) => r.due_on < today).length,
    incomplete: current.filter((a) => a.missing.length > 0).length,
    unconfirmed: current.length > 0 && !register.next_review_on,
    confirmationOverdue: current.length > 0 && Boolean(register.next_review_on && register.next_review_on < today),
    // An outcome, not a date: the person decided to stop or to ask the authority, and the activity goes on.
    held: current.filter((a) => a.impact.state === "stop" || a.impact.state === "consult").length,
    reviewOverdue: current.filter((a) => a.impact.next_review_on && a.impact.next_review_on < today).length,
  };
}

/** A list of short phrases starts its sentence with a capital, whichever phrase comes first. */
export const sentenceCase = (text: string) => text.charAt(0).toLocaleUpperCase() + text.slice(1);
