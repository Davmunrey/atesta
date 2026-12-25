"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useState } from "react";
import { type EmployeeReport, useCloseReportLink, useDismissReport, useEmployeeReports, useOpenReportLink, useReportIncident } from "@/lib/api/employees";
import { usePageShown } from "@/lib/late-answers";
import { goTo } from "@/lib/navigation";
import { type Membership, orgIncident, REPORTS_ID } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { CreatePanel, useCreatePanel } from "./create-panel";
import { IncidentForm } from "./incident-form";

/** What the team reports through its link, and what someone decides about it (employee-training spec). */
export function EmployeeReportsPanel({ org }: { org: Membership }) {
  const t = useTranslations("routines.reports");
  const reports = useEmployeeReports(org.organization_id);
  const shown = usePageShown();
  const ready = reports.data !== undefined;
  // The home links here; the panel is found once the page and its reports are drawn.
  useEffect(() => { if (shown && ready && window.location.hash === `#${REPORTS_ID}`) document.getElementById(REPORTS_ID)?.scrollIntoView({ block: "start" }); }, [shown, ready]);
  const waiting = reports.data?.reports.filter((r) => !r.decision) ?? [];
  const decided = reports.data?.reports.filter((r) => r.decision) ?? [];
  return <div id={REPORTS_ID} className="employee-reports"><Panel title={t("title")} help={t("help")}>
    {reports.isPending ? <Loading label={t("loading")} /> : reports.isError ? <LoadError error={reports.error} onRetry={() => void reports.refetch()} /> : <div className="grid gap-4">
      <ReportLink org={org} link={reports.data.link} />
      {reports.data.reports.length === 0 ? reports.data.link.url ? <p className="text-muted">{t("none")}</p> : null : <>
        <p role="status"><strong>{t("waiting", { count: reports.data.waiting })}</strong></p>
        {waiting.length > 0 ? <ul className="report-list">{waiting.map((r) => <li key={r.id}><Waiting orgId={org.organization_id} report={r} /></li>)}</ul> : null}
        {decided.length > 0 ? <details><summary>{t("decidedList", { count: decided.length })}</summary>
          <ul className="report-list">{decided.map((r) => <li key={r.id}><Said report={r} /><Decided orgId={org.organization_id} report={r} /></li>)}</ul></details> : null}
      </>}
    </div>}
  </Panel></div>;
}

function ReportLink({ org, link }: { org: Membership; link: { url: string | null; available: boolean } }) {
  const t = useTranslations("routines.reports");
  const id = useId();
  const open = useOpenReportLink(org.organization_id);
  const close = useCloseReportLink(org.organization_id);
  const [asking, setAsking] = useState<"replace" | "close" | null>(null);
  const [copied, setCopied] = useState(false);
  const admin = canReviewControls(org.role);
  const busy = open.isPending || close.isPending;
  const failed = open.error ?? close.error;
  const done = { onSettled: () => { setAsking(null); setCopied(false); } };
  async function copy(url: string) {
    try { await navigator.clipboard.writeText(url); setCopied(true); } catch { setCopied(false); }
  }
  if (!link.available) return <p className="text-muted">{t("unavailable")}</p>;
  return <div className="grid gap-3">
    {link.url ? <span className="link-once-row"><label htmlFor={id} className="sr-only">{t("linkLabel")}</label>
      <input id={id} readOnly value={link.url} className="field" onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="dashboard-button" onClick={() => void copy(link.url!)}>{t(copied ? "copied" : "copy")}</button></span>
      : <p>{t("closedLink")}</p>}
    {!admin ? null : asking ? <div className="confirm-row" role="group" aria-label={t(asking === "replace" ? "replace" : "closeLink")}><p>{t(asking === "replace" ? "replaceAsk" : "closeAsk")}</p>
      <button type="button" className="button-danger" disabled={busy} onClick={() => (asking === "replace" ? open.mutate(undefined, done) : close.mutate(undefined, done))}>{t(asking === "replace" ? "confirmReplace" : "confirmClose")}</button>
      <button type="button" className="dashboard-button" onClick={() => setAsking(null)}>{t("cancel")}</button></div>
      : <div className="form-actions">{link.url ? <><button type="button" className="dashboard-button" onClick={() => setAsking("replace")}>{t("replace")}</button>
        <button type="button" className="dashboard-button" onClick={() => setAsking("close")}>{t("closeLink")}</button></>
        : <button type="button" className="dashboard-button" disabled={busy} onClick={() => open.mutate(undefined, done)}>{t("open")}</button>}</div>}
    {failed ? <ErrorMessage error={failed} /> : null}
  </div>;
}

/** Their own words: text, whatever it holds (rule 5). */
function Said({ report: r }: { report: EmployeeReport }) {
  const t = useTranslations("routines.reports");
  const format = useFormatter();
  const time = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  return <><p className="typed-lines">{r.what}</p>
    <p className="text-sm text-muted">{[r.name ? t("from", { name: r.name }) : t("anonymous"), ...(r.contact ? [t("contact", { contact: r.contact })] : []), t("noticed", { time: time(r.noticed_at) }), t("received", { time: time(r.received_at) })].join(" · ")}</p></>;
}

function Decided({ orgId, report: r }: { orgId: string; report: EmployeeReport }) {
  const t = useTranslations("routines.reports");
  const format = useFormatter();
  const d = r.decision!;
  return <p className="text-sm">{d.incident_id ? <Link href={orgIncident(orgId, d.incident_id)} className="text-link underline">{t("becameIncident")}</Link> : t("dismissed", { note: d.note })}
    <span className="block text-muted">{t("decided", { by: d.decided_by ?? t("someone"), time: format.dateTime(new Date(d.decided_at), { dateStyle: "medium", timeStyle: "short" }) })}</span></p>;
}

function Waiting({ orgId, report: r }: { orgId: string; report: EmployeeReport }) {
  const t = useTranslations("routines.reports");
  const incident = useReportIncident(orgId, r.id, (made) => goTo(orgIncident(orgId, made.id)));
  const dismiss = useDismissReport(orgId, r.id);
  const panel = useCreatePanel();
  const [closing, setClosing] = useState(false);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    dismiss.mutate(String(new FormData(e.currentTarget).get("note") ?? ""));
  }
  return <><Said report={r} />
    {closing ? <form onSubmit={submit} className="routine-form"><span className="routine-form-wide"><label htmlFor={id}>{t("why")}</label><input id={id} name="note" required maxLength={1000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={dismiss.isPending}>{t("saveDismiss")}</button><button type="button" className="dashboard-button" onClick={() => setClosing(false)}>{t("cancel")}</button></div>
      {dismiss.isError ? <ErrorMessage error={dismiss.error} /> : null}</form>
      : <div className="form-actions"><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={panel.show}>{t("incident")}</button>
        <button type="button" className="dashboard-button" onClick={() => setClosing(true)}>{t("dismiss")}</button></div>}
    <CreatePanel panel={panel} title={t("incident")} description={t("incidentHelp")}>
      <p className="reported-words typed-lines">{r.what}</p>
      <IncidentForm orgId={orgId} create={incident} aware={r.received_at} />
    </CreatePanel></>;
}
