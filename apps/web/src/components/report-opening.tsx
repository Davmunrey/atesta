"use client";

import { useFormatter, useTranslations } from "next-intl";
import Link from "next/link";
import { Fragment } from "react";
import type { Report } from "@/lib/api/report";
import { type Statement, useReportText } from "@/lib/report-document";

/** The three statements a director reads first: where we stand, what got worse, what needs a decision. */
export function ReportOpening({ report, orgId }: { report: Report; orgId: string }) {
  const t = useTranslations("report");
  const format = useFormatter();
  const text = useReportText();
  const { where, worse, decide } = text.opening(report);
  const say = (s: Statement) => <Fragment key={`${s.key}:${s.href(orgId)}`}>{t.rich(s.key, { ...s.values, link: (text) => <Link href={s.href(orgId)} className="text-link underline">{text}</Link> })}</Fragment>;
  return <section className="dossier-section" aria-labelledby="report-opening">
    <h2 id="report-opening">{t("opening")}</h2>
    <dl className="report-opening">
      <div><dt>{t("where")}</dt><dd>{say(where)}</dd></div>
      <div><dt>{t("worse")}</dt><dd>{worse.length === 0 ? text.worseNothing(report) : <ul>{worse.map((s) => <li key={`${s.key}:${s.href(orgId)}`}>{say(s)}</li>)}</ul>}</dd></div>
      <div><dt>{t("decide")}</dt><dd>{decide.length === 0 ? t("decideNothing") : t.rich("decideText", { list: () => format.list(decide.map(say), { type: "conjunction" }) })}</dd></div>
    </dl>
  </section>;
}
