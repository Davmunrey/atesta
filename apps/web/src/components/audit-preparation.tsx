"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type Audit, type AuditPreparation, type PreparationStep, useAuditPreparation } from "@/lib/api/audits";
import {
  orgAccessReviews, orgAudits, orgContinuity, orgFramework, orgGovernance, orgIncidents, orgMeasure, orgPlan, orgPolicies, orgRehearsals, orgRiskAnalyses, orgSuppliers, orgTraining,
} from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { useDay, useFrameworkName } from "./record-facts";

/** Before an external audit (external-audits spec): what to have done and by when, and what the records hold since the last one. */
export function AuditPreparationPanels({ audit, orgId }: { audit: Audit; orgId: string }) {
  const t = useTranslations("routines.audits");
  const query = useAuditPreparation(orgId, audit.id, audit.version_id);
  if (query.isPending) return <Panel title={t("before.title")}><Loading label={t("loading")} /></Panel>;
  if (query.isError) return <Panel title={t("before.title")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  return <><Steps preparation={query.data} audit={audit} orgId={orgId} /><Since preparation={query.data} orgId={orgId} /></>;
}

function Steps({ preparation: { steps, today }, audit, orgId }: { preparation: AuditPreparation; audit: Audit; orgId: string }) {
  const t = useTranslations("routines.audits.before");
  const day = useDay();
  const stateOf = useStepState(orgId);
  const places: Record<PreparationStep["key"], string> = {
    nonconformities: orgAudits(orgId), internal_audit: orgAudits(orgId), risk_analysis: orgRiskAnalyses(orgId), measures: orgFramework(orgId, audit.frameworks[0]!),
    rehearsal: orgRehearsals(orgId), management_review: orgGovernance(orgId), falls_due: orgPlan(orgId),
  };
  return <Panel title={t("title")} help={t("help")} description={t("progress", { done: steps.filter((s) => s.done).length, total: steps.length })}>
    <ol className="getting-started">{steps.map((s, i) => <li key={s.key} data-done={s.done}>
      {s.done ? <Icon name="done" size={24} /> : <span className="step-number" aria-hidden="true">{i + 1}</span>}
      <span className="min-w-0"><Link href={places[s.key]} className="step-link">{t(`steps.${s.key}.title`)}</Link>
        <span className="block text-sm text-muted">{stateOf(s)}</span></span>
      <span className="step-when">{s.done ? <Badge state="auditStepDone">{t("done")}</Badge>
        : s.by < today ? <Badge state="auditStepLate">{t("late", { date: day(s.by) })}</Badge> : <span className="text-sm text-muted">{t("by", { date: day(s.by) })}</span>}</span>
    </li>)}</ol>
  </Panel>;
}

/** What the records say of a step, in one sentence. */
function useStepState(orgId: string): (s: PreparationStep) => string {
  const t = useTranslations("routines.audits.before.steps");
  const format = useFormatter();
  const day = useDay();
  const nameOf = useFrameworkName(orgId);
  return (s) => {
    const date = s.planned_on ? day(s.planned_on) : "";
    const frameworks = format.list(s.frameworks.map(nameOf), { type: "conjunction" });
    if (s.done) return t(`${s.key}.done`, { date });
    switch (s.key) {
      case "nonconformities": case "falls_due": return t(`${s.key}.todo`, { count: s.count });
      case "internal_audit": return s.planned_on ? t("internal_audit.planned", { date }) : t("internal_audit.todo", { frameworks });
      case "risk_analysis": case "management_review": return s.planned_on ? t(`${s.key}.planned`, { date }) : t(`${s.key}.todo`);
      case "rehearsal": return s.frameworks.length > 0 ? t("rehearsal.todo", { frameworks }) : t("rehearsal.left", { count: s.count });
      case "measures": return t("measures.todo", { list: format.list([
        ...(s.count > 0 ? [t("measures.unassessed", { count: s.count })] : []), ...(s.unevidenced > 0 ? [t("measures.unevidenced", { count: s.unevidenced })] : []),
      ], { type: "conjunction" }) });
    }
  };
}

const CHANGES_SHOWN = 6;

function Since({ preparation: p, orgId }: { preparation: AuditPreparation; orgId: string }) {
  const t = useTranslations("routines.audits.since");
  const format = useFormatter();
  const day = useDay();
  const pages: Record<AuditPreparation["shown"][number]["key"], string> = {
    access_reviews: orgAccessReviews(orgId), policies: orgPolicies(orgId), training: orgTraining(orgId), suppliers: orgSuppliers(orgId), continuity: orgContinuity(orgId),
    risk_analyses: orgRiskAnalyses(orgId), internal_audits: orgAudits(orgId), minutes: orgGovernance(orgId), incidents: orgIncidents(orgId), corrective_actions: orgPlan(orgId),
  };
  const rest = p.changed.slice(CHANGES_SHOWN);
  return <Panel title={t("title")} description={p.previous ? t("previous", { title: p.previous.title, date: day(p.previous.finished_on) }) : t("none", { date: day(p.since) })}>
    <h3 className="mb-2 font-semibold">{t("changed")}</h3>
    {p.changed.length === 0 ? p.first_assessed > 0 ? null : <p className="text-muted">{t("unchanged")}</p> : <Changes list={p.changed.slice(0, CHANGES_SHOWN)} orgId={orgId} />}
    {rest.length > 0 ? <details className="attention-more"><summary>{t("more", { count: rest.length })}</summary><Changes list={rest} orgId={orgId} /></details> : null}
    {p.first_assessed > 0 ? <p className="mt-2">{t("first", { count: p.first_assessed })}</p> : null}
    {p.new.length > 0 ? <p className="mt-2">{t("new", { list: format.list(p.new.map((n) => t(`newKinds.${n.key}`, { count: n.count })), { type: "conjunction" }) })}</p> : null}
    {p.shown.length > 0 ? <><h3 className="mt-8 mb-1 font-semibold">{t("shown")}</h3>
      <p className="mb-2 text-sm text-muted">{t("shownHelp")}</p>
      <dl className="record-facts">{p.shown.map((s) => <div key={s.key}><dt><Link href={pages[s.key]} className="text-link underline">{t(`kinds.${s.key}`)}</Link></dt>
        <dd>{s.last_on ? t("count", { count: s.count, months: s.months, last: day(s.last_on) }) : <Badge state="auditNothingToShow">{t("nothing")}</Badge>}</dd></div>)}</dl></> : null}
  </Panel>;
}

function Changes({ list, orgId }: { list: AuditPreparation["changed"]; orgId: string }) {
  const t = useTranslations("routines.audits.since");
  const states = useTranslations("register.states");
  return <ul className="policy-list">{list.map((c) => <li key={`${c.framework_key}:${c.code}`}>
    <Link href={orgMeasure(orgId, c.framework_key, c.code)} className="text-link"><span className="requirement-code">{c.code}</span> <span lang={c.title_en ? undefined : "es"}>{c.title_en ?? c.title_es}</span></Link>
    <span className="block text-sm text-muted">{t("from", { before: states(c.before), now: states(c.now) })}</span>
  </li>)}</ul>;
}
