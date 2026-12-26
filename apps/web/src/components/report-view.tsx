"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { type Report, useReport } from "@/lib/api/report";
import { type Membership, orgHome } from "@/lib/org";
import { useReportDocument, useReportText } from "@/lib/report-document";
import { DownloadDocument } from "./download-document";
import { useBrand } from "@/lib/api/brand";
import { PreparedWith } from "./brand";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";
import { ObjectivesTable, RiskSection } from "./management-facts";
import { RecordFacts } from "./record-facts";
import { ReportOpening } from "./report-opening";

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
export function ReportView({ org, initialMonth, asked = null }: { org: Membership; initialMonth: string; asked?: string | null }) {
  const t = useTranslations("report");
  // The monthly email links to the month it reports; one older than the picker's is added to it.
  const linked = asked && /^\d{4}-(0[1-9]|1[0-2])$/.test(asked) && asked <= initialMonth ? asked : null;
  const [month, setMonth] = useState(linked ?? initialMonth);
  const [short, setShort] = useState(false);
  const monthId = useId();
  const { month: label } = useReportText();
  const describe = useReportDocument();
  const brand = useBrand(org.organization_id); // the cover carries it, so printing waits for it
  const query = useReport(org.organization_id, month);
  // No month before the organization joined; kept while another month loads.
  const [joined, setJoined] = useState<string | null>(null);
  if (query.data && query.data.joined_month !== joined) setJoined(query.data.joined_month);
  const months = monthsUpTo(initialMonth).filter((m) => joined === null || m === month || m >= joined);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }];
  return <div className={`dossier report${short ? " report-short" : ""}`}>
    <div className="dossier-toolbar">
      <PageHeader crumbs={crumbs} title={t("title")} help={t("intro")}
        actions={<><button type="button" className="button-primary" onClick={() => window.print()} disabled={!query.data || query.isFetching || brand.isPending}>{t("print")}</button>
          {query.data ? <DownloadDocument orgId={org.organization_id} describe={() => describe(query.data, org.organization_name, short)} /> : null}</>} />
      <p className="routine-form"><span><label htmlFor={monthId}>{t("month")}</label>
        <select id={monthId} value={month} onChange={(e) => setMonth(e.target.value)}>
          {(linked && !months.includes(linked) ? [...months, linked] : months).map((m) => <option key={m} value={m}>{label(m)}</option>)}
        </select></span>
        <span><label htmlFor={`${monthId}-version`}>{t("version")}</label>
          <select id={`${monthId}-version`} value={short ? "short" : "full"} onChange={(e) => setShort(e.target.value === "short")} aria-describedby={short ? `${monthId}-help` : undefined}>
            {(["full", "short"] as const).map((v) => <option key={v} value={v}>{t(`versions.${v}`)}</option>)}
          </select>{short ? <span id={`${monthId}-help`} className="text-sm text-muted">{t("shortHelp")}</span> : null}</span></p>
    </div>
    {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Body report={query.data} org={org} short={short} />}
  </div>;
}

function Body({ report, org, short }: { report: Report; org: Membership; short: boolean }) {
  const t = useTranslations("report");
  const d = useTranslations("dossier");
  const g = useTranslations("governance");
  const format = useFormatter();
  const text = useReportText();
  const monthName = text.month(report.month);
  const done = text.done(report);
  const trend = text.trend(report);
  return <>
    <section className="dossier-section" aria-labelledby="report-cover">
      <p className="text-sm text-muted">{t("kicker")}</p>
      <h2 id="report-cover" className="page-title">{org.organization_name} · {monthName}</h2>
      <PreparedWith orgId={org.organization_id} />
      <p className="notice">{t("notCertification")}</p>
    </section>
    <ReportOpening report={report} orgId={org.organization_id} />
    <section className="dossier-section" aria-labelledby="report-status">
      <h2 id="report-status">{t("status")}</h2>
      <p className="text-sm text-muted">{t(report.status_is_current ? "statusNow" : "statusEnd")}</p>
      {text.notValidated(report) ? <p className="text-sm text-muted">{text.notValidated(report)}</p> : null}
      {report.frameworks.length === 0 ? <p className="text-muted">{text.noStatus(report)}</p>
        : <div className="table-region" role="group" aria-label={g("tableOf", { name: t("status") })} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("framework")}</th><th scope="col">{t("assessed")}</th><th scope="col">{t("implemented")}</th><th scope="col">{t("overdue")}</th><th scope="col">{t("review")}</th></tr></thead>
          <tbody>{report.frameworks.map((f) => <tr key={f.key}>
            <td data-label={t("framework")}>{f.name}</td><td data-label={t("assessed")} className="tabular-nums">{text.assessed(f)}</td>
            <td data-label={t("implemented")} className="tabular-nums">{format.number(f.months.at(-1)!.implemented)}<span className="block text-sm text-muted">{text.change(f)}</span>{text.unevidenced(f) ? <span className="block text-sm text-muted">{text.unevidenced(f)}</span> : null}</td>
            <td data-label={t("overdue")} className="tabular-nums">{format.number(f.overdue)}</td><td data-label={t("review")}>{text.review(f)}</td>
          </tr>)}</tbody>
        </table></div>}
    </section>
    <section className="dossier-section" aria-labelledby="report-done">
      <h2 id="report-done">{t("done", { month: monthName })}</h2>
      {text.nothingDone(report) ? <p className="text-muted">{t("nothingDone")}</p> : null}
      {done.length > 0 ? <dl className="dossier-counts">{done.map(([label, n, before]) =>
        <div key={label}><dt>{label}</dt><dd className="tabular-nums">{format.number(n)}</dd><dd className="report-before">{t("before", { value: before })}</dd></div>)}</dl> : null}
    </section>
    {short ? <section className="dossier-section" aria-labelledby="report-short">
      <h2 id="report-short">{t("short")}</h2>
      <RecordFacts facts={text.short(report)} />
    </section> : <>
      {trend.length > 0 ? <section className="dossier-section" aria-labelledby="report-trend">
        <h2 id="report-trend">{t("trend")}</h2>
        <div className="table-region" role="group" aria-label={g("tableOf", { name: t("trend") })} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("monthColumn")}</th><th scope="col">{t("activity")}</th>{report.frameworks.map((f) => <th key={f.key} scope="col">{t("implementedIn", { framework: f.name })}</th>)}</tr></thead>
          <tbody>{trend.map((m) => <tr key={m.month}><th scope="row" data-label={t("monthColumn")}>{m.month}</th><td data-label={t("activity")} className="tabular-nums">{format.number(m.activity)}</td>
            {report.frameworks.map((f, i) => <td key={f.key} data-label={t("implementedIn", { framework: f.name })} className="tabular-nums">{format.number(m.implemented[i]!)}</td>)}</tr>)}</tbody>
        </table></div>
      </section> : null}
      {report.register_risks || report.risks.length > 0 ? <section className="dossier-section" aria-labelledby="report-risks">
        <h2 id="report-risks">{t("risks")}</h2>
        <p className="text-sm text-muted">{t("asOfToday")}</p>
        <RiskSection register={report.register_risks} risks={report.risks} />
      </section> : null}
      {report.actions ? <section className="dossier-section" aria-labelledby="report-actions">
        <h2 id="report-actions">{t("actions")}</h2>
        <p className="text-sm text-muted">{t("actionsHelp")}</p>
        <dl className="dossier-counts">{text.actions(report.actions).map(([label, n]) => <div key={label}><dt>{label}</dt><dd className="tabular-nums">{format.number(n)}</dd></div>)}</dl>
      </section> : null}
      {report.objectives.length > 0 ? <section className="dossier-section" aria-labelledby="report-objectives">
        <h2 id="report-objectives">{t("objectives")}</h2>
        <p className="text-sm text-muted">{t("asOfToday")}</p>
        <ObjectivesTable objectives={report.objectives} label={t("objectives")} />
      </section> : null}
      <section className="dossier-section" aria-labelledby="report-due">
        <h2 id="report-due">{t("due")}</h2>
        {report.due.length === 0 ? <p className="text-muted">{t("nothingDue")}</p>
          : <ul className="dossier-list">{report.due.map((i) =>
            <li key={`${i.kind}:${i.item_id ?? i.id}:${i.clock?.en ?? ""}`} data-severity={i.overdue ? "overdue" : undefined}>{text.due(i)}</li>)}</ul>}
      </section>
    </>}
    <section className="dossier-section" aria-labelledby="report-sign">
      <h2 id="report-sign">{t("sign")}</h2>
      <div className="dossier-signature" role="group" aria-label={d("signature")}>
        {(["name", "role", "date", "sign"] as const).map((k) => <p key={k}><span>{d(`signer.${k}`)}</span><span className="dossier-line" /></p>)}
      </div>
    </section>
  </>;
}
