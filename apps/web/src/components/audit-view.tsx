"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { useAiOn } from "@/lib/api/ai";
import { AUDIT_KINDS, type Audit, type AuditFinding, type AuditFindingInput, FINDING_KINDS, useAudit, useChangeAudit, useConcludeAudit, useOpenFindingAction, useRecordFinding, useWithdrawFinding } from "@/lib/api/audits";
import { type Membership, orgAudits, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { AuditForm } from "./audit-form";
import { CauseForm, CheckForm, Followups } from "./audit-followup";
import { AuditPointsPanel } from "./audit-points";
import { AuditPreparationPanels } from "./audit-preparation";
import { AuditStatus } from "./audits-view";
import { OpenAction, OpenedAction } from "./open-action";
import { RecordFacts, useDay, useFrameworkName } from "./record-facts";
import { addDays, isoToday } from "@/lib/today";

const EXTERNAL_KINDS = AUDIT_KINDS.filter((k) => k !== "internal");
const KIND_STATE = { major: "findingMajor", minor: "findingMinor", observation: "findingObservation" } as const;
const FOLLOWUP_STATE = { unanswered: "auditUnanswered", to_check: "auditToCheck", closed: "findingClosed" } as const;

/** One audit (internal-audits and external-audits specs): what to have done before it, its plan, what it found, its conclusion and its history. */
export function AuditView({ org, auditId }: { org: Membership; auditId: string }) {
  const t = useTranslations("routines.audits");
  const orgId = org.organization_id;
  const query = useAudit(orgId, auditId);
  const adding = useCreatePanel();
  const concluding = useCreatePanel();
  const preparing = useCreatePanel();
  const [detail, setDetail] = useState(""); // of a finding that starts from a point
  const ai = useAiOn(org);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgAudits(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const a = query.data;
  const open = !a.report && !a.cancelled_reason;
  const admin = canReviewControls(org.role);
  const contributor = isContributor(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: a.title }]} title={a.title} description={a.scope} actions={<AuditStatus audit={a} />} />
    {a.report ? <Conclusion audit={a} report={a.report} /> : null}
    {open && contributor && a.kind !== "internal" ? <AuditPreparationPanels audit={a} orgId={orgId} /> : null}
    <Plan audit={a} orgId={orgId} canEdit={admin && !a.report} />
    <Panel title={t("findings")} help={t("findingsHelp")} actions={open && (contributor || admin) ? <>
      {ai && a.kind === "internal" && a.frameworks.length > 0 ? <CreateButton panel={preparing} secondary>{t("aiPoints")}</CreateButton> : null}
      {contributor ? <CreateButton panel={{ ...adding, show: () => { setDetail(""); adding.show(); } }} secondary>{t("addFinding")}</CreateButton> : null}
      {admin ? <CreateButton panel={concluding}>{t("conclude")}</CreateButton> : null}</> : null}>
      {a.findings.length === 0 ? <p className="text-muted">{t("noFindings")}</p>
        : <ul className="policy-list">{a.findings.map((f) => <Finding key={f.id} finding={f} audit={a} orgId={orgId} canWithdraw={open && contributor} canExplain={contributor} canAct={admin} />)}</ul>}
    </Panel>
    {open && contributor ? <AddFinding auditId={a.id} orgId={orgId} panel={adding} detail={detail} /> : null}
    {open && ai && a.kind === "internal" && a.frameworks.length > 0 ? <AuditPointsPanel audit={a} orgId={orgId} panel={preparing} onFinding={(text) => { setDetail(text); adding.show(); }} /> : null}
    {open && admin ? <Conclude audit={a} orgId={orgId} panel={concluding} /> : null}
    <Panel title={t("history")}><History audit={a} /></Panel>
  </div>;
}

function Conclusion({ audit, report: r }: { audit: Audit; report: NonNullable<Audit["report"]> }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  return <Panel title={t("conclusion")}>
    <p className="mb-4 wrap-anywhere typed-lines">{r.conclusion}</p>
    <RecordFacts facts={[[t("finishedOn"), day(r.finished_on)], [t("auditor"), r.auditor], ...(audit.kind === "internal" ? [[t("independence"), r.independence] as const]
        : [[t("answersDue"), r.answers_due_on ? day(r.answers_due_on) : null] as const, [t("certificateUntil"), r.certificate_until ? day(r.certificate_until) : null] as const]),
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
      : <RecordFacts facts={[[t("type"), t(`types.${a.kind}`)], [t("plannedOn"), day(a.planned_on)], [t("criteria"), a.criteria], [t("plannedAuditor"), a.auditor],
        [t("frameworks"), a.frameworks.length ? format.list(a.frameworks.map(nameOf), { type: "conjunction" }) : t("noFrameworks")],
        ...(a.cancelled_reason ? [[t("cancelledReason"), a.cancelled_reason] as const] : [])]} />}
  </Panel>;
}

function Finding({ finding: f, audit, orgId, canWithdraw, canExplain, canAct }: { finding: AuditFinding; audit: Audit; orgId: string; canWithdraw: boolean; canExplain: boolean; canAct: boolean }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  const act = useOpenFindingAction(orgId, audit.id, f.id);
  const withdraw = useWithdrawFinding(orgId, audit.id, f.id);
  const [doing, setDoing] = useState<"withdraw" | "action" | "cause" | "check" | null>(null);
  const stop = () => setDoing(null);
  const free = !f.withdrawn_at && !f.action;
  const which = <span className="sr-only">{t("which", { title: f.title })}</span>;
  const buttons = [
    ...(free && canAct ? [["action", "openAction"]] as const : []),
    ...(canAct && f.state === "to_check" ? [["check", "check"]] as const : []),
    // Asked for in an external audit; in an internal one it is the company's choice.
    ...(canExplain && f.state && f.state !== "closed" ? [["cause", f.followups.some((x) => x.kind === "cause") ? "changeCause" : "addCause"]] as const : []),
    ...(free && canWithdraw ? [["withdraw", "withdraw"]] as const : []),
  ];
  // The corrective action already says that it is being done, or that it was dropped.
  const state = f.state === "to_check" || f.state === "closed" || (f.state === "unanswered" && audit.report) ? f.state : null;
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere">
        <span>{f.title}</span>
        <p className="text-sm text-muted typed-lines">{f.detail}</p>
        {f.action ? <OpenedAction action={f.action} orgId={orgId} /> : null}
        <Followups finding={f} />
      </div>
      {f.withdrawn_at ? <Badge state="findingWithdrawn">{t("withdrawn", { date: day(isoToday(new Date(f.withdrawn_at))) })}</Badge>
        : <span className="finding-state"><Badge state={KIND_STATE[f.kind]}>{t(`kinds.${f.kind}`)}</Badge>
          {state ? <Badge state={FOLLOWUP_STATE[state]}>{t(`states.${state}`)}</Badge> : null}</span>}
      {doing === null && buttons.length > 0 ? <span className="form-actions">{buttons.map(([key, label]) =>
        <button key={key} type="button" className="dashboard-button" onClick={() => setDoing(key)}>{t(label)}{" "}{which}</button>)}</span> : null}
    </div>
    {free && doing === "action" ? <OpenAction title={f.title} prefer={audit.frameworks} orgId={orgId} open={act} close={stop} /> : null}
    {doing === "cause" ? <CauseForm finding={f} auditId={audit.id} orgId={orgId} close={stop} /> : null}
    {doing === "check" ? <CheckForm finding={f} auditId={audit.id} orgId={orgId} close={stop} /> : null}
    {free && doing === "withdraw" ? <span className="confirm-row" role="group" aria-label={t("withdraw")}>
      <span>{t("withdrawConfirm")}</span>
      <button type="button" className="button-danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate(undefined, { onSettled: stop })}>{t("withdraw")}</button>
      <button type="button" className="dashboard-button" onClick={stop}>{t("cancel")}</button>
    </span> : null}
    {withdraw.isError ? <ErrorMessage error={withdraw.error} /> : null}
  </li>;
}

function AddFinding({ auditId, orgId, panel, detail }: { auditId: string; orgId: string; panel: CreateState; detail: string }) {
  const t = useTranslations("routines.audits");
  const add = useRecordFinding(orgId, auditId);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    add.mutate({ kind: String(data.get("kind")) as AuditFindingInput["kind"], title: String(data.get("title") ?? ""), detail: String(data.get("detail") ?? "") }, { onSuccess: panel.close });
  }
  return <CreatePanel panel={panel} title={t("addFinding")} description={t("addFindingHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={`${id}-kind`}>{t("kind")}</label>
        <select id={`${id}-kind`} name="kind" required defaultValue=""><option value="" disabled>{t("choose")}</option>
          {FINDING_KINDS.map((k) => <option key={k} value={k}>{t(`kindHelp.${k}`)}</option>)}</select></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-title`}>{t("findingTitle")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-detail`}>{t("findingDetail")}</label><textarea id={`${id}-detail`} name="detail" rows={detail ? 6 : 3} required maxLength={2000} defaultValue={detail.slice(0, 2000)} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("addFindingAction")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </CreatePanel>;
}

function Conclude({ audit, orgId, panel }: { audit: Audit; orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.audits");
  const conclude = useConcludeAudit(orgId, audit.id);
  const id = useId();
  const external = audit.kind !== "internal";
  const [finished, setFinished] = useState(isoToday());
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const next = text("next_on");
    const kind = text("next_kind") as (typeof EXTERNAL_KINDS)[number];
    conclude.mutate({
      finished_on: finished, auditor: text("auditor"), independence: text("independence"), conclusion: text("conclusion"), report_url: text("report_url") || null,
      ...(external ? { answers_due_on: text("answers_due_on") || null, certificate_until: text("certificate_until") || null,
        next_audit: next ? { kind, planned_on: next, title: t("nextTitle", { type: t(`types.${kind}`), year: next.slice(0, 4) }) } : null } : {}),
    }, { onSuccess: panel.close });
  }
  return <CreatePanel panel={panel} title={t("conclude")} description={t(external ? "concludeExternalHelp" : "concludeHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-on`}>{t("finishedOn")}</label><input id={`${id}-on`} type="date" required max={isoToday()} value={finished} onChange={(e) => setFinished(e.target.value)} /></span>
      <span><label htmlFor={`${id}-auditor`}>{t("auditorDone")}</label><input id={`${id}-auditor`} name="auditor" required maxLength={200} defaultValue={audit.auditor} /></span>
      <span><label htmlFor={`${id}-url`}>{t("reportUrl")}</label><input id={`${id}-url`} name="report_url" type="url" pattern="https://.+" maxLength={2000} /></span>
      {external ? null : <span className="routine-form-wide"><label htmlFor={`${id}-independence`}>{t("independenceQuestion")}</label>
        <textarea id={`${id}-independence`} name="independence" rows={2} required maxLength={1000} aria-describedby={`${id}-independence-help`} />
        <span id={`${id}-independence-help`} className="text-sm text-muted">{t("independenceHelp")}</span></span>}
      <span className="routine-form-wide"><label htmlFor={`${id}-conclusion`}>{t("conclusion")}</label><textarea id={`${id}-conclusion`} name="conclusion" rows={4} required maxLength={3000} /></span>
      {external ? <>
        <span><label htmlFor={`${id}-answers`}>{t("answersDue")}</label><input id={`${id}-answers`} name="answers_due_on" type="date" min={finished} aria-describedby={`${id}-answers-help`} />
          <span id={`${id}-answers-help`} className="text-sm text-muted">{t("answersDueHelp")}</span></span>
        <span><label htmlFor={`${id}-certificate`}>{t("certificateUntil")}</label><input id={`${id}-certificate`} name="certificate_until" type="date" min={dayAfter(finished)} aria-describedby={`${id}-certificate-help`} />
          <span id={`${id}-certificate-help`} className="text-sm text-muted">{t("certificateUntilHelp")}</span></span>
        <span><label htmlFor={`${id}-next-on`}>{t("nextOn")}</label><input id={`${id}-next-on`} name="next_on" type="date" min={dayAfter(finished)} aria-describedby={`${id}-next-help`} />
          <span id={`${id}-next-help`} className="text-sm text-muted">{t("nextHelp")}</span></span>
        <span><label htmlFor={`${id}-next-kind`}>{t("nextType")}</label><select id={`${id}-next-kind`} name="next_kind" defaultValue="surveillance">
          {EXTERNAL_KINDS.map((k) => <option key={k} value={k}>{t(`types.${k}`)}</option>)}</select></span>
      </> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={conclude.isPending}>{t("conclude")}</button></div>
      {conclude.isError ? <ErrorMessage error={conclude.error} /> : null}
    </form>
  </CreatePanel>;
}

/** What follows the audit is dated after it; an emptied date sets no limit. */
const dayAfter = (iso: string) => iso ? addDays(iso, 1) : undefined;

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
