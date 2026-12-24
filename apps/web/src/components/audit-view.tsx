"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Audit, type AuditFinding, type AuditFindingInput, FINDING_KINDS, useAudit, useChangeAudit, useConcludeAudit, useOpenFindingAction, useRecordFinding, useWithdrawFinding } from "@/lib/api/audits";
import { useOverview } from "@/lib/api/hooks";
import { useRegister } from "@/lib/api/register-hooks";
import { type Membership, orgAudits, orgFramework, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AuditForm } from "./audit-form";
import { AuditStatus } from "./audits-view";
import { PlanFields, planOf } from "./corrective-actions";
import { isoToday } from "./supplier-form";

const KIND_STATE = { major: "findingMajor", minor: "findingMinor", observation: "findingObservation" } as const;

function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** A key's name as the organization's overview gives it; the key itself when the plan no longer grants it. */
function useFrameworkName(orgId: string) {
  const overview = useOverview(orgId);
  return (key: string) => overview.data?.frameworks.find((f) => f.key === key)?.name ?? key;
}

/** One audit (internal-audits spec): its plan, what it found, its conclusion and its history. */
export function AuditView({ org, auditId }: { org: Membership; auditId: string }) {
  const t = useTranslations("routines.audits");
  const orgId = org.organization_id;
  const query = useAudit(orgId, auditId);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgAudits(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const a = query.data;
  const open = !a.report && !a.cancelled_reason;
  const admin = canReviewControls(org.role);
  const contributor = isContributor(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: a.title }]} title={a.title} description={a.scope} actions={<AuditStatus audit={a} />} />
    {a.report ? <Conclusion report={a.report} /> : null}
    <Plan audit={a} orgId={orgId} canEdit={admin && !a.report} />
    <Panel title={t("findings")} description={t("findingsHelp")}>
      {a.findings.length === 0 ? <p className="text-muted">{t("noFindings")}</p>
        : <ul className="policy-list">{a.findings.map((f) => <Finding key={f.id} finding={f} audit={a} orgId={orgId} canWithdraw={open && contributor} canAct={admin} />)}</ul>}
    </Panel>
    {open && contributor ? <AddFinding auditId={a.id} orgId={orgId} /> : null}
    {open && admin ? <Conclude audit={a} orgId={orgId} /> : null}
    <Panel title={t("history")}><History audit={a} /></Panel>
  </div>;
}

function Facts({ facts }: { facts: readonly (readonly [string, React.ReactNode])[] }) {
  const t = useTranslations("routines.audits");
  return <dl className="dossier-facts record-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className={value ? undefined : "text-muted"}>{value || t("notRecorded")}</dd></div>)}</dl>;
}

function Conclusion({ report: r }: { report: NonNullable<Audit["report"]> }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  return <Panel title={t("conclusion")}>
    <p className="mb-4 wrap-anywhere typed-lines">{r.conclusion}</p>
    <Facts facts={[[t("finishedOn"), day(r.finished_on)], [t("auditor"), r.auditor], [t("independence"), r.independence],
      [t("report"), r.report_url ? <a href={r.report_url} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("openReport")}</a> : null]]} />
  </Panel>;
}

function Plan({ audit: a, orgId, canEdit }: { audit: Audit; orgId: string; canEdit: boolean }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  const nameOf = useFrameworkName(orgId);
  const format = useFormatter();
  const change = useChangeAudit(orgId, a.id);
  const [editing, setEditing] = useState<string | null>(null); // the version the form was opened on
  return <Panel title={t("plan")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(a.version_id)}>{t("edit")}</button> : null}>
    {editing ? <AuditForm orgId={orgId} audit={a} pending={change.isPending} error={change.error} submitLabel={t("save")}
      onSubmit={(body) => change.mutate({ ...body, version_id: editing }, { onSuccess: () => setEditing(null) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { change.reset(); setEditing(null); }}>{t("cancel")}</button>} />
      : <Facts facts={[[t("plannedOn"), day(a.planned_on)], [t("criteria"), a.criteria], [t("plannedAuditor"), a.auditor],
        [t("frameworks"), a.frameworks.length ? format.list(a.frameworks.map(nameOf), { type: "conjunction" }) : t("noFrameworks")],
        ...(a.cancelled_reason ? [[t("cancelledReason"), a.cancelled_reason] as const] : [])]} />}
  </Panel>;
}

function Finding({ finding: f, audit, orgId, canWithdraw, canAct }: { finding: AuditFinding; audit: Audit; orgId: string; canWithdraw: boolean; canAct: boolean }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  const nameOf = useFrameworkName(orgId);
  const withdraw = useWithdrawFinding(orgId, audit.id, f.id);
  const [doing, setDoing] = useState<"withdraw" | "action" | null>(null);
  const c = useTranslations("correctiveActions");
  const free = !f.withdrawn_at && !f.action;
  const x = f.action;
  const late = x?.status === "open" && x.due_on !== null && x.due_on < isoToday();
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere">
        <span>{f.title}</span>
        <p className="text-sm text-muted typed-lines">{f.detail}</p>
        {x ? <p className="text-sm">{t.rich("actionIn", { framework: nameOf(x.framework_key), link: (text) => <Link className="text-link underline" href={`${orgFramework(orgId, x.framework_key)}#corrective-actions`}>{text}</Link> })}{" "}
          <Badge state={late ? "actionOverdue" : x.status === "open" ? "actionOpen" : x.status === "done" ? "actionDone" : "actionDropped"}>{c(`status.${late ? "overdue" : x.status}`)}</Badge></p> : null}
      </div>
      {f.withdrawn_at ? <Badge state="findingWithdrawn">{t("withdrawn", { date: day(isoToday(new Date(f.withdrawn_at))) })}</Badge>
        : <Badge state={KIND_STATE[f.kind]}>{t(`kinds.${f.kind}`)}</Badge>}
      {free && doing === null && (canAct || canWithdraw) ? <span className="form-actions">
        {canAct ? <button type="button" className="dashboard-button" onClick={() => setDoing("action")}>{t("openAction")}{" "}<span className="sr-only">{t("which", { title: f.title })}</span></button> : null}
        {canWithdraw ? <button type="button" className="dashboard-button" onClick={() => setDoing("withdraw")}>{t("withdraw")}{" "}<span className="sr-only">{t("which", { title: f.title })}</span></button> : null}
      </span> : null}
    </div>
    {free && doing === "action" ? <OpenAction finding={f} audit={audit} orgId={orgId} close={() => setDoing(null)} /> : null}
    {free && doing === "withdraw" ? <span className="confirm-row" role="group" aria-label={t("withdraw")}>
      <span>{t("withdrawConfirm")}</span>
      <button type="button" className="button-danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate(undefined, { onSettled: () => setDoing(null) })}>{t("withdraw")}</button>
      <button type="button" className="dashboard-button" onClick={() => setDoing(null)}>{t("cancel")}</button>
    </span> : null}
    {withdraw.isError ? <ErrorMessage error={withdraw.error} /> : null}
  </li>;
}

/** The finding's title and evidence become the action: only where, who and by when are asked. */
function OpenAction({ finding, audit, orgId, close }: { finding: AuditFinding; audit: Audit; orgId: string; close: () => void }) {
  const t = useTranslations("routines.audits");
  const id = useId();
  const overview = useOverview(orgId);
  const open = useOpenFindingAction(orgId, audit.id, finding.id);
  const frameworks = overview.data?.frameworks ?? [];
  const [chosen, setChosen] = useState<string | null>(null);
  const framework = chosen ?? frameworks.find((f) => audit.frameworks.includes(f.key))?.key ?? "";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    open.mutate({ framework_key: framework, requirement_code: String(new FormData(form).get("code") ?? "") || null, ...planOf(form) }, { onSuccess: close });
  }
  if (overview.isPending) return <Loading label={t("loading")} />;
  return <form onSubmit={submit} className="register-form" aria-label={`${t("openAction")} ${t("which", { title: finding.title })}`}>
    <label htmlFor={`${id}-framework`}>{t("actionFramework")}</label>
    <select id={`${id}-framework`} required value={framework} onChange={(e) => setChosen(e.target.value)}>
      <option value="" disabled>{t("choose")}</option>
      {frameworks.map((f) => <option key={f.key} value={f.key}>{f.name}</option>)}
    </select>
    {framework ? <Measure key={framework} id={`${id}-code`} orgId={orgId} framework={framework} /> : null}
    <PlanFields orgId={orgId} id={id} owner="" due="" />
    {open.isError ? <ErrorMessage error={open.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={open.isPending}>{t("openAction")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}

function Measure({ id, orgId, framework }: { id: string; orgId: string; framework: string }) {
  const c = useTranslations("correctiveActions");
  const register = useRegister(orgId, framework);
  return <><label htmlFor={id}>{c("measure")}</label>
    <select id={id} name="code" defaultValue=""><option value="">{c("noMeasure")}</option>{(register.data?.items ?? []).map((i) => <option key={i.code}>{i.code}</option>)}</select></>;
}

function AddFinding({ auditId, orgId }: { auditId: string; orgId: string }) {
  const t = useTranslations("routines.audits");
  const add = useRecordFinding(orgId, auditId);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    add.mutate({ kind: String(data.get("kind")) as AuditFindingInput["kind"], title: String(data.get("title") ?? ""), detail: String(data.get("detail") ?? "") }, { onSuccess: () => form.reset() });
  }
  return <Panel title={t("addFinding")} description={t("addFindingHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={`${id}-kind`}>{t("kind")}</label>
        <select id={`${id}-kind`} name="kind" required defaultValue=""><option value="" disabled>{t("choose")}</option>
          {FINDING_KINDS.map((k) => <option key={k} value={k}>{t(`kindHelp.${k}`)}</option>)}</select></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-title`}>{t("findingTitle")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-detail`}>{t("findingDetail")}</label><textarea id={`${id}-detail`} name="detail" rows={3} required maxLength={2000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("addFindingAction")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </Panel>;
}

function Conclude({ audit, orgId }: { audit: Audit; orgId: string }) {
  const t = useTranslations("routines.audits");
  const conclude = useConcludeAudit(orgId, audit.id);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    conclude.mutate({ finished_on: text("finished_on"), auditor: text("auditor"), independence: text("independence"), conclusion: text("conclusion"), report_url: text("report_url") || null });
  }
  return <Panel title={t("conclude")} description={t("concludeHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-on`}>{t("finishedOn")}</label><input id={`${id}-on`} name="finished_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
      <span><label htmlFor={`${id}-auditor`}>{t("auditorDone")}</label><input id={`${id}-auditor`} name="auditor" required maxLength={200} defaultValue={audit.auditor} /></span>
      <span><label htmlFor={`${id}-url`}>{t("reportUrl")}</label><input id={`${id}-url`} name="report_url" type="url" pattern="https://.+" maxLength={2000} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-independence`}>{t("independenceQuestion")}</label>
        <textarea id={`${id}-independence`} name="independence" rows={2} required maxLength={1000} aria-describedby={`${id}-independence-help`} />
        <span id={`${id}-independence-help`} className="text-sm text-muted">{t("independenceHelp")}</span></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-conclusion`}>{t("conclusion")}</label><textarea id={`${id}-conclusion`} name="conclusion" rows={4} required maxLength={3000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={conclude.isPending}>{t("conclude")}</button></div>
      {conclude.isError ? <ErrorMessage error={conclude.error} /> : null}
    </form>
  </Panel>;
}

const FIELDS = { title: "name", scope: "scope", criteria: "criteria", frameworks: "frameworks", auditor: "plannedAuditor", planned_on: "plannedOn", cancelled_reason: "cancelledReason" } as const;

/** Each version of the plan against the one before it: what changed, latest first. */
function History({ audit }: { audit: Audit }) {
  const t = useTranslations("routines.audits");
  const format = useFormatter();
  return <ol className="update-list">{audit.versions.map((v, i) => {
    const before = audit.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => String(v[k]) !== String(before[k])).map((k) => t(FIELDS[k])) : [];
    return <li key={v.recorded_at}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("recorded")}</span>
    </li>;
  })}</ol>;
}
