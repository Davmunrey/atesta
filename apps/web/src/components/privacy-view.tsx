"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Activity, type PrivacyRequestSummary, type PrivacyRules, type ProcessingRegister, registerCsvUrl, useConfirmRegister, useCreatePrivacyRequest, usePrivacyRequests, usePrivacyRules, useProcessingRegister, useSavePrivacyProfile } from "@/lib/api/privacy";
import { useIncidents } from "@/lib/api/routines";
import { goTo } from "@/lib/navigation";
import { type Membership, orgActivityRecord, orgHome, orgIncident, orgIncidents, orgPrivacyRegister, orgPrivacyRequest, orgSupplier, orgSuppliers } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { LegalNotice, OfficialText, ruleOf, useDay, useRule } from "./privacy-rules";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "@/lib/today";

/** Privacy (privacy-register spec): the record of processing, the rights requests, and the
 *  processors and breaches that live in their own registers. */
export function PrivacyView({ org }: { org: Membership }) {
  const t = useTranslations("privacy");
  const orgId = org.organization_id;
  const rules = usePrivacyRules(orgId);
  const register = useProcessingRegister(orgId);
  const requests = usePrivacyRequests(orgId);
  const states = useRecordStates();
  const asking = useCreatePanel();
  const some = Boolean(register.data?.activities.length || requests.data?.length);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={isContributor(org.role) ? <Link href={orgActivityRecord(orgId)} className="button-primary">{t("newActivity")}</Link> : null} />
    {register.data && requests.data && some ? <RecordSummary state={states.privacy(register.data, requests.data)} /> : null}
    <LegalNotice rules={rules.data} />
    <Panel title={t("activities")} help={t("activitiesHelp")} actions={register.data?.activities.length ? <>
      <Link href={orgPrivacyRegister(orgId)} className="dashboard-button">{t("printable")}</Link>
      <a href={registerCsvUrl(orgId)} className="dashboard-button" download>{t("csv")}</a></> : null}>
      {register.isPending ? <Loading /> : register.isError ? <LoadError error={register.error} onRetry={() => void register.refetch()} />
        : register.data.activities.length === 0 ? <Empty>{t("noActivities")}</Empty> : <Activities activities={register.data.activities} orgId={orgId} />}
    </Panel>
    <Panel title={t("requests")} help={t("requestsHelp")} actions={isContributor(org.role) && rules.data && register.data ? <CreateButton panel={asking} secondary>{t("newRequest.title")}</CreateButton> : null}>
      {requests.isPending ? <Loading /> : requests.isError ? <LoadError error={requests.error} onRetry={() => void requests.refetch()} />
        : requests.data.length === 0 ? <Empty>{t("noRequests")}</Empty> : <Requests requests={requests.data} rules={rules.data} orgId={orgId} />}
    </Panel>
    {register.data ? <>
      <Processors register={register.data} orgId={orgId} />
      <Breaches orgId={orgId} />
      <Holder key={register.data.profile?.recorded_at ?? "none"} register={register.data} rules={rules.data} org={org} />
      <Confirmations register={register.data} org={org} />
    </> : null}
    {isContributor(org.role) && rules.data && register.data ? <NewRequest rules={rules.data} activities={register.data.activities} orgId={orgId} panel={asking} /> : null}
  </div>;
}

export function ActivityStatus({ activity: a }: { activity: Activity }) {
  const t = useTranslations("privacy");
  const day = useDay();
  if (a.ended_on) return <Badge state="activityEnded">{t("ended", { date: day(a.ended_on) })}</Badge>;
  return a.missing.length > 0 ? <Badge state="activityIncomplete">{t("missingCount", { count: a.missing.length })}</Badge>
    : a.impact.state === "stop" || a.impact.state === "consult" ? <Badge state="activityIncomplete">{t(`impactStates.${a.impact.state}`)}</Badge> : <Badge state="activityComplete">{t("nothingMissing")}</Badge>;
}

function Activities({ activities, orgId }: { activities: Activity[]; orgId: string }) {
  const t = useTranslations("privacy");
  return <div className="table-region" role="region" aria-label={t("activitiesTable")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("activityColumn")}</th><th scope="col">{t("roleColumn")}</th><th scope="col">{t("impactColumn")}</th><th scope="col">{t("state")}</th></tr></thead>
    <tbody>{activities.map((a) => <tr key={a.id}>
      <td data-label={t("activityColumn")}><Link href={orgActivityRecord(orgId, a.id)} className="text-link underline">{a.name}</Link><span className="block text-sm text-muted">{a.purpose}</span></td>
      <td data-label={t("roleColumn")}>{t(`roles.${a.role}`)}</td>
      <td data-label={t("impactColumn")}>{t(`impactStates.${a.impact.state}`)}</td>
      <td data-label={t("state")}><ActivityStatus activity={a} /></td>
    </tr>)}</tbody>
  </table></div>;
}

export function RequestStatus({ request: r }: { request: PrivacyRequestSummary }) {
  const t = useTranslations("privacy");
  const day = useDay();
  if (r.answered_on) return <Badge state={r.late ? "requestAnsweredLate" : "requestAnswered"}>{t(r.late ? "answeredLate" : "answered", { date: day(r.answered_on) })}</Badge>;
  return r.due_on < isoToday() ? <Badge state="requestOverdue">{t("overdueSince", { date: day(r.due_on) })}</Badge> : <Badge state="requestOpen">{t("answerBy", { date: day(r.due_on) })}</Badge>;
}

function Requests({ requests, rules, orgId }: { requests: PrivacyRequestSummary[]; rules: PrivacyRules | undefined; orgId: string }) {
  const t = useTranslations("privacy");
  const read = useRule();
  const day = useDay();
  return <div className="table-region" role="region" aria-label={t("requestsTable")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("reference")}</th><th scope="col">{t("right")}</th><th scope="col">{t("received")}</th><th scope="col">{t("state")}</th></tr></thead>
    <tbody>{requests.map((r) => { const rule = ruleOf(rules?.rights, r.right); return <tr key={r.id}>
      <td data-label={t("reference")}><Link href={orgPrivacyRequest(orgId, r.id)} className="text-link underline">{r.reference}</Link></td>
      <td data-label={t("right")}>{rule ? read(rule).title : ""}</td>
      <td data-label={t("received")} className="tabular-nums">{day(r.received_on)}</td>
      <td data-label={t("state")}><RequestStatus request={r} />{r.waiting_identity ? <span className="block text-sm text-muted">{t("waitingIdentity")}</span> : null}</td>
    </tr>; })}</tbody>
  </table></div>;
}

function Processors({ register, orgId }: { register: ProcessingRegister; orgId: string }) {
  const t = useTranslations("privacy");
  return <Panel title={t("processors")} help={t("processorsHelp")} actions={<Link href={orgSuppliers(orgId)} className="text-link text-sm">{t("allSuppliers")}</Link>}>
    {register.processors.length === 0 ? <Empty>{t("noProcessors")}</Empty>
      : <ul className="policy-list">{register.processors.map((p) => <li key={p.supplier_id} className="policy-row">
        <div className="min-w-0 wrap-anywhere row-name"><Link href={orgSupplier(orgId, p.supplier_id)} className="text-link">{p.name}</Link>
          <p className="text-sm text-muted">{p.service} · {p.role ? t(`supplierRoles.${p.role}`) : t("noSupplierRole")}{p.covered || p.missing_terms.length === 0 ? null : <> · {t("missingTerms", { count: p.missing_terms.length })}</>}</p></div>
        {p.role === "controller" || p.role === "joint" ? null : !p.covered ? <Badge state="processorUncovered">{t("contractMissing")}</Badge>
          : p.missing_terms.length > 0 ? <Badge state="processorIncomplete">{t("missingTerms", { count: p.missing_terms.length })}</Badge>
          : <Badge state="processorCovered">{t("contractRecorded")}</Badge>}
      </li>)}</ul>}
  </Panel>;
}

function Breaches({ orgId }: { orgId: string }) {
  const t = useTranslations("privacy");
  const day = useDay();
  const incidents = useIncidents(orgId);
  const list = (incidents.data ?? []).filter((i) => i.personal_data);
  return <Panel title={t("breaches")} help={t("breachesHelp")} actions={<Link href={orgIncidents(orgId)} className="text-link text-sm">{t("allIncidents")}</Link>}>
    {incidents.isPending ? <Loading /> : incidents.isError ? <LoadError error={incidents.error} onRetry={() => void incidents.refetch()} />
      : list.length === 0 ? <Empty>{t("noBreaches")}</Empty>
      : <ul className="policy-list">{list.map((i) => <li key={i.id} className="policy-row">
        <div className="min-w-0 wrap-anywhere row-name"><Link href={orgIncident(orgId, i.id)} className="text-link">{i.title}</Link>
          <p className="text-sm text-muted">{t("awareOn", { date: day(i.aware_at) })}{i.closed_at ? ` · ${t("incidentClosed")}` : null}</p></div>
        <Badge state={i.breach_recorded ? "breachDocumented" : "breachUndocumented"}>{t(i.breach_recorded ? "breachRecorded" : "breachMissing")}</Badge>
      </li>)}</ul>}
  </Panel>;
}

const PROFILE = [["controller", 200, true], ["contact", 500, true], ["representative", 500, false], ["officer", 200, false], ["officer_contact", 320, false]] as const;

/** Who answers for the record: what an authority reads first. */
function Holder({ register, rules, org }: { register: ProcessingRegister; rules: PrivacyRules | undefined; org: Membership }) {
  const t = useTranslations("privacy.holder");
  const s = useTranslations("routines.suppliers");
  const id = useId();
  const save = useSavePrivacyProfile(org.organization_id);
  const admin = canReviewControls(org.role);
  const p = register.profile;
  const [editing, setEditing] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    save.mutate({ controller: text("controller"), contact: text("contact"), representative: text("representative"), officer: text("officer"), officer_contact: text("officer_contact"), review_months: Number(text("review_months")) },
      { onSuccess: () => setEditing(false) });
  }
  return <Panel title={t("title")} help={t("help")} actions={admin && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(true)}>{t(p ? "edit" : "record")}</button> : null}>
    {editing ? <form onSubmit={submit} className="routine-form">
      {PROFILE.map(([k, max, required]) => <span key={k}><label htmlFor={`${id}-${k}`}>{t(required ? k : `${k}Optional`)}</label><input id={`${id}-${k}`} name={k} required={required} maxLength={max} defaultValue={p?.[k] ?? (k === "controller" ? org.organization_name : "")} /></span>)}
      <span><label htmlFor={`${id}-months`}>{t("review_months")}</label><input id={`${id}-months`} name="review_months" type="number" min={1} max={36} required defaultValue={p?.review_months ?? 12} /></span>
      <OfficialText rule={ruleOf(rules?.national_notes, "register")} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{s("save")}</button>
        <button type="button" className="dashboard-button" onClick={() => { save.reset(); setEditing(false); }}>{s("cancel")}</button></div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
    </form> : p ? <dl className="record-facts">
      {PROFILE.map(([k]) => <div key={k}><dt>{t(k)}</dt><dd className={p[k] ? undefined : "text-muted"}>{p[k] || s("notRecorded")}</dd></div>)}
      <div><dt>{t("period")}</dt><dd>{s("months", { count: p.review_months })}</dd></div>
    </dl> : <p className="text-muted">{t("none")}</p>}
  </Panel>;
}

function Confirmations({ register, org }: { register: ProcessingRegister; org: Membership }) {
  const t = useTranslations("privacy.confirm");
  const day = useDay();
  const id = useId();
  const confirm = useConfirmRegister(org.organization_id);
  const possible = canReviewControls(org.role) && register.activities.some((a) => !a.ended_on);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    confirm.mutate({ reviewed_on: String(data.get("reviewed_on") ?? ""), notes: String(data.get("notes") ?? "") }, { onSuccess: () => form.reset() });
  }
  return <Panel title={t("title")} help={t("help")}>
    {register.reviews.length === 0 ? <p className="text-muted">{t("none")}</p> : <>
      <ol className="update-list">{register.reviews.map((r) => <li key={r.recorded_at}><span className="text-sm text-muted tabular-nums">{day(r.reviewed_on)}</span><span>{t("done")}{r.notes ? <span className="block">{r.notes}</span> : null}</span></li>)}</ol>
      {register.next_review_on ? <p className="text-sm text-muted">{t("next", { date: day(register.next_review_on) })}</p> : null}</>}
    {possible ? <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-on`}>{t("date")}</label><input id={`${id}-on`} name="reviewed_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-notes`}>{t("notes")}</label><textarea id={`${id}-notes`} name="notes" rows={2} maxLength={2000} /></span>
      <div className="form-actions"><button type="submit" className="dashboard-button" disabled={confirm.isPending}>{t("action")}</button></div>
      {confirm.isError ? <ErrorMessage error={confirm.error} /> : null}
      {confirm.isSuccess ? <p role="status" className="routine-form-wide text-sm">{t("saved")}</p> : null}
    </form> : null}
  </Panel>;
}

function NewRequest({ rules, activities, orgId, panel }: { rules: PrivacyRules; activities: Activity[]; orgId: string; panel: CreateState }) {
  const t = useTranslations("privacy.newRequest");
  const p = useTranslations("privacy");
  const read = useRule();
  const id = useId();
  const [right, setRight] = useState("");
  const create = useCreatePrivacyRequest(orgId);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    create.mutate({ reference: text("reference"), right, received_on: text("received_on"), channel: text("channel"), activity_id: text("activity_id") || null },
      { onSuccess: (r) => goTo(orgPrivacyRequest(orgId, r.id)) });
  }
  return <CreatePanel panel={panel} title={t("title")} description={t("help")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-ref`}>{t("reference")}</label><input id={`${id}-ref`} name="reference" required maxLength={100} autoComplete="off" aria-describedby={`${id}-ref-help`} />
        <span id={`${id}-ref-help`} className="text-sm text-muted">{t("referenceHelp")}</span></span>
      <span><label htmlFor={`${id}-right`}>{p("right")}</label>
        <select id={`${id}-right`} required value={right} onChange={(e) => setRight(e.target.value)}>
          <option value="" disabled>{p("activity.choose")}</option>
          {rules.rights.map((r) => <option key={r.key} value={r.key}>{read(r).title} ({read(r).cite})</option>)}
        </select></span>
      <span><label htmlFor={`${id}-on`}>{t("receivedOn")}</label><input id={`${id}-on`} name="received_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
      <span><label htmlFor={`${id}-channel`}>{t("channel")}</label><input id={`${id}-channel`} name="channel" maxLength={200} /></span>
      {activities.length > 0 ? <span><label htmlFor={`${id}-activity`}>{t("activity")}</label>
        <select id={`${id}-activity`} name="activity_id" defaultValue=""><option value="">{t("anyActivity")}</option>{activities.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></span> : null}
      <div className="routine-form-wide"><OfficialText rule={ruleOf(rules.rights, right)} /><OfficialText rule={rules.response.rule} summary={t("responseTime")} /></div>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("action")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
  </CreatePanel>;
}
