"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type Committee, type CommitteeInput, type MeetingInput, type MeetingSummary, useChangeCommittee, useCommittees, useCreateCommittee, useMeetings, useObjectives, usePlanMeeting, useSetObjective } from "@/lib/api/governance";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgMeeting, orgObjective } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ObjectivesTable } from "./management-facts";
import { ObjectiveForm } from "./objective-form";
import { useDay } from "./record-facts";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "./supplier-form";

/** Governance (governance spec): what management wants, where it meets and what it decides. One page,
 *  so a small organization has one entry in the menu and uses only the part it needs. */
export function GovernanceView({ org }: { org: Membership }) {
  const t = useTranslations("governance");
  const orgId = org.organization_id;
  const admin = canReviewControls(org.role);
  const objectives = useObjectives(orgId);
  const meetings = useMeetings(orgId);
  const states = useRecordStates();
  const used = objectives.data && meetings.data && objectives.data.length + meetings.data.length > 0;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} description={t("intro")} />
    {used ? <RecordSummary state={states.governance(objectives.data, meetings.data)} /> : null}
    <Objectives orgId={orgId} admin={admin} />
    <Meetings orgId={orgId} admin={admin} />
    <Committees orgId={orgId} admin={admin} />
  </div>;
}

function Objectives({ orgId, admin }: { orgId: string; admin: boolean }) {
  const t = useTranslations("governance.objectives");
  const g = useTranslations("governance");
  const list = useObjectives(orgId);
  const set = useSetObjective(orgId);
  const [adding, setAdding] = useState(false);
  return <Panel title={t("title")} description={t("help")} actions={admin && !adding ? <button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{t("set")}</button> : null}>
    {adding ? <ObjectiveForm orgId={orgId} pending={set.isPending} error={set.error} submitLabel={t("save")}
      onSubmit={(body) => set.mutate(body, { onSuccess: (o) => goTo(orgObjective(orgId, o.id)) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { set.reset(); setAdding(false); }}>{g("cancel")}</button>} /> : null}
    {list.isPending ? <Loading /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
      : list.data.length === 0 ? adding ? null : <Empty>{t("empty")}</Empty>
      : <ObjectivesTable objectives={list.data} label={t("title")} orgId={orgId} />}
  </Panel>;
}

function Meetings({ orgId, admin }: { orgId: string; admin: boolean }) {
  const g = useTranslations("governance");
  const t = useTranslations("governance.meetings");
  const day = useDay();
  const list = useMeetings(orgId);
  const [planning, setPlanning] = useState<MeetingSummary["kind"] | null>(null);
  return <Panel title={t("title")} description={t("help")} actions={admin && !planning ? <span className="form-actions">
    <button type="button" className="dashboard-button" onClick={() => setPlanning("meeting")}>{t("plan")}</button>
    <button type="button" className="dashboard-button" onClick={() => setPlanning("management_review")}>{t("planReview")}</button></span> : null}>
    {planning ? <PlanMeeting key={planning} kind={planning} orgId={orgId} close={() => setPlanning(null)} /> : null}
    {list.isPending ? <Loading /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
      : list.data.length === 0 ? planning ? null : <Empty>{t("empty")}</Empty>
      : <div className="table-region" role="region" aria-label={g("tableOf", { name: t("title") })} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("meeting")}</th><th scope="col">{t("heldOn")}</th><th scope="col">{t("decisions")}</th><th scope="col">{t("status")}</th></tr></thead>
        <tbody>{list.data.map((m) => <tr key={m.id}>
          <td data-label={t("meeting")}><Link href={orgMeeting(orgId, m.id)} className="text-link underline">{m.title}</Link><MeetingSort meeting={m} /></td>
          <td data-label={t("heldOn")}>{day(m.held_on)}</td>
          <td data-label={t("decisions")} className="tabular-nums">{m.decisions}{m.open_actions > 0 ? <span className="block text-sm text-muted">{t("openActions", { count: m.open_actions })}</span> : null}</td>
          <td data-label={t("status")}><MeetingStatus meeting={m} /></td>
        </tr>)}</tbody>
      </table></div>}
  </Panel>;
}

/** What kind of meeting it is and whose, without the kind when the title already says it. */
export function useAbout() {
  const t = useTranslations("governance.meetings");
  return (m: MeetingSummary) => [m.kind === "management_review" && !m.title.toLowerCase().startsWith(t("review").toLowerCase()) ? t("review") : null, m.committee_name].filter(Boolean);
}

/** What kind of meeting it is and whose; nothing for a plain one with no committee. */
function MeetingSort({ meeting: m }: { meeting: MeetingSummary }) {
  const parts = useAbout()(m);
  return parts.length > 0 ? <span className="block text-sm text-muted">{parts.join(" · ")}</span> : null;
}

/** Until its minutes are approved, a meeting held is work to do. */
export function MeetingStatus({ meeting: m }: { meeting: MeetingSummary }) {
  const t = useTranslations("governance.meetings");
  const day = useDay();
  if (m.approval) return <Badge state="meetingApproved">{t("approvedOn", { date: day(m.approval.approved_on) })}</Badge>;
  if (m.cancelled) return <Badge state="meetingCancelled">{t("cancelled")}</Badge>;
  return m.held_on < isoToday() ? <Badge state="meetingUnapproved">{t("unapproved")}</Badge> : <Badge state="meetingPlanned">{t("planned")}</Badge>;
}

/** A meeting needs a title and a date; the committee's people come with it. */
function PlanMeeting({ kind, orgId, close }: { kind: MeetingSummary["kind"]; orgId: string; close: () => void }) {
  const t = useTranslations("governance.meetings");
  const g = useTranslations("governance");
  const id = useId();
  const committees = useCommittees(orgId);
  const plan = usePlanMeeting(orgId);
  const active = (committees.data ?? []).filter((c) => c.active);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const committee = active.find((c) => c.id === data.get("committee"));
    const body: MeetingInput = {
      kind, title: String(data.get("title")), held_on: String(data.get("held_on")), committee_id: committee?.id ?? null, attendees: committee?.members ?? "",
      agenda: "", minutes: "", context_changes: "", feedback: "", improvements: "", cancelled_reason: "",
    };
    plan.mutate(body, { onSuccess: (m) => goTo(orgMeeting(orgId, m.id)) });
  }
  const label = t(kind === "meeting" ? "plan" : "planReview");
  return <form onSubmit={submit} className="routine-form" aria-label={label}>
    <span><label htmlFor={`${id}-title`}>{t("name")}</label>
      <input id={`${id}-title`} name="title" required maxLength={200} defaultValue={kind === "management_review" ? t("reviewTitle", { year: isoToday().slice(0, 4) }) : undefined} /></span>
    <span><label htmlFor={`${id}-on`}>{t("heldOn")}</label><input id={`${id}-on`} name="held_on" type="date" required /></span>
    {active.length > 0 ? <span><label htmlFor={`${id}-committee`}>{t("committee")}</label>
      <select id={`${id}-committee`} name="committee" defaultValue=""><option value="">{t("noCommittee")}</option>{active.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={plan.isPending || committees.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{g("cancel")}</button></div>
    {plan.isError ? <ErrorMessage error={plan.error} /> : null}
  </form>;
}

function Committees({ orgId, admin }: { orgId: string; admin: boolean }) {
  const t = useTranslations("governance.committees");
  const list = useCommittees(orgId);
  const create = useCreateCommittee(orgId);
  const [adding, setAdding] = useState(false);
  if (!admin && list.data?.length === 0) return null; // optional: a reader is not told about one nobody set up
  return <Panel title={t("title")} description={t("help")} actions={admin && !adding ? <button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{t("add")}</button> : null}>
    {adding ? <CommitteeForm pending={create.isPending} error={create.error} close={() => { create.reset(); setAdding(false); }} onSubmit={(body) => create.mutate(body, { onSuccess: () => setAdding(false) })} /> : null}
    {list.isPending ? <Loading /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
      : list.data.length === 0 ? adding ? null : <Empty>{t("empty")}</Empty>
      : <ul className="policy-list">{list.data.map((c) => <CommitteeRow key={c.id} committee={c} orgId={orgId} admin={admin} />)}</ul>}
  </Panel>;
}

function CommitteeRow({ committee: c, orgId, admin }: { committee: Committee; orgId: string; admin: boolean }) {
  const t = useTranslations("governance.committees");
  const change = useChangeCommittee(orgId, c.id);
  const [editing, setEditing] = useState<string | null>(null); // the version the form was opened on
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere"><span>{c.name}</span>
        {c.purpose ? <p className="text-sm text-muted">{c.purpose}</p> : null}
        <p className="action-text text-sm">{c.members}</p></div>
      {c.active ? <span /> : <Badge state="meetingCancelled">{t("inactive")}</Badge>}
      {admin && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(c.version_id)}>{t("edit")}{" "}<span className="sr-only">{c.name}</span></button> : null}
    </div>
    {editing ? <CommitteeForm committee={c} pending={change.isPending} error={change.error} close={() => { change.reset(); setEditing(null); }} onSubmit={(body) => change.mutate({ ...body, version_id: editing }, { onSuccess: () => setEditing(null) })} /> : null}
  </li>;
}

function CommitteeForm({ committee: c, pending, error, onSubmit, close }: { committee?: Committee; pending: boolean; error: unknown; onSubmit: (body: CommitteeInput) => void; close: () => void }): ReactNode {
  const t = useTranslations("governance.committees");
  const g = useTranslations("governance");
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    onSubmit({ name: String(data.get("name")), purpose: String(data.get("purpose")), members: String(data.get("members")), active: c ? data.get("active") === "on" : true });
  }
  return <form onSubmit={submit} className="routine-form">
    <span className="routine-form-wide"><label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={c?.name} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-members`}>{t("members")}</label>
      <textarea id={`${id}-members`} name="members" rows={4} required maxLength={4000} defaultValue={c?.members} aria-describedby={`${id}-members-help`} />
      <span id={`${id}-members-help`} className="text-sm text-muted">{t("membersHelp")}</span></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-purpose`}>{t("purpose")}</label><textarea id={`${id}-purpose`} name="purpose" rows={2} maxLength={2000} defaultValue={c?.purpose} /></span>
    {c ? <span className="routine-form-wide"><span className="checkbox-row"><input id={`${id}-active`} name="active" type="checkbox" defaultChecked={c.active} /><label htmlFor={`${id}-active`}>{t("active")}</label></span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{g("cancel")}</button></div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
