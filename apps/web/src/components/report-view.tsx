"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { type Report, useReport } from "@/lib/api/report";
import { type Membership, orgHome } from "@/lib/org";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";
import { ObjectivesTable, RiskSection } from "./management-facts";
import { RecordFacts } from "./record-facts";
import { ReportOpening, useChange } from "./report-opening";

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

const DONE = ["measures_assessed", "assessments_reviewed", "evidence_by_people", "evidence_by_tools", "policies_approved",
  "access_reviews_closed", "trainings_closed", "incidents_recorded", "incidents_closed", "deadlines_met", "suppliers_reviewed", "audits_concluded", "continuity_tests", "minutes_approved",
  "privacy_requests_received", "privacy_requests_answered", "processing_registers_confirmed", "people_joined"] as const;

/** The monthly report for management (management-report spec): printable, counts only. */
export function ReportView({ org, initialMonth, asked = null }: { org: Membership; initialMonth: string; asked?: string | null }) {
  const t = useTranslations("report");
  const offered = monthsUpTo(initialMonth);
  // The monthly email links to the month it reports; one older than the picker's is added to it.
  const linked = asked && /^\d{4}-(0[1-9]|1[0-2])$/.test(asked) && asked <= initialMonth ? asked : null;
  const [month, setMonth] = useState(linked ?? initialMonth);
  const [short, setShort] = useState(false);
  const monthId = useId();
  const format = useFormatter();
  const label = (value: string) => format.dateTime(new Date(`${value}-01T12:00:00Z`), { month: "long", year: "numeric", timeZone: "UTC" });
  const query = useReport(org.organization_id, month);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }];
  return <div className={`dossier report${short ? " report-short" : ""}`}>
    <div className="dossier-toolbar">
      <PageHeader crumbs={crumbs} title={t("title")} description={t("intro")}
        actions={<button type="button" className="button-primary" onClick={() => window.print()} disabled={!query.data || query.isFetching}>{t("print")}</button>} />
      <p className="routine-form"><span><label htmlFor={monthId}>{t("month")}</label>
        <select id={monthId} value={month} onChange={(e) => setMonth(e.target.value)}>
          {(linked && !offered.includes(linked) ? [...offered, linked] : offered).map((m) => <option key={m} value={m}>{label(m)}</option>)}
        </select></span>
        <span><label htmlFor={`${monthId}-version`}>{t("version")}</label>
          <select id={`${monthId}-version`} value={short ? "short" : "full"} onChange={(e) => setShort(e.target.value === "short")} aria-describedby={short ? `${monthId}-help` : undefined}>
            {(["full", "short"] as const).map((v) => <option key={v} value={v}>{t(`versions.${v}`)}</option>)}
          </select>{short ? <span id={`${monthId}-help`} className="text-sm text-muted">{t("shortHelp")}</span> : null}</span></p>
    </div>
    {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Body report={query.data} orgId={org.organization_id} orgName={org.organization_name} short={short} />}
  </div>;
}

function Body({ report, orgId, orgName, short }: { report: Report; orgId: string; orgName: string; short: boolean }) {
  const t = useTranslations("report");
  const d = useTranslations("dossier");
  const g = useTranslations("governance");
  const due = useTranslations("cockpit.attention.due");
  const format = useFormatter();
  const english = useLocale() === "en";
  const monthName = format.dateTime(new Date(`${report.month}-01T12:00:00Z`), { month: "long", year: "numeric", timeZone: "UTC" });
  const sum = (done: Report["done"]) => DONE.reduce((n, k) => n + done[k], 0);
  const previous = report.history.at(-1)!;
  const moved = DONE.filter((k) => report.done[k] > 0 || previous.done[k] > 0);
  const month = (value: string) => format.dateTime(new Date(`${value}-01T12:00:00Z`), { month: "short", year: "2-digit", timeZone: "UTC" });
  const months = [...report.history, { month: report.month, done: report.done }];
  const trend = months.some((m) => sum(m.done) > 0) && report.history.some((m) => sum(m.done) > 0);
  const change = useChange();
  return <>
    <section className="dossier-section" aria-labelledby="report-cover">
      <p className="text-sm text-muted">{t("kicker")}</p>
      <h2 id="report-cover" className="page-title">{orgName} · {monthName}</h2>
      <p className="notice">{t("notCertification")}</p>
    </section>
    <ReportOpening report={report} orgId={orgId} />
    <section className="dossier-section" aria-labelledby="report-status">
      <h2 id="report-status">{t("status")}</h2>
      <p className="text-sm text-muted">{t(report.status_is_current ? "statusNow" : "statusEnd")}</p>
      {report.frameworks.length === 0 ? <p className="text-muted">{t("noFrameworks")}</p>
        : <div className="table-region" role="group" aria-label={g("tableOf", { name: t("status") })} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("framework")}</th><th scope="col">{t("assessed")}</th><th scope="col">{t("implemented")}</th><th scope="col">{t("overdue")}</th><th scope="col">{t("review")}</th></tr></thead>
          <tbody>{report.frameworks.map((f) => <tr key={f.key}>
            <td data-label={t("framework")}>{f.name}</td><td data-label={t("assessed")} className="tabular-nums">{t("ofTotal", { done: f.months.at(-1)!.assessed, total: f.total })}</td>
            <td data-label={t("implemented")} className="tabular-nums">{format.number(f.months.at(-1)!.implemented)}<span className="block text-sm text-muted">{change(f.months)}</span>{f.months.at(-1)!.unevidenced > 0 ? <span className="block text-sm text-muted">{t("unevidenced", { value: f.months.at(-1)!.unevidenced })}</span> : null}</td><td data-label={t("overdue")} className="tabular-nums">{format.number(f.overdue)}</td>
            <td data-label={t("review")}>{f.review_on ? format.dateTime(new Date(`${f.review_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : t("noReview")}</td>
          </tr>)}</tbody>
        </table></div>}
    </section>
    <section className="dossier-section" aria-labelledby="report-done">
      <h2 id="report-done">{t("done", { month: monthName })}</h2>
      {sum(report.done) === 0 ? <p className="text-muted">{t("nothingDone")}</p> : null}
      {moved.length > 0 ? <dl className="dossier-counts">{moved.map((k) =>
        <div key={k}><dt>{t(`lines.${k}`)}</dt><dd className="tabular-nums">{format.number(report.done[k])}</dd><dd className="report-before">{t("before", { value: previous.done[k] })}</dd></div>)}</dl> : null}
    </section>
    {short ? <ShortFacts report={report} /> : <>
      {trend ? <section className="dossier-section" aria-labelledby="report-trend">
        <h2 id="report-trend">{t("trend")}</h2>
        <div className="table-region" role="region" aria-label={g("tableOf", { name: t("trend") })} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("monthColumn")}</th><th scope="col">{t("activity")}</th>{report.frameworks.map((f) => <th key={f.key} scope="col">{t("implementedIn", { framework: f.name })}</th>)}</tr></thead>
          <tbody>{months.map((m, i) => <tr key={m.month}><th scope="row" data-label={t("monthColumn")}>{month(m.month)}</th><td data-label={t("activity")} className="tabular-nums">{format.number(sum(m.done))}</td>
            {report.frameworks.map((f) => <td key={f.key} data-label={t("implementedIn", { framework: f.name })} className="tabular-nums">{format.number(f.months[i]!.implemented)}</td>)}</tr>)}</tbody>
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
        <dl className="dossier-counts">{(["open", "overdue", "closed"] as const).map((k) => <div key={k}><dt>{t(`actionLines.${k}`)}</dt><dd className="tabular-nums">{format.number(report.actions![k])}</dd></div>)}</dl>
      </section> : null}
      {report.objectives.length > 0 ? <section className="dossier-section" aria-labelledby="report-objectives">
        <h2 id="report-objectives">{t("objectives")}</h2>
        <p className="text-sm text-muted">{t("asOfToday")}</p>
        <ObjectivesTable objectives={report.objectives} label={t("objectives")} />
      </section> : null}
      <section className="dossier-section" aria-labelledby="report-due">
        <h2 id="report-due">{t("due")}</h2>
        {report.due.length === 0 ? <p className="text-muted">{t("nothingDue")}</p>
          : <ul className="dossier-list">{report.due.map((i) => {
            const date = i.due_on ? format.dateTime(new Date(`${i.due_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) : "";
            const text = i.kind === "incident_clock" && i.clock && i.due_at
              ? due("incident_clock", { clock: english ? i.clock.en : i.clock.es, framework: i.clock.framework, title: i.title,
                when: due(i.overdue ? "clockOverdue" : "clockRunning", { time: format.dateTime(new Date(i.due_at), { dateStyle: "medium", timeStyle: "short" }) }) })
              : i.kind === "control_worsened"
              ? due("control_worsened", { title: english ? i.title_en ?? i.title : i.title, date: i.detected_on ? format.dateTime(new Date(`${i.detected_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) : "" })
              : due(i.kind === "privacy_register_review" && !i.due_on ? "privacy_register_unconfirmed" : i.kind as "policy_review", { title: i.title, date });
            return <li key={`${i.kind}:${i.item_id ?? i.id}:${i.clock?.en ?? ""}`} data-severity={i.overdue ? "overdue" : undefined}>{text}</li>;
          })}</ul>}
      </section>
    </>}
    <section className="dossier-section" aria-labelledby="report-sign">
      <h2 id="report-sign">{t("sign")}</h2>
      <div className="dossier-signature" aria-label={d("signature")}>
        {(["name", "role", "date", "sign"] as const).map((k) => <p key={k}><span>{d(`signer.${k}`)}</span><span className="dossier-line" /></p>)}
      </div>
    </section>
  </>;
}

/** The one-page version says how many, never which: a title somebody wrote can name a person. */
function ShortFacts({ report: r }: { report: Report }) {
  const t = useTranslations("report");
  const late = r.due.filter((d) => d.overdue).length;
  const undated = r.due.filter((d) => !d.overdue && !d.due_on && !d.due_at).length;
  const current = r.risks.filter((x) => x.accepted_on);
  const register = r.register_risks?.categories ?? [];
  const total = (k: "open" | "unevaluated" | "review_overdue") => register.reduce((n, c) => n + c[k], 0);
  return <section className="dossier-section" aria-labelledby="report-short">
    <h2 id="report-short">{t("short")}</h2>
    <RecordFacts facts={[
      ...(register.length > 0 ? [[t("risks"), t("shortRegister", { open: total("open"), above: r.register_risks!.above.length, unevaluated: total("unevaluated"), late: total("review_overdue") })] as const] : []),
      ...(r.risks.length > 0 ? [[t("shortAnalyses"), t("shortRisks", { current: current.length, late: current.filter((x) => x.overdue).length, open: r.risks.length - current.length })] as const] : []),
      ...(r.actions ? [[t("actions"), t("shortActions", r.actions)] as const] : []),
      ...(r.objectives.length > 0 ? [[t("objectives"), t("shortObjectives", { on: r.objectives.filter((o) => o.on_target).length, total: r.objectives.length })] as const] : []),
      [t("due"), t("shortDue", { soon: r.due.length - late - undated, late, undated })],
    ]} />
  </section>;
}
