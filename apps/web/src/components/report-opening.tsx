"use client";

import { useFormatter, useTranslations } from "next-intl";
import Link from "next/link";
import { cloneElement, type ReactElement, type ReactNode } from "react";
import type { Report } from "@/lib/api/report";
import { orgContinuity, orgFramework, orgFrameworks, orgGovernance, orgHome, orgIncidents, orgPolicies, orgRiskAnalyses, orgRisks } from "@/lib/org";
import { reportOpening } from "@/lib/summaries";
import { leadFramework } from "./getting-started";

/** How the measures implemented moved since the end of the month before. */
export function useChange() {
  const t = useTranslations("report");
  return (months: Report["frameworks"][number]["months"]) => {
    const n = months.at(-1)!.implemented - months.at(-2)!.implemented;
    return t(n === 0 ? "same" : n > 0 ? "more" : "fewer", { value: Math.abs(n) });
  };
}

/** The three statements a director reads first: where we stand, what got worse, what needs a decision. */
export function ReportOpening({ report: r, orgId }: { report: Report; orgId: string }) {
  const t = useTranslations("report");
  const format = useFormatter();
  const change = useChange();
  const to = (href: string) => function To(text: ReactNode) { return <Link href={href} className="text-link underline">{text}</Link>; };
  const joined = (parts: ReactElement[]) => format.list(parts.map((p, i) => cloneElement(p, { key: i })), { type: "conjunction" });
  const o = reportOpening(r);
  const lead = r.frameworks.find((f) => f.key === leadFramework(r.frameworks)?.key);
  const now = lead?.months.at(-1);
  const worse = [
    ...o.fewer.map((f) => <>{t.rich("worseFewer", { value: f.value, framework: f.name, link: to(orgFramework(orgId, f.key)) })}</>),
    ...(o.incidents.now > o.incidents.before ? [<>{t.rich("worseIncidents", { ...o.incidents, link: to(orgIncidents(orgId)) })}</>] : []),
    ...(o.late > 0 ? [<>{t.rich("worseLate", { value: o.late, link: to(orgHome(orgId)) })}</>] : []),
  ];
  const decide = ([["decidePolicies", o.policies, orgPolicies], ["decidePlans", o.plans, orgContinuity], ["decideMinutes", o.minutes, orgGovernance],
    ["decideAbove", o.above, orgRisks], ["decideRisks", o.risks, orgRiskAnalyses], ["decideObjectives", o.objectives, orgGovernance]] as const)
    .filter(([, value]) => value > 0).map(([key, value, page]) => <>{t.rich(key, { value, link: to(page(orgId)) })}</>);
  return <section className="dossier-section" aria-labelledby="report-opening">
    <h2 id="report-opening">{t("opening")}</h2>
    <dl className="report-opening">
      <div><dt>{t("where")}</dt><dd>{!lead || !now ? t.rich("whereNothing", { link: to(orgFrameworks(orgId)) })
        : now.implemented === 0 ? t.rich("whereNone", { framework: lead.name, value: lead.total, link: to(orgFramework(orgId, lead.key)) })
          : t.rich("whereText", { framework: lead.name, done: now.implemented, total: lead.total, change: change(lead.months), bare: now.unevidenced, link: to(orgFramework(orgId, lead.key)) })}</dd></div>
      <div><dt>{t("worse")}</dt><dd>{worse.length === 0 ? t("worseNothing") : <ul>{worse.map((w, i) => <li key={i}>{w}</li>)}</ul>}</dd></div>
      <div><dt>{t("decide")}</dt><dd>{decide.length === 0 ? t("decideNothing") : t.rich("decideText", { list: () => joined(decide) })}</dd></div>
    </dl>
  </section>;
}
