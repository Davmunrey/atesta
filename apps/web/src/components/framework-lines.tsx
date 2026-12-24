"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import type { components } from "@/lib/api/schema";
import type { Readiness } from "@/lib/api/register-hooks";
import { percent } from "@atesta/ui/format";
import { ASSESS_HASH, orgFramework, orgFrameworks } from "@/lib/org";
import { Panel } from "@atesta/ui/page-frame";
import { leadFramework } from "./getting-started";
import { nextStep, ReadinessBar } from "./readiness";

type Framework = components["schemas"]["FrameworkSummary"];

/**
 * Where the organization stands (console-redesign spec): the lead framework with its key figure,
 * the segmented bar, its written legend and the next step; then one line per other framework with
 * recorded work. Frameworks nobody has started are one line that leads to the full list.
 */
export function FrameworkLines({ frameworks, readiness, orgId }: { frameworks: Framework[]; readiness: Readiness[]; orgId: string }) {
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
  const lead = lines.find((f) => assessed(f) > 0);
  const underway = lines.filter((f) => f !== lead && recorded(f));
  const untouched = lines.filter((f) => !recorded(f));
  // Before any work there is nothing to rank: the checklist's framework first, then the rest.
  const first = leadFramework(readiness)?.key;
  const choices = [...untouched].sort((a, b) => Number(b.key === first) - Number(a.key === first));
  const state = (f: Framework) => {
    const r = progress.get(f.key);
    return r && r.assessed > 0 ? t("line", { assessed: r.assessed, total: r.total, implemented: r.implemented })
      : f.snapshot!.score === null ? t("lineUnscored") : t("lineScore", { score: percent(locale, f.snapshot!.score!) });
  };
  const started = lead !== undefined || underway.length > 0;
  return <Panel title={t("frameworks")} className="home-frameworks" actions={frameworks.length > 0
    ? <Link href={orgFrameworks(orgId)} className="text-link text-sm action-link">{t("allFrameworks")}</Link> : null}>
    {frameworks.length === 0 ? <div className="dashboard-empty"><h3>{d("emptyFrameworks")}</h3><p>{d("emptyFrameworksHelp")}</p></div> : <>
      {lead ? <LeadFramework name={lead.name} r={progress.get(lead.key)!} orgId={orgId} /> : null}
      {underway.length > 0 ? <ul className="framework-lines">{underway.map((f) => <li key={f.key}>
        <Link href={orgFramework(orgId, f.key)}>{f.name}</Link><span className="framework-line-state">{state(f)}</span></li>)}</ul> : null}
      {started ? untouched.length > 0 ? <p className="framework-untouched">{t("untouched", { count: untouched.length })}</p> : null
        : <ul className="framework-lines">{choices.map((f) => <li key={f.key}><Link href={orgFramework(orgId, f.key)}>{f.name}</Link></li>)}</ul>}
    </>}
  </Panel>;
}

const LEGEND = ["implemented", "partial", "not_implemented", "not_applicable", "unassessed"] as const;

function LeadFramework({ name, r, orgId }: { name: string; r: Readiness; orgId: string }) {
  const t = useTranslations("cockpit");
  const format = useFormatter();
  const step = nextStep(r);
  const counts = { ...r, unassessed: r.total - r.assessed };
  return <div className="lead-framework">
    <h3><Link href={orgFramework(orgId, r.key)}>{name}</Link></h3>
    <p className="lead-figure">{t.rich("lead", { assessed: r.assessed, total: r.total, key: (c) => <strong className="key-figure">{c}</strong>, rest: (c) => <span>{c}</span> })}</p>
    <ReadinessBar r={r} />
    <dl className="readiness-legend">{LEGEND.map((s) => <div key={s} data-readiness={s}>
      <dt>{t(`legend.${s}`)}</dt><dd>{format.number(counts[s])}</dd></div>)}</dl>
    <Link href={`${orgFramework(orgId, r.key)}${step.kind === "assess" ? ASSESS_HASH : ""}`} className="button-primary">{t(`leadStep.${step.kind}`, { count: step.count })}</Link>
  </div>;
}
