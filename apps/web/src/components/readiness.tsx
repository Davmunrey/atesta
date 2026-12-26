"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { QueryMeta } from "@tanstack/react-query";
import { useFormatter, useNow, useTranslations } from "next-intl";
import { useAuditQuestions } from "@/lib/api/audit-questions";
import { useMyCorrectiveActions } from "@/lib/api/corrective-actions";
import { useMembers, useMyId } from "@/lib/api/hooks";
import { isMyWorkOverdue, type MyWorkItem, type Readiness, useMyWork } from "@/lib/api/register-hooks";
import { useRoutinesDue } from "@/lib/api/routines";
import { ASSIGN_HASH, EVIDENCE_HASH, EXCLUSIONS_HASH, type Membership, orgAccessReview, orgAiSystem, orgAccessReviews, orgActivityRecord, orgAudit, orgAudits, orgAuditQuestions, orgClientQuestionnaire, orgConnections, orgContinuityService, orgEmployeeReports, orgDossier, orgEvidenceRequests, orgFramework, orgFrameworks, orgIncident, orgLawChanges, orgMeasure, orgMeeting, orgMembers, orgMyWork, orgObjective, orgPlan, orgPolicy, orgPrivacy, orgPrivacyRequest, orgRisk, orgRiskAnalysis, orgSupplier, orgSupplierAssessment, orgTrainingCampaign } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { MINUTE } from "@atesta/ui/deadline";
import { Badge, ClockBadge } from "@atesta/ui/badge";
import { Icon } from "@atesta/ui/icons";
import { Panel } from "@atesta/ui/page-frame";
import { waitingForMe } from "./audit-questions";
import { JOIN_FROM } from "@/lib/plan";
import { LeaveOrganization } from "./departure-panel";
import { useOpenFromQueue } from "./queue-place";
import { isoToday } from "@/lib/today";

export type Step = { kind: "scope" | "assess" | "confirm" | "review" | "export"; count: number };
/**
 * One task on the home (console-unification spec). `group` orders the list: 0 running legal
 * clocks, 1 overdue, 2 my measures due this week, 3 the rest; `due` (epoch ms) orders a group.
 */
type Area = "frameworks" | "measures" | "policies" | "access" | "training" | "incidents" | "suppliers" | "people" | "audits" | "continuity" | "risks" | "governance" | "privacy" | "clients" | "aiSystems";
export type Attention = {
  key: string; severity: "clock" | "overdue" | "missing" | "pending"; text: ReactNode; href: string;
  group: 0 | 1 | 2 | 3; due: number; dueAt?: string; label?: string;
  /** What it is about; shown when neither a clock nor a date says more (home-roles spec). */
  area?: Area;
  /** Who is in charge of the record, if anyone (work-plan spec). */
  owner?: string | null;
  /** The keys of the tasks it stands for, when many alike are one line. */
  covers?: string[];
};

const AUDITOR_WARNING_DAYS = 14;
const WEEK_DAYS = 7;
const HOME_TASKS = 5;
const DAY = 86_400_000;
const LATER = Number.MAX_SAFE_INTEGER;
const dayStart = (iso: string) => new Date(`${iso}T00:00:00Z`).getTime();

/** The measures that count: all but those the scope excludes and nobody has confirmed (issue 621). */
export const measures = (r: Readiness) => r.total - r.to_confirm;

/** The one next step of a framework, in the order the self-assessment flows (requirement-register spec). */
export function nextStep(r: Readiness): Step {
  if (r.has_axes && !r.scope_defined) return { kind: "scope", count: 0 };
  if (r.assessed < measures(r)) return { kind: "assess", count: measures(r) - r.assessed };
  if (r.to_confirm > 0) return { kind: "confirm", count: r.to_confirm };
  if (!r.review_on) return { kind: "review", count: 0 };
  return { kind: "export", count: 0 };
}

export const started = (r: Readiness) => r.assessed > 0 || r.scope_defined;

/** Legal clocks first, then overdue, then my week, then the rest; soonest first in each group. */
export function orderTasks(items: Attention[]): Attention[] {
  return [...items].sort((a, b) => a.group - b.group || a.due - b.due);
}

export const open = (i: MyWorkItem) => !(i.applicability === "not_applicable" || i.implementation === "implemented");

const mineKey = (i: MyWorkItem) => `mine:${i.framework_key}:${i.code}`;

/** Due items with no date, because nobody has done them yet. */
const NEVER_DONE = new Set(["policy_unapproved", "access_removal", "supplier_unreviewed", "supplier_evaluation", "account_changes", "evidence_answer", "law_change", "audit_finding", "audit_finding_check", "audit_next", "continuity_unapproved", "continuity_untested", "impact_assessment", "incident_breach", "employee_report", "ai_system_assessment", "ai_system_stopped"]);

/** The organization's routines that need someone: policies, access reviews, trainings and legal clocks. */
export function useRoutineTasks(id: string, options: { meta?: QueryMeta; enabled?: boolean } = {}): Attention[] {
  const t = useTranslations("cockpit.attention");
  const format = useFormatter();
  const due = useRoutinesDue(id, options);
  const items: Attention[] = [];
  const hrefs = {
    policy_review: (d: string) => orgPolicy(id, d), policy_unapproved: (d: string) => orgPolicy(id, d),
    access_review: (d: string) => orgAccessReview(id, d), access_review_overdue: (d: string) => orgAccessReview(id, d), access_removal: (d: string) => orgAccessReview(id, d), account_changes: () => orgAccessReviews(id), training_open: (d: string) => orgTrainingCampaign(id, d), training_unclosed: (d: string) => orgTrainingCampaign(id, d),
    incident_clock: (d: string) => orgIncident(id, d),
    supplier_unreviewed: (d: string) => orgSupplier(id, d), supplier_review: (d: string) => orgSupplier(id, d), supplier_document: (d: string) => orgSupplier(id, d),
    law_change: () => orgLawChanges(id),
    supplier_assessment: (d: string, item: string) => orgSupplierAssessment(id, item), supplier_evaluation: (d: string, item: string) => orgSupplierAssessment(id, item),
    evidence_answer: () => orgEvidenceRequests(id), evidence_unanswered: () => orgEvidenceRequests(id), evidence_renewal: () => `${orgConnections(id)}#by-hand`,
    supplier_followup: (d: string) => `${orgSupplier(id, d)}#followups`,
    internal_audit: (d: string) => orgAudit(id, d), audit_finding: (d: string) => orgAudit(id, d),
    external_audit: (d: string) => orgAudit(id, d), audit_finding_check: (d: string) => orgAudit(id, d), audit_certificate: (d: string) => orgAudit(id, d), audit_step: (d: string) => orgAudit(id, d),
    audit_next: () => orgAudits(id),
    continuity_unapproved: (d: string) => orgContinuityService(id, d), continuity_review: (d: string) => orgContinuityService(id, d),
    continuity_untested: (d: string) => orgContinuityService(id, d), continuity_test: (d: string) => orgContinuityService(id, d),
    risk_review: (d: string) => orgRiskAnalysis(id, d),
    register_risk_review: (d: string) => orgRisk(id, d), register_risk_unevaluated: (d: string) => orgRisk(id, d),
    objective: (d: string) => orgObjective(id, d), objective_check: (d: string) => orgObjective(id, d), meeting: (d: string) => orgMeeting(id, d),
    privacy_request: (d: string) => orgPrivacyRequest(id, d), privacy_register_review: () => orgPrivacy(id),
    impact_assessment: (d: string) => orgActivityRecord(id, d), impact_review: (d: string) => orgActivityRecord(id, d), incident_breach: (d: string) => orgIncident(id, d),
    client_questionnaire: (d: string) => orgClientQuestionnaire(id, d), employee_report: () => orgEmployeeReports(id),
    ai_system_assessment: (d: string) => orgAiSystem(id, d), ai_system_stopped: (d: string) => orgAiSystem(id, d), ai_system_review: (d: string) => orgAiSystem(id, d),
  } as const;
  const areas = { policy_review: "policies", policy_unapproved: "policies", access_review: "access", access_review_overdue: "access", access_removal: "access", account_changes: "access", training_open: "training", training_unclosed: "training",
    incident_clock: "incidents", supplier_unreviewed: "suppliers", supplier_review: "suppliers", supplier_document: "suppliers",
    supplier_assessment: "suppliers", supplier_evaluation: "suppliers", supplier_followup: "suppliers", law_change: "frameworks", evidence_answer: "frameworks", evidence_unanswered: "frameworks", evidence_renewal: "frameworks",
    internal_audit: "audits", audit_finding: "audits", external_audit: "audits", audit_finding_check: "audits", audit_next: "audits", audit_certificate: "audits", audit_step: "audits",
    continuity_unapproved: "continuity", continuity_review: "continuity", continuity_untested: "continuity", continuity_test: "continuity",
    risk_review: "risks", register_risk_review: "risks", register_risk_unevaluated: "risks", objective: "governance", objective_check: "governance", meeting: "governance",
    privacy_request: "privacy", privacy_register_review: "privacy", impact_assessment: "privacy", impact_review: "privacy", incident_breach: "privacy", client_questionnaire: "clients", employee_report: "incidents",
    ai_system_assessment: "aiSystems", ai_system_stopped: "aiSystems", ai_system_review: "aiSystems" } as const satisfies Record<keyof typeof hrefs, Area>;
  for (const d of due.data ?? []) {
    if (d.kind === "control_worsened") {
      const title = d.title_en ?? d.title;
      const place = d.framework_key && d.requirement_code ? orgMeasure(id, d.framework_key, d.requirement_code) : orgFrameworks(id);
      items.push({ key: `due:${d.kind}:${d.id}`, severity: "overdue", label: t("worsened"), group: 1, due: LATER, href: place,
        text: t("due.control_worsened", { title, date: d.detected_on ? format.dateTime(new Date(`${d.detected_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : "" }) });
      continue;
    }
    const date = d.due_on ? format.dateTime(new Date(`${d.due_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) : "";
    const href = hrefs[d.kind](d.id, d.item_id ?? d.id);
    if (d.kind === "incident_clock" && d.clock && d.due_at) {
      items.push({ key: `due:${d.kind}:${d.id}:${d.clock.en}:${d.clock.framework}`, owner: d.owner_user_id, severity: d.overdue ? "overdue" : "clock", group: 0,
        due: new Date(d.due_at).getTime(), dueAt: d.due_at, href,
        text: t("clock", { clock: d.clock.en, framework: d.clock.framework, title: d.title }) }); // by when, in its badge
      continue;
    }
    const unconfirmed = d.kind === "privacy_register_review" && !d.due_on;
    const text = unconfirmed ? "due.privacy_register_unconfirmed" : d.kind === "audit_finding" && d.due_on ? "due.audit_finding_by"
      : d.kind === "external_audit" && d.overdue ? "due.external_audit_late" : `due.${d.kind}` as const;
    const severity = d.overdue ? "overdue" : unconfirmed || NEVER_DONE.has(d.kind) ? "missing" : "pending";
    items.push({ key: `due:${d.kind}:${d.item_id ?? d.id}`, owner: d.owner_user_id, severity, area: areas[d.kind], group: d.overdue ? 1 : 3, due: d.due_on ? dayStart(d.due_on) : LATER,
      text: t(text, { title: d.title, date, count: d.kind === "employee_report" ? Number(d.title) : 0 }), href });
  }
  return items;
}

/**
 * What this person can do now, as one ordered list; only true items, each with where it is solved.
 * An admin sees the organization's tasks; a member, their own work and the legal clocks, since
 * the other routines wait in Mi trabajo; an auditor only reads (home-roles spec). Work of their own
 * that is due later, or has no date, closes the list: in one line when many are alike (queue spec).
 */
export function useAttention(org: Membership, readiness: Readiness[], options: { meta?: QueryMeta; enabled?: boolean } = {}): Attention[] {
  const { enabled = true, ...ask } = options;
  const p = useTranslations("plan");
  const t = useTranslations("cockpit.attention");
  const format = useFormatter();
  const now = useNow({ updateInterval: MINUTE }); // the menu stays on the screen for days
  const id = org.organization_id;
  const admin = canReviewControls(org.role);
  const members = useMembers(id, admin, ask);
  const contributor = isContributor(org.role);
  const work = useMyWork(id, contributor, ask);
  const tasks = useMyCorrectiveActions(id, contributor, ask);
  const me = useMyId();
  const routines = useRoutineTasks(id, options);
  const questions = useAuditQuestions(id, enabled, ask);
  const items: Attention[] = [];
  const at = (r: Readiness) => orgFramework(id, r.key);
  const today = isoToday(now);
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  const mine = contributor ? (work.data ?? []).filter(open) : [];
  const weekEnd = dayStart(today) + WEEK_DAYS * DAY;
  const isLater = (due: string | null) => !due || dayStart(due) > weekEnd;
  const later = new Map<string, MyWorkItem[]>();
  for (const i of mine.filter((m) => isLater(m.due_on))) {
    const key = `${i.framework_key}:${i.due_on}`;
    later.set(key, [...(later.get(key) ?? []), i]);
  }
  for (const [key, [first, ...rest]] of later) {
    const due = first!.due_on;
    if (rest.length + 1 >= JOIN_FROM) items.push({ key: `mine-later:${key}`, covers: [first!, ...rest].map(mineKey), severity: "pending", group: 3, due: due ? dayStart(due) : LATER,
      label: due ? day(due) : p("undated"), href: orgMyWork(id), text: p("measures", { count: rest.length + 1, framework: first!.framework_name }) });
  }
  for (const i of mine) {
    const overdue = isMyWorkOverdue(i, today);
    const ahead = !overdue && isLater(i.due_on);
    if (ahead && later.get(`${i.framework_key}:${i.due_on}`)!.length >= JOIN_FROM) continue;
    const title = i.title_en ?? i.title_es;
    items.push({ key: mineKey(i), severity: overdue ? "overdue" : "pending", group: overdue ? 1 : ahead ? 3 : 2, due: i.due_on ? dayStart(i.due_on) : LATER,
      label: overdue ? undefined : i.due_on ? day(i.due_on) : p("undated"), href: orgMeasure(id, i.framework_key, i.code),
      text: <><span className="requirement-code">{i.code}</span> <span lang={!i.title_en ? "es" : undefined}>{title}</span>{overdue && i.due_on ? ` · ${t("mineOverdue", { date: day(i.due_on) })}` : null}</> });
  }
  for (const a of contributor ? tasks.data ?? [] : []) {
    const overdue = Boolean(a.due_on && a.due_on < today);
    items.push({ key: `task:${a.id}`, severity: overdue ? "overdue" : "pending", group: overdue ? 1 : isLater(a.due_on) ? 3 : 2, due: a.due_on ? dayStart(a.due_on) : LATER,
      label: overdue ? undefined : a.due_on ? day(a.due_on) : p("undated"), href: orgPlan(id, a.id), text: `${a.title}${overdue && a.due_on ? ` · ${t("mineOverdue", { date: day(a.due_on) })}` : ""}` });
  }
  const waiting = waitingForMe(questions.data, org.role);
  if (waiting.length > 0) {
    items.push({ key: "audit-questions", severity: "missing", group: 2, due: Math.min(...waiting.map((q) => new Date(q.messages.at(-1)!.written_at).getTime())),
      text: t(org.role === "auditor" ? "auditAnswers" : "auditQuestions", { count: waiting.length }), href: orgAuditQuestions(id) });
  }
  if (!admin) return orderTasks([...items, ...(contributor ? routines.filter((r) => r.group === 0 || (r.owner && r.owner === me)) : [])]);
  for (const r of readiness.filter((x) => x.overdue > 0)) {
    const listed = mine.filter((i) => i.framework_key === r.key && isMyWorkOverdue(i, today)).length;
    const others = r.overdue - listed;
    if (others <= 0) continue;
    items.push({ key: `overdue:${r.key}`, severity: "overdue", group: 1, due: LATER, href: at(r),
      text: t(listed > 0 ? "overdueOthers" : "overdue", { count: others, framework: r.name }) });
  }
  for (const r of readiness.filter((x) => x.total > 0 && x.assessed === x.total && !x.review_on)) {
    items.push({ key: `review:${r.key}`, area: "measures", severity: "missing", group: 3, due: LATER, text: t("review", { framework: r.name }), href: at(r) });
  }
  for (const r of readiness.filter((x) => x.to_confirm > 0)) {
    items.push({ key: `confirm:${r.key}`, area: "measures", severity: "pending", group: 3, due: LATER, text: t("confirm", { count: r.to_confirm, framework: r.name }), href: `${at(r)}${EXCLUSIONS_HASH}` });
  }
  for (const r of readiness.filter((x) => started(x) && x.unowned_open > 0)) {
    items.push({ key: `unowned:${r.key}`, area: "measures", severity: "pending", group: 3, due: LATER, text: t("unowned", { count: r.unowned_open, framework: r.name }), href: `${at(r)}${ASSIGN_HASH}` });
  }
  for (const r of readiness.filter((x) => x.unevidenced)) {
    items.push({ key: `unevidenced:${r.key}`, area: "measures", severity: "missing", group: 3, due: LATER, text: t("unevidenced", { count: r.unevidenced ?? 0, framework: r.name }), href: `${at(r)}${EVIDENCE_HASH}` });
  }
  for (const r of readiness.filter((x) => x.assessed > 0 && x.has_axes && !x.scope_defined)) {
    items.push({ key: `scope:${r.key}`, area: "measures", severity: "missing", group: 3, due: LATER, text: t("scope", { framework: r.name }), href: at(r) });
  }
  items.push(...routines);
  const soon = now.getTime() + AUDITOR_WARNING_DAYS * DAY;
  for (const m of members.data ?? []) {
    if (m.role !== "auditor" || !m.access_expires_on) continue;
    const ends = new Date(`${m.access_expires_on}T00:00:00Z`);
    if (ends.getTime() <= soon) {
      items.push({ key: `auditor:${m.user_id}`, area: "people", severity: "pending", group: 3, due: ends.getTime(), href: orgMembers(id),
        text: t("auditor", { email: m.email, date: format.dateTime(ends, { dateStyle: "long", timeZone: "UTC" }) }) });
    }
  }
  return orderTasks(items);
}

/** The home's first region: one ordered task list, with the next step when nothing is urgent. */
export function AttentionList({ items, readiness, org }: { items: Attention[]; readiness: Readiness[]; org: Membership }) {
  const t = useTranslations("cockpit");
  const orgId = org.organization_id;
  // What has a deadline running or past is never folded.
  const cut = Math.max(HOME_TASKS, items.filter((i) => i.group === 0 || i.group === 1).length);
  const [first, shown, rest] = [items[0], items.slice(1, cut), items.slice(cut)];
  const next = !canReviewControls(org.role) ? undefined : readiness.filter(started).concat(readiness).find((r) => nextStep(r).kind !== "export");
  return <Panel title={t("now")} className="attention"
    actions={isContributor(org.role) ? <Link href={orgMyWork(orgId)} className="text-link text-sm action-link">{t("allMyWork")}</Link> : null}>
    {!first ? <p className="text-muted">
      {t(next ? "calm" : "calmMine")}{" "}
      {next ? <Link href={orgFramework(orgId, next.key)} className="text-link underline">{t(`step.${nextStep(next).kind}`, { count: nextStep(next).count, framework: next.name })}</Link> : null}
    </p> : <>
      <NextTask item={first} />
      {shown.length > 0 ? <div className="queue-rest"><h3 className="my-start-after">{t("after")}</h3><AttentionItems items={shown} />
      {rest.length > 0 ? <details className="attention-more"><summary>{t("moreTasks", { count: rest.length })}</summary><AttentionItems items={rest} /></details> : null}</div> : null}
    </>}
  </Panel>;
}

/** An auditor's first region: they only read, so it leads to what there is to read (home-roles spec). */
export function AuditorStart({ readiness, org }: { readiness: Readiness[]; org: Membership }) {
  const t = useTranslations("cockpit.auditor");
  const me = useMyId();
  const underway = readiness.filter(started);
  return <Panel title={t("title")} description={t("help")}>
    {underway.length === 0 ? <p className="text-muted">{t("empty")}</p>
      : <ul className="framework-lines">{underway.map((r) => <li key={r.key}>
        <Link href={orgDossier(org.organization_id, r.key)}>{t("dossier", { framework: r.name })}</Link></li>)}</ul>}
    {me ? <p><LeaveOrganization org={org} userId={me} /></p> : null}
  </Panel>;
}

/** The first of the queue: one link, drawn as a task with its button. The rest is in the menu, or below when the menu does not show it (queue spec). */
function NextTask({ item }: { item: Attention }) {
  const t = useTranslations("cockpit");
  const open = useOpenFromQueue();
  return <div className="my-start-next next-task">
    <h3><Link href={item.href} onClick={open(item)}>{item.text}</Link></h3>
    <p><AttentionTag item={item} /></p>
    <div className="form-actions" aria-hidden="true"><span className="button-primary">{t("open")}</span></div>
  </div>;
}

/** By when, what it is about, or how urgent it is: the first of them that says something. */
export function AttentionTag({ item }: { item: Attention }) {
  const t = useTranslations("cockpit");
  return item.dueAt ? <ClockBadge dueAt={item.dueAt} className="attention-tag" />
    : item.area && item.severity !== "overdue" ? <span className="tag attention-tag">{t(`area.${item.area}`)}</span>
    : <Badge severity={item.severity} className="attention-tag">{item.label ?? t(`severity.${item.severity}`)}</Badge>;
}

export function AttentionItems({ items }: { items: Attention[] }) {
  const open = useOpenFromQueue();
  return <ul className="attention-list">
      {items.map((item) => <li key={item.key} data-severity={item.severity}>
        <AttentionTag item={item} />
        <Link href={item.href} onClick={open(item)}>{item.text}</Link>
        <Icon name="chevron" size={16} />
      </li>)}
    </ul>;
}

const SEGMENTS = ["implemented", "partial", "not_implemented", "not_applicable"] as const;

/** Decorative: the same counts are always written next to it. */
export function ReadinessBar({ r }: { r: Readiness }) {
  if (measures(r) <= 0) return null;
  const widths = SEGMENTS.map((s) => (r[s] / measures(r)) * 100);
  const offsets = widths.map((_, i) => widths.slice(0, i).reduce((sum, w) => sum + w, 0));
  return <svg className="readiness-bar" viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true">
    <rect className="readiness-track" x="0" width="100" height="4" />
    {SEGMENTS.map((s, i) => <rect key={s} data-readiness={s} x={offsets[i]} width={widths[i]} height="4" />)}
  </svg>;
}

export function ReadinessCounts({ r }: { r: Readiness }) {
  const t = useTranslations("cockpit");
  return <span className="readiness-counts">
    {t("counts", { assessed: r.assessed, total: measures(r), implemented: r.implemented, partial: r.partial, notImplemented: r.not_implemented, notApplicable: r.not_applicable })}
  </span>;
}

export function StepLink({ r, orgId }: { r: Readiness; orgId: string }) {
  const t = useTranslations("cockpit.step");
  const step = nextStep(r);
  return <Link href={orgFramework(orgId, r.key)} className="readiness-step">{t(step.kind, { count: step.count, framework: r.name })}</Link>;
}
