"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useId } from "react";
import type { components } from "@/lib/api/schema";
import type { Readiness } from "@/lib/api/register-hooks";
import { isoToday } from "@/lib/today";
import { percent } from "@atesta/ui/format";
import { ASSESS_HASH, EXCLUSIONS_HASH, GROUP_HASH, orgDossier, orgFramework, orgFrameworks, orgMyWork } from "@/lib/org";
import { canReviewControls, isContributor, type Role } from "@/lib/permissions";
import { Panel } from "@atesta/ui/page-frame";
import { AuditDate } from "./audit-date";
import { leadFramework } from "./getting-started";
import { measures, nextStep, ReadinessBar } from "./readiness";

type Framework = components["schemas"]["FrameworkSummary"];

/** The framework the home leads with, among those with recorded work: the one audited next or, with no
 *  audit to come, the one furthest along (home-goals spec). */
export function leadOf(frameworks: Framework[], readiness: Readiness[], today = isoToday()): Readiness | undefined {
  const usable = new Map(frameworks.filter((f) => f.requirements > 0).map((f) => [f.key, f.requirements]));
  const share = (r: Readiness) => r.assessed / usable.get(r.key)!;
  const audit = (r: Readiness) => (r.audit_on && r.audit_on >= today ? r.audit_on : "9999-12-31");
  return readiness.filter((r) => r.assessed > 0 && usable.has(r.key))
    .sort((a, b) => audit(a).localeCompare(audit(b)) || share(b) - share(a))[0];
}

/** On a phone the figure comes before the tasks, in one line; the panel below has the rest. */
export function PhoneFigure({ r, orgId }: { r: Readiness; orgId: string }) {
  const t = useTranslations("cockpit");
  return <div className="home-figure">
    <Link href={orgFramework(orgId, r.key)}>{t("figure", { framework: r.name, assessed: r.assessed, total: measures(r) })}</Link>
    <ReadinessBar r={r} />
  </div>;
}

/**
 * Where the organization stands (console-redesign spec): the lead framework with its key figure,
 * the segmented bar, its written legend and the next step; then one line per other framework with
 * recorded work. Frameworks nobody has started are one line that leads to the full list.
 */
export function FrameworkLines({ frameworks, readiness, orgId, role }: { frameworks: Framework[]; readiness: Readiness[]; orgId: string; role?: Role }) {
  const t = useTranslations("cockpit");
  const d = useTranslations("dashboard");
  const locale = useLocale();
  const progress = new Map(readiness.map((r) => [r.key, r]));
  const assessed = (f: Framework) => progress.get(f.key)?.assessed ?? 0;
  const share = (f: Framework) => assessed(f) / Math.max(f.requirements, 1);
  const recorded = (f: Framework) => f.snapshot !== null || assessed(f) > 0;
  const usable = frameworks.filter((f) => f.requirements > 0);
  const lines = usable.map((f, i) => [f, i] as const)
    .sort(([a, i], [b, j]) => Number(recorded(b)) - Number(recorded(a)) || share(b) - share(a) || i - j).map(([f]) => f);
  const leading = leadOf(frameworks, readiness)?.key;
  const lead = lines.find((f) => f.key === leading);
  const underway = lines.filter((f) => f !== lead && recorded(f));
  const untouched = lines.filter((f) => !recorded(f));
  // Before any work there is nothing to rank: the checklist's framework first, then the rest.
  const first = leadFramework(readiness)?.key;
  const choices = [...untouched].sort((a, b) => Number(b.key === first) - Number(a.key === first));
  const state = (f: Framework) => {
    const r = progress.get(f.key);
    return r && r.assessed > 0 ? t("line", { assessed: r.assessed, total: measures(r), implemented: r.implemented })
      : f.snapshot!.score === null ? t("lineUnscored") : t("lineScore", { score: percent(locale, f.snapshot!.score!) });
  };
  const started = lead !== undefined || underway.length > 0;
  return <Panel title={t("frameworks")} className="home-frameworks" actions={frameworks.length > 0
    ? <Link href={orgFrameworks(orgId)} className="text-link text-sm action-link">{t("allFrameworks")}</Link> : null}>
    {frameworks.length === 0 ? <div className="dashboard-empty"><h3>{d("emptyFrameworks")}</h3><p>{d("emptyFrameworksHelp")}</p></div> : <>
      {lead ? <LeadFramework key={lead.key} name={lead.name} r={progress.get(lead.key)!} orgId={orgId} role={role} /> : null}
      {underway.length > 0 ? <ul className="framework-lines">{underway.map((f) => <li key={f.key}>
        <Link href={orgFramework(orgId, f.key)}>{f.name}</Link><span className="framework-line-state">{state(f)}</span></li>)}</ul> : null}
      {started ? untouched.length > 0 ? <p className="framework-untouched">{t("untouched", { count: untouched.length })}</p> : null
        : <ul className="framework-lines">{choices.map((f) => <li key={f.key}><Link href={orgFramework(orgId, f.key)}>{f.name}</Link></li>)}</ul>}
    </>}
  </Panel>;
}

const LEGEND = ["implemented", "partial", "not_implemented", "not_applicable", "unassessed", "to_confirm"] as const;

/** What to do with the framework, for what this person can do (home-roles spec). Secondary: the first task of the
 *  queue has the home's one main button. An auditor has no queue, so theirs is the dossier. */
function LeadAction({ r, orgId, role }: { r: Readiness; orgId: string; role: Role }) {
  const t = useTranslations("cockpit.leadStep");
  if (!isContributor(role)) return <Link href={orgDossier(orgId, r.key)} className="button-primary">{t("dossier")}</Link>;
  if (!canReviewControls(role)) return <Link href={orgMyWork(orgId)} className="dashboard-button">{t("myWork")}</Link>;
  const step = nextStep(r);
  return <Link href={`${orgFramework(orgId, r.key)}${step.kind === "assess" ? ASSESS_HASH : step.kind === "confirm" ? EXCLUSIONS_HASH : ""}`} className="dashboard-button">{t(step.kind, { count: step.count })}</Link>;
}

function LeadFramework({ name, r, orgId, role = "admin" }: { name: string; r: Readiness; orgId: string; role?: Role }) {
  const t = useTranslations("cockpit");
  const format = useFormatter();
  const counts = { ...r, unassessed: measures(r) - r.assessed };
  return <div className="lead-framework">
    <h3><Link href={orgFramework(orgId, r.key)}>{name}</Link></h3>
    <p className="lead-figure">{t.rich("lead", { assessed: r.assessed, total: measures(r), key: (c) => <strong className="key-figure">{c}</strong>, rest: (c) => <span>{c}</span> })}</p>
    <ReadinessBar r={r} />
    <dl className="readiness-legend">{LEGEND.filter((s) => s !== "to_confirm" || r.to_confirm > 0).map((s) => <div key={s} data-readiness={s}>
      <dt>{t(`legend.${s}`)}</dt><dd>{format.number(counts[s])}</dd></div>)}</dl>
    <LeadAction r={r} orgId={orgId} role={role} />
    <AuditDate r={r} orgId={orgId} canEdit={canReviewControls(role)} />
    <WeakestAreas r={r} orgId={orgId} />
  </div>;
}

const AREAS = 3;

/** The pack's own groups with the most measures still open, each with its count and its place. */
function WeakestAreas({ r, orgId }: { r: Readiness; orgId: string }) {
  const t = useTranslations("cockpit");
  const id = useId();
  const areas = [...(r.groups ?? [])].filter((g) => g.open > 0).sort((a, b) => b.open - a.open || b.open / b.total - a.open / a.total).slice(0, AREAS);
  if (areas.length === 0) return null;
  return <section className="weakest-areas" aria-labelledby={id}>
    <h4 id={id}>{t("areas.title")}</h4>
    <ul>{areas.map((g) => <li key={g.prefix}>
      <Link className="text-link" href={`${orgFramework(orgId, r.key)}${GROUP_HASH}${encodeURIComponent(g.prefix)}`} lang={!g.title_en ? "es" : undefined}>{g.title_en ?? g.title_es}</Link>
      <span>{t("areas.open", { open: g.open, total: g.total })}</span>
    </li>)}</ul>
  </section>;
}
