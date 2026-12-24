"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { type Report, useReport } from "@/lib/api/report";
import { type Membership, orgHome } from "@/lib/org";
import { useReportDocument, useReportText } from "@/lib/report-document";
import { DownloadDocument } from "./download-document";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";

/** Months offered in the picker, newest first. */
const MONTHS_BACK = 24;

/** The last months up to `latest` ("YYYY-MM"), as values. A select, not `<input type="month">`, so
 *  the month reads in the interface language rather than the browser's (console-unification spec). */
export function monthsUpTo(latest: string, count = MONTHS_BACK): string[] {
  const [y, m] = latest.split("-").map(Number) as [number, number];
  return Array.from({ length: count }, (_, i) => {
    const d = new Date(Date.UTC(y, m - 1 - i, 1));
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
  });
}

/** The monthly report for management (management-report spec): printable, counts only. */
export function ReportView({ org, initialMonth }: { org: Membership; initialMonth: string }) {
  const t = useTranslations("report");
  const [month, setMonth] = useState(initialMonth);
  const monthId = useId();
  const { month: label } = useReportText();
  const describe = useReportDocument();
  const query = useReport(org.organization_id, month);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }];
  return <div className="dossier">
    <div className="dossier-toolbar">
      <PageHeader crumbs={crumbs} title={t("title")} help={t("intro")}
        actions={<><button type="button" className="button-primary" onClick={() => window.print()} disabled={!query.data}>{t("print")}</button>
          {query.data ? <DownloadDocument describe={() => describe(query.data, org.organization_name)} /> : null}</>} />
      <p className="routine-form"><span><label htmlFor={monthId}>{t("month")}</label>
        <select id={monthId} value={month} onChange={(e) => setMonth(e.target.value)}>
          {monthsUpTo(initialMonth).map((m) => <option key={m} value={m}>{label(m)}</option>)}
        </select></span></p>
    </div>
    {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Body report={query.data} orgName={org.organization_name} />}
  </div>;
}

function Body({ report, orgName }: { report: Report; orgName: string }) {
  const t = useTranslations("report");
  const d = useTranslations("dossier");
  const format = useFormatter();
  const text = useReportText();
  const monthName = text.month(report.month);
  const done = text.done(report.done);
  return <>
    <section className="dossier-section" aria-labelledby="report-cover">
      <p className="text-sm text-muted">{t("kicker")}</p>
      <h2 id="report-cover" className="page-title">{orgName} · {monthName}</h2>
      <p className="notice">{t("notCertification")}</p>
    </section>
    <section className="dossier-section" aria-labelledby="report-done">
      <h2 id="report-done">{t("done", { month: monthName })}</h2>
      {done.length === 0 ? <p className="text-muted">{t("nothingDone")}</p>
        : <dl className="dossier-counts">{done.map(([label, n]) =>
          <div key={label}><dt>{label}</dt><dd className="tabular-nums">{format.number(n)}</dd></div>)}</dl>}
    </section>
    <section className="dossier-section" aria-labelledby="report-status">
      <h2 id="report-status">{t("status")}</h2>
      <p className="text-sm text-muted">{t("statusHelp")}</p>
      {report.frameworks.length === 0 ? <p className="text-muted">{t("noFrameworks")}</p>
        : <div className="table-region" role="group" aria-label={t("status")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("framework")}</th><th scope="col">{t("assessed")}</th><th scope="col">{t("implemented")}</th><th scope="col">{t("overdue")}</th><th scope="col">{t("review")}</th></tr></thead>
          <tbody>{report.frameworks.map((f) => <tr key={f.key}>
            <td data-label={t("framework")}>{f.name}</td><td data-label={t("assessed")} className="tabular-nums">{text.assessed(f)}</td>
            <td data-label={t("implemented")} className="tabular-nums">{format.number(f.implemented)}</td><td data-label={t("overdue")} className="tabular-nums">{format.number(f.overdue)}</td>
            <td data-label={t("review")}>{text.review(f)}</td>
          </tr>)}</tbody>
        </table></div>}
    </section>
    <section className="dossier-section" aria-labelledby="report-due">
      <h2 id="report-due">{t("due")}</h2>
      {report.due.length === 0 ? <p className="text-muted">{t("nothingDue")}</p>
        : <ul className="dossier-list">{report.due.map((i) =>
          <li key={`${i.kind}:${i.item_id ?? i.id}:${i.clock?.en ?? ""}`} data-severity={i.overdue ? "overdue" : undefined}>{text.due(i)}</li>)}</ul>}
    </section>
    <section className="dossier-section" aria-labelledby="report-signature">
      <h2 id="report-signature">{d("signature")}</h2>
      <div className="dossier-signature">
        {(["name", "role", "date", "sign"] as const).map((k) => <p key={k}><span>{d(`signer.${k}`)}</span><span className="dossier-line" /></p>)}
      </div>
    </section>
  </>;
}
