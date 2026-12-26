"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { useAiOn } from "@/lib/api/ai";
import { type PolicyDetail, type PolicyText, usePolicy, usePolicyText, useRetirePolicy, useSingleMutate } from "@/lib/api/routines";
import { type Membership, orgHome, orgPolicies } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { nextVersion } from "@/lib/policy-text";
import { hasUnapprovedChanges } from "@/lib/summaries";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, useCreatePanel } from "./create-panel";
import { PolicyDraftPanel } from "./policy-draft";
import { PolicyStatus } from "./policies-view";
import { ApproveForm } from "./policy-approval";
import { PolicyChanges, PolicyDocument } from "./policy-document";
import { GapForm, PolicyEditor } from "./policy-editor";

/** One policy (written-policies spec): its text, who approved which version, and what changed. */
export function PolicyView({ org, policyId }: { org: Membership; policyId: string }) {
  const t = useTranslations("routines.policy");
  const l = useTranslations("routines.policies");
  const query = usePolicy(org.organization_id, policyId);
  const ai = useAiOn(org);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: l("title"), href: orgPolicies(org.organization_id) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={l("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={l("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  return <Policy org={org} policy={query.data} crumbs={crumbs} ai={ai} />;
}

function useDay() {
  const format = useFormatter();
  // A plain day has no time zone; a moment is shown in the reader's.
  return (value: string) => value.length === 10
    ? format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })
    : format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
}

function saveFile(title: string, text: PolicyText) {
  // The exact bytes the SHA-256 was computed on.
  const url = URL.createObjectURL(new Blob([text.body], { type: "text/markdown;charset=utf-8" }));
  const name = title.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "policy";
  const link = Object.assign(document.createElement("a"), { href: url, download: `${name}-${text.number}.md` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000); // Safari still reads it after the click
}

function Policy({ org, policy, crumbs, ai }: { org: Membership; policy: PolicyDetail; crumbs: { label: string; href?: string }[]; ai: boolean }) {
  const t = useTranslations("routines.policy");
  const l = useTranslations("routines.policies");
  const format = useFormatter();
  const day = useDay();
  const orgId = org.organization_id;
  const [reading, setReading] = useState<number | null>(null); // an older text; null is the latest
  const [editing, setEditing] = useState(false);
  const [proposed, setProposed] = useState<string>(); // by a draft, opened in the editor
  const drafting = useCreatePanel();
  const [comparing, setComparing] = useState(false);
  const older = usePolicyText(orgId, policy.id, reading);
  const changed = hasUnapprovedChanges(policy);
  const approvedNumber = policy.latest?.text_number ?? null;
  const approvedText = usePolicyText(orgId, policy.id, comparing && changed ? approvedNumber : null);
  const active = policy.retired === null;
  const writer = active && isContributor(org.role);
  const admin = active && canReviewControls(org.role);
  const shown = reading === null ? policy.text : older.data ?? null;
  const approval = shown ? policy.approvals.find((a) => a.text_number === shown.number) : undefined;
  const who = (email: string | null) => email ?? t("someone");
  const edit = (body?: string) => { setComparing(false); setProposed(body); setEditing(true); };
  const read = (number: number) => { setEditing(false); setComparing(false); setReading(number === policy.text_number ? null : number); document.getElementById("policy-text")?.scrollIntoView({ block: "start" }); };
  const controls = policy.controls.map((c) => c.title_en || c.title_es);
  return <div className="panel-grid written-policy">
    <PageHeader crumbs={[...crumbs, { label: policy.title }]} title={policy.title}
      description={<>{t("months", { count: policy.review_months })}{controls.length > 0 ? <> · {t("controls")}: {format.list(controls, { type: "conjunction" })}</> : null}</>}
      actions={shown && !editing ? <>
        <button type="button" className="dashboard-button" onClick={() => saveFile(policy.title, shown)}>{t("download")}</button>
        <button type="button" className="dashboard-button" onClick={() => window.print()}>{t("print")}</button>
      </> : null} />
    {policy.retired ? <p className="notice"><Icon name="pending" />{t("retired", { date: day(policy.retired.retired_at), reason: policy.retired.reason })}</p>
      : <p className="record-summary"><PolicyStatus policy={policy} />{changed ? <> <span>{t("pending", { version: policy.latest!.version, number: policy.text_number! })}</span></> : null}</p>}
    {active && policy.template_key && !policy.template_reviewed_by ? <p className="policy-guidance text-sm text-muted">{t("guidance")}</p> : null}
    <div className="policy-columns">
      <div id="policy-text" className="policy-main">
        <Panel title={shown && !editing ? t("text", { number: shown.number }) : t("textTitle")}
          description={shown && !editing ? <>{t("savedBy", { who: who(shown.written_by), date: day(shown.written_at) })}{shown.note ? ` · ${shown.note}` : ""}</> : undefined}
          actions={writer && policy.text && !editing && reading === null ? <>
            {ai ? <CreateButton panel={drafting} secondary>{t("aiDraft")}</CreateButton> : null}
            <button type="button" className="dashboard-button" onClick={() => edit()}>{t("edit")}</button></> : null}>
          {shown && !editing ? <p className="policy-print-only">{approval ? t("printVersion", { version: approval.version, approver: approval.approver_name, date: day(approval.approved_on) }) : t("printDraft", { number: shown.number })}<br />{t("printHash", { hash: shown.sha256 })}</p> : null}
          {reading !== null ? <p className="policy-older">{t("viewing", { number: reading })} <button type="button" className="dashboard-button" onClick={() => setReading(null)}>{t("backToLatest")}</button></p> : null}
          {changed && approvedNumber !== null && !editing && reading === null ? <div className="policy-compare">
            <button type="button" className="dashboard-button" aria-expanded={comparing} onClick={() => setComparing(!comparing)}>{t(comparing ? "hideChanges" : "seeChanges")}</button>
            {comparing ? approvedText.isError ? <LoadError error={approvedText.error} onRetry={() => void approvedText.refetch()} />
              : approvedText.data && policy.text ? <PolicyChanges title={t("changesTitle", { version: policy.latest!.version })} before={approvedText.data.body} after={policy.text.body} /> : <Loading /> : null}
          </div> : null}
          {editing ? <PolicyEditor orgId={orgId} policyId={policy.id} latest={policy.text} proposed={proposed} onDone={() => setEditing(false)} />
            : reading !== null && older.isError ? <LoadError error={older.error} onRetry={() => void older.refetch()} />
            : reading !== null && !shown ? <Loading />
            : shown ? <>
              {writer && reading === null && shown.gaps.length > 0 ? <GapForm key={shown.number} orgId={orgId} policyId={policy.id} text={shown} /> : null}
              <PolicyDocument body={shown.body} />
            </> : <NoText policy={policy} writer={writer} onWrite={() => edit()} />}
        </Panel>
        {ai && writer && policy.text ? <PolicyDraftPanel key={policy.text.number} orgId={orgId} policyId={policy.id} text={policy.text} panel={drafting} onUse={edit} /> : null}
      </div>
      <div className="policy-side">
        {active ? <Approval policy={policy} orgId={orgId} admin={admin} busy={editing || reading !== null} /> : null}
        <Panel title={t("versions")}>
          {policy.approvals.length === 0 ? <Empty>{t("noVersions")}</Empty> : <ul className="policy-history">{policy.approvals.map((a, i) => <li key={a.recorded_at}>
            <p><strong>{t("version", { version: a.version })}</strong>{i === 0 && active ? <> <Badge state="policyCurrent">{t("inForce")}</Badge></> : null}</p>
            <p className="text-sm text-muted">{t("approvedBy", { approver: a.approver_name, date: day(a.approved_on), who: who(a.recorded_by) })}</p>
            {a.sha256 ? <p className="policy-hash">SHA-256 {a.sha256}</p> : null}
            {a.text_number !== null ? <button type="button" className="dashboard-button" onClick={() => read(a.text_number!)}>{t("see")}<span className="sr-only">{t("seeWhich", { number: a.text_number })}</span></button>
              : <p className="text-sm text-muted">{t("linkVersion")}</p>}
          </li>)}</ul>}
          {policy.texts.length > 1 ? <details className="policy-texts"><summary>{t("texts")} ({policy.texts.length})</summary>
            <ul className="policy-history">{policy.texts.map((x) => <li key={x.number}>
              <p><strong>{t("text", { number: x.number })}</strong>{x.note ? ` · ${x.note}` : ""}</p>
              <p className="text-sm text-muted">{t("savedBy", { who: who(x.written_by), date: day(x.written_at) })}</p>
              <button type="button" className="dashboard-button" onClick={() => read(x.number)}>{t("see")}<span className="sr-only">{t("seeWhich", { number: x.number })}</span></button>
            </li>)}</ul></details> : null}
        </Panel>
        {policy.location_url ? <Panel title={l("location")}><a href={policy.location_url} className="text-link underline policy-link" rel="noopener noreferrer" target="_blank">{l("openDocument")}</a></Panel> : null}
        {admin ? <Retire orgId={orgId} policyId={policy.id} /> : null}
      </div>
    </div>
  </div>;
}

function NoText({ policy, writer, onWrite }: { policy: PolicyDetail; writer: boolean; onWrite: () => void }) {
  const t = useTranslations("routines.policy");
  return <>
    <Empty>{policy.location_url ? <>{t("linked")}{writer ? <> {t("linkedMove")}</> : null}</> : t(writer ? "blank" : "blankReader")}</Empty>
    {writer ? <p className="policy-start"><button type="button" className={policy.location_url ? "dashboard-button" : "button-primary"} onClick={onWrite}>{t("write")}</button></p> : null}
  </>;
}

/** Only a person approves, and only what they can read here: the latest text, with no gaps left. */
function Approval({ policy, orgId, admin, busy }: { policy: PolicyDetail; orgId: string; admin: boolean; busy: boolean }) {
  const t = useTranslations("routines.policy");
  const [open, setOpen] = useState(false);
  if (!policy.text && !policy.location_url) return null;
  const same = policy.latest !== null && policy.latest.text_number === policy.text_number;
  const gaps = policy.text?.gaps.length ?? 0;
  const number = policy.text_number;
  const reason = gaps > 0 ? t("approvalGaps") : !admin ? (same ? t("current") : t("approvalAdmin")) : busy ? t("approvalOther") : null;
  return <Panel title={t("approval")}>
    {reason ? <p className="text-sm">{reason}</p> : <div className="policy-approve">
      {number !== null ? <p className="text-sm">{same ? `${t("current")} ` : ""}{same && !open ? "" : t("approvalExact", { number })}</p> : null}
      {open ? <ApproveForm key={number} orgId={orgId} policyId={policy.id} textNumber={number}
        version={nextVersion(policy.approvals.map((a) => a.version))} approver={policy.latest?.approver_name} onDone={() => setOpen(false)} />
        : <button type="button" className={same ? "dashboard-button" : "button-primary"} onClick={() => setOpen(true)}>{t(same ? "reviewSame" : "approve")}</button>}
    </div>}
  </Panel>;
}

function Retire({ orgId, policyId }: { orgId: string; policyId: string }) {
  const t = useTranslations("routines.policy");
  const retire = useRetirePolicy(orgId, policyId);
  const send = useSingleMutate(retire);
  const id = useId();
  const [open, setOpen] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    send({ reason: String(new FormData(e.currentTarget).get("reason") ?? "") });
  }
  if (!open) return <p className="policy-retire"><button type="button" className="dashboard-button" onClick={() => setOpen(true)}>{t("retire")}</button></p>;
  return <Panel title={t("retire")} description={t("retireHelp")} className="danger-zone">
    <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={id}>{t("retireReason")}</label><input id={id} name="reason" required maxLength={500} autoFocus /></span>
      <div className="form-actions"><button type="submit" className="button-danger" disabled={retire.isPending}>{t("retireConfirm")}</button>
        <button type="button" className="dashboard-button" onClick={() => setOpen(false)}>{t("cancel")}</button></div>
      {retire.isError ? <ErrorMessage error={retire.error} /> : null}
    </form>
  </Panel>;
}
