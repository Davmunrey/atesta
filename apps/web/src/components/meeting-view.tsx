"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type Decision, type Meeting, useApproveMeeting, useCommittees, useMeeting, useOpenDecisionAction, useRecordDecision, useSaveMeeting, useWithdrawDecision } from "@/lib/api/governance";
import { type Membership, orgGovernance, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { MeetingStatus, useAbout } from "./governance-view";
import { OpenAction, OpenedAction } from "./open-action";
import { RecordFacts, useDay } from "./record-facts";
import { ReviewFiguresPanel } from "./review-figures";
import { isoToday } from "./supplier-form";

/** One meeting (governance spec): who met, what was said, what was decided and who approved it. A
 *  management review adds what the records say and the three things only people know. */
export function MeetingView({ org, meetingId }: { org: Membership; meetingId: string }) {
  const g = useTranslations("governance");
  const t = useTranslations("governance.meetings");
  const day = useDay();
  const sort = useAbout();
  const orgId = org.organization_id;
  const query = useMeeting(orgId, meetingId);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: g("title"), href: orgGovernance(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("meeting")} /><Loading /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("meeting")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const m = query.data;
  const admin = canReviewControls(org.role);
  const contributor = isContributor(org.role);
  const open = !m.approval && !m.cancelled;
  const about = [...sort(m), day(m.held_on)].join(" · ");
  return <div className="panel-grid record-print">
    <PageHeader crumbs={[...crumbs, { label: m.title }]} title={m.title} description={about}
      actions={<><span className="self-center"><MeetingStatus meeting={m} /></span><button type="button" className="dashboard-button" onClick={() => window.print()}>{t("print")}</button></>} />
    {m.approval ? <Panel title={t("approval")}><RecordFacts facts={[[t("approver"), m.approval.approver_name], [t("approvedDate"), day(m.approval.approved_on)]]} /></Panel> : null}
    {m.cancelled ? <Panel title={t("cancelled")}><p className="action-text">{m.cancelled_reason}</p></Panel> : null}
    {m.figures ? <ReviewFiguresPanel figures={m.figures} kept={m.approval !== null} /> : null}
    <Minutes meeting={m} orgId={orgId} canEdit={!m.approval && (admin || (contributor && open))} admin={admin} />
    <Decisions meeting={m} orgId={orgId} canRecord={open && contributor} admin={admin} />
    {open && admin ? <Approve meeting={m} orgId={orgId} /> : null}
    <Panel title={g("history")}><History meeting={m} /></Panel>
  </div>;
}

const TEXTS = ["attendees", "agenda", "minutes"] as const;
const REVIEW_TEXTS = ["attendees", "agenda", "context_changes", "feedback", "improvements", "minutes"] as const;

function Minutes({ meeting: m, orgId, canEdit, admin }: { meeting: Meeting; orgId: string; canEdit: boolean; admin: boolean }) {
  const t = useTranslations("governance.meetings");
  // The version being edited: a save on top of someone else's is refused and the text stays in the form.
  const [editing, setEditing] = useState<Meeting | null>(null);
  const fields = m.kind === "management_review" ? REVIEW_TEXTS : TEXTS;
  const empty = fields.every((f) => !m[f]);
  return <Panel title={t("minutesTitle")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(m)}>{t(m.cancelled ? "resume" : empty ? "write" : "edit")}</button> : null}>
    {editing ? <MinutesForm meeting={editing} orgId={orgId} admin={admin} close={() => setEditing(null)} />
      : empty ? <p className="text-muted">{t("noMinutes")}</p>
      : <dl className="minutes">{fields.map((f) => <div key={f}><dt>{t(`fields.${f}`)}</dt><dd className={m[f] ? "action-text" : "text-muted"}>{m[f] || t("nothing")}</dd></div>)}</dl>}
  </Panel>;
}

function MinutesForm({ meeting: m, orgId, admin, close }: { meeting: Meeting; orgId: string; admin: boolean; close: () => void }) {
  const t = useTranslations("governance.meetings");
  const g = useTranslations("governance");
  const id = useId();
  const committees = useCommittees(orgId);
  const save = useSaveMeeting(orgId, m.id);
  const offered = (committees.data ?? []).filter((c) => c.active || c.id === m.committee_id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string, otherwise = "") => String(data.get(name) ?? otherwise);
    save.mutate({
      version_id: m.version_id, title: text("title", m.title), held_on: text("held_on", m.held_on), committee_id: text("committee", m.committee_id ?? "") || null,
      attendees: text("attendees"), agenda: text("agenda"), minutes: text("minutes"),
      context_changes: text("context_changes", m.context_changes), feedback: text("feedback", m.feedback), improvements: text("improvements", m.improvements),
      cancelled_reason: text("cancelled_reason", m.cancelled_reason),
    }, { onSuccess: close });
  }
  const area = (name: (typeof REVIEW_TEXTS)[number], rows: number, max: number) => <span className="routine-form-wide"><label htmlFor={`${id}-${name}`}>{t(`fields.${name}`)}</label>
    <textarea id={`${id}-${name}`} name={name} rows={rows} maxLength={max} defaultValue={m[name]} aria-describedby={`${id}-${name}-help`} />
    <span id={`${id}-${name}-help`} className="text-sm text-muted">{t(`fieldHelp.${name}`)}</span></span>;
  return <form onSubmit={submit} className="routine-form">
    {admin ? <><span><label htmlFor={`${id}-title`}>{t("name")}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={m.title} /></span>
    <span><label htmlFor={`${id}-on`}>{t("heldOn")}</label><input id={`${id}-on`} name="held_on" type="date" required defaultValue={m.held_on} /></span>
    {offered.length > 0 ? <span><label htmlFor={`${id}-committee`}>{t("committee")}</label>
      <select id={`${id}-committee`} name="committee" defaultValue={m.committee_id ?? ""}><option value="">{t("noCommittee")}</option>{offered.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></span> : null}</> : null}
    {area("attendees", 4, 4000)}
    {area("agenda", 4, 5000)}
    {m.kind === "management_review" ? <>{area("context_changes", 3, 5000)}{area("feedback", 3, 5000)}{area("improvements", 3, 5000)}</> : null}
    {area("minutes", 8, 20000)}
    {admin ? <span className="routine-form-wide"><label htmlFor={`${id}-cancelled`}>{t("cancelledReason")}</label>
      <input id={`${id}-cancelled`} name="cancelled_reason" maxLength={1000} defaultValue={m.cancelled_reason} aria-describedby={`${id}-cancelled-help`} />
      <span id={`${id}-cancelled-help`} className="text-sm text-muted">{t("cancelledHelp")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending || committees.isPending}>{t("saveMinutes")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{g("cancel")}</button></div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}

function Decisions({ meeting: m, orgId, canRecord, admin }: { meeting: Meeting; orgId: string; canRecord: boolean; admin: boolean }) {
  const t = useTranslations("governance.meetings");
  const id = useId();
  const g = useTranslations("governance");
  const add = useRecordDecision(orgId, m.id);
  const [adding, setAdding] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    add.mutate({ title: String(data.get("title")), detail: String(data.get("detail")) }, { onSuccess: () => { form.reset(); setAdding(false); } });
  }
  return <Panel title={t("decisions")} description={canRecord || admin ? t("decisionsHelp") : undefined}
    actions={canRecord && !adding ? <button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{t("addDecision")}</button> : null}>
    {m.decision_rows.length === 0 ? <p className="text-muted">{t("noDecisions")}</p>
      : <ul className="policy-list">{m.decision_rows.map((d) => <DecisionRow key={d.id} decision={d} meeting={m} orgId={orgId} canWithdraw={canRecord} canAct={admin && !m.cancelled} />)}</ul>}
    {canRecord && adding ? <form onSubmit={submit} className="routine-form mt-4" aria-label={t("addDecision")}>
      <span className="routine-form-wide"><label htmlFor={`${id}-title`}>{t("decision")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-detail`}>{t("detail")}</label><textarea id={`${id}-detail`} name="detail" rows={2} maxLength={2000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("addDecision")}</button>
        <button type="button" className="dashboard-button" onClick={() => { add.reset(); setAdding(false); }}>{g("cancel")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form> : null}
  </Panel>;
}

function DecisionRow({ decision: d, meeting, orgId, canWithdraw, canAct }: { decision: Decision; meeting: Meeting; orgId: string; canWithdraw: boolean; canAct: boolean }): ReactNode {
  const t = useTranslations("governance.meetings");
  const g = useTranslations("governance");
  const a = useTranslations("routines.audits");
  const day = useDay();
  const act = useOpenDecisionAction(orgId, meeting.id, d.id);
  const withdraw = useWithdrawDecision(orgId, meeting.id, d.id);
  const [doing, setDoing] = useState<"withdraw" | "action" | null>(null);
  const free = !d.withdrawn_at && !d.action;
  const which = <span className="sr-only">{a("which", { title: d.title })}</span>;
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere"><span>{d.title}</span>
        {d.detail ? <p className="text-sm text-muted">{d.detail}</p> : null}
        {d.action ? <OpenedAction action={d.action} orgId={orgId} /> : null}</div>
      {d.withdrawn_at ? <Badge state="decisionWithdrawn">{t("withdrawn", { date: day(isoToday(new Date(d.withdrawn_at))) })}</Badge> : <span />}
      {free && doing === null && (canAct || canWithdraw) ? <span className="form-actions">
        {canAct ? <button type="button" className="dashboard-button" onClick={() => setDoing("action")}>{a("openAction")}{" "}{which}</button> : null}
        {canWithdraw ? <button type="button" className="dashboard-button" onClick={() => setDoing("withdraw")}>{t("withdraw")}{" "}{which}</button> : null}
      </span> : null}
    </div>
    {free && doing === "action" ? <OpenAction title={d.title} orgId={orgId} open={act} close={() => setDoing(null)} /> : null}
    {free && doing === "withdraw" ? <span className="confirm-row" role="group" aria-label={t("withdraw")}>
      <span>{t("withdrawConfirm")}</span>
      <button type="button" className="button-danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate(undefined, { onSettled: () => setDoing(null) })}>{t("withdraw")}</button>
      <button type="button" className="dashboard-button" onClick={() => setDoing(null)}>{g("cancel")}</button>
    </span> : null}
    {withdraw.isError ? <ErrorMessage error={withdraw.error} /> : null}
  </li>;
}

/** Approving fixes the meeting for good, so what is missing is said before, not after. */
function Approve({ meeting: m, orgId }: { meeting: Meeting; orgId: string }) {
  const t = useTranslations("governance.meetings");
  const id = useId();
  const approve = useApproveMeeting(orgId, m.id);
  const today = isoToday();
  const missing = m.held_on > today ? "notHeld" : !m.attendees || !m.minutes ? "incomplete" : null;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    approve.mutate({ version_id: m.version_id, decision_ids: m.decision_rows.filter((d) => !d.withdrawn_at).map((d) => d.id), approver_name: String(data.get("approver_name")), approved_on: String(data.get("approved_on")), next_on: String(data.get("next_on")) || null });
  }
  return <Panel title={t("approve")} description={t(m.kind === "management_review" ? "approveReviewHelp" : "approveHelp")} className="print-hide">
    {missing ? <p className="text-muted">{t(missing)}</p> : <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-by`}>{t("approver")}</label><input id={`${id}-by`} name="approver_name" required maxLength={200} /></span>
      <span><label htmlFor={`${id}-on`}>{t("approvedDate")}</label><input id={`${id}-on`} name="approved_on" type="date" required min={m.held_on} max={today} defaultValue={today} /></span>
      <span><label htmlFor={`${id}-next`}>{t("nextOn")}</label><input id={`${id}-next`} name="next_on" type="date" aria-describedby={`${id}-next-help`} />
        <span id={`${id}-next-help`} className="text-sm text-muted">{t("nextHelp")}</span></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={approve.isPending}>{t("approve")}</button></div>
      {approve.isError ? <ErrorMessage error={approve.error} /> : null}
    </form>}
  </Panel>;
}

const PLAN_FIELDS = { title: "name", held_on: "heldOn", committee_id: "committee", cancelled_reason: "cancelledReason" } as const;

function History({ meeting }: { meeting: Meeting }) {
  const t = useTranslations("governance.meetings");
  const g = useTranslations("governance");
  const format = useFormatter();
  const name = (field: string) => field in PLAN_FIELDS ? t(PLAN_FIELDS[field as keyof typeof PLAN_FIELDS]) : t(`fields.${field as "minutes"}`);
  return <ol className="update-list">{meeting.changes.map((c) => <li key={c.recorded_at}>
    <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(c.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
    <span>{c.fields.length > 0 ? g("changed", { fields: format.list(c.fields.map(name), { type: "conjunction" }) }) : t("recorded")}</span>
  </li>)}</ol>;
}
