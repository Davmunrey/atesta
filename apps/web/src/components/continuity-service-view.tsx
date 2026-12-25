"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type Continuity, type ContinuityTest, type ContinuityTestInput, IMPACT_TIMES, TEST_KINDS, TEST_OUTCOMES, useApproveContinuity, useChangeContinuity, useContinuityService, useRecordContinuityTest } from "@/lib/api/continuity";
import { type Membership, orgContinuity, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { ContinuityForm } from "./continuity-form";
import { ContinuityStatus } from "./continuity-view";
import { DurationField, minutesOf, useSpan } from "./duration";
import { RecordLinkPanels } from "./record-links";
import { isoToday } from "@/lib/today";

const OUTCOME_STATE = { worked: "testWorked", with_problems: "testProblems", failed: "testFailed" } as const;

function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** One service (business-continuity spec): its impact analysis and plan, who approved them, its tests and its history. */
export function ContinuityServiceView({ org, serviceId }: { org: Membership; serviceId: string }) {
  const t = useTranslations("routines.continuity");
  const orgId = org.organization_id;
  const day = useDay();
  const query = useContinuityService(orgId, serviceId);
  const testing = useCreatePanel();
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgContinuity(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const s = query.data;
  const open = !s.ended_on;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: s.name }]} title={s.name} description={s.purpose} actions={<ContinuityStatus service={s} />} />
    <Analysis service={s} orgId={orgId} canEdit={isContributor(org.role)} />
    <RecordLinkPanels org={org} kind="continuity" id={s.id} />
    <Panel title={t("approval")} help={t("approvalHelp")}>
      <Approvals service={s} />
      {open && canReviewControls(org.role) ? <Approve service={s} orgId={orgId} /> : null}
    </Panel>
    <Panel title={t("tests")} help={t("testsHelp")} actions={open && isContributor(org.role) ? <CreateButton panel={testing} secondary>{t("addTest")}</CreateButton> : null}>
      {s.next_test_on && open ? <p className="mb-4">{t("nextTest", { date: day(s.next_test_on) })}</p> : null}
      {s.tests.length === 0 ? <p className="text-muted">{t("noTests")}</p> : <ul className="policy-list">{s.tests.map((x) => <Test key={x.id} test={x} />)}</ul>}
    </Panel>
    {open && isContributor(org.role) ? <AddTest serviceId={s.id} orgId={orgId} panel={testing} /> : null}
    <Panel title={t("history")}><History service={s} /></Panel>
  </div>;
}

function Analysis({ service: s, orgId, canEdit }: { service: Continuity; orgId: string; canEdit: boolean }) {
  const t = useTranslations("routines.continuity");
  const span = useSpan();
  const change = useChangeContinuity(orgId, s.id);
  const [editing, setEditing] = useState<string | null>(null); // the version the form was opened on
  const facts: readonly (readonly [string, ReactNode, "wide"?])[] = [
    ...IMPACT_TIMES.map((k) => [t(`impactAfter.${k}`), t(`impacts.${s[k]}`)] as const),
    [t("tolerated"), span(s.tolerated_minutes)], [t("rto"), span(s.rto_minutes)], [t("rpo"), span(s.rpo_minutes)],
    [t("leader"), s.leader], [t("planDocument"), s.plan_url ? <a key="plan" href={s.plan_url} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("openPlan")}</a> : null],
    [t("periods"), t("periodsValue", { review: s.review_months, test: s.test_months })],
    [t("dependsOn"), s.depends_on, "wide"], [t("plan"), s.plan, "wide"],
  ];
  return <Panel title={t("analysis")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(s.version_id)}>{t("edit")}</button> : null}>
    {editing ? <ContinuityForm service={s} pending={change.isPending} error={change.error} submitLabel={t("save")}
      onSubmit={(body) => change.mutate({ ...body, version_id: editing }, { onSuccess: () => setEditing(null) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { change.reset(); setEditing(null); }}>{t("cancel")}</button>} />
      : <dl className="dossier-facts record-facts">{facts.map(([label, value, wide]) => <div key={label} className={wide && "fact-wide"}><dt>{label}</dt><dd className={value ? undefined : "text-muted"}>{value || t("notRecorded")}</dd></div>)}</dl>}
  </Panel>;
}

function Approvals({ service: s }: { service: Continuity }) {
  const t = useTranslations("routines.continuity");
  const day = useDay();
  return <>
    {s.approval ? <p className="mb-4">{t("approvedBy", { name: s.approval.approver_name, date: day(s.approval.approved_on) })}{s.next_review_on && !s.ended_on ? <> · {t("nextReview", { date: day(s.next_review_on) })}</> : null}</p>
      : <p className="mb-4">{t(s.approvals.length ? "changedSinceApproval" : "neverApproved")}</p>}
    {s.approvals.length > (s.approval ? 1 : 0) ? <ol className="update-list" aria-label={t("earlierApprovals")}>{s.approvals.filter((a) => a.id !== s.approval?.id).map((a) => <li key={a.id}>
      <span className="text-sm text-muted tabular-nums">{day(a.approved_on)}</span><span>{t("approvedEarlier", { name: a.approver_name })}</span></li>)}</ol> : null}
  </>;
}

function Approve({ service, orgId }: { service: Continuity; orgId: string }) {
  const t = useTranslations("routines.continuity");
  const approve = useApproveContinuity(orgId, service.id);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    approve.mutate({ version_id: service.version_id, approver_name: String(data.get("approver_name") ?? ""), approved_on: String(data.get("approved_on") ?? "") }, { onSuccess: () => form.reset() });
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-name`}>{t("approver")}</label><input id={`${id}-name`} name="approver_name" required maxLength={200} /></span>
    <span><label htmlFor={`${id}-on`}>{t("approvedOn")}</label><input id={`${id}-on`} name="approved_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={approve.isPending}>{t(service.approval ? "approveAgain" : "approve")}</button></div>
    {approve.isError ? <ErrorMessage error={approve.error} /> : null}
  </form>;
}

function Test({ test: x }: { test: ContinuityTest }) {
  const t = useTranslations("routines.continuity");
  const day = useDay();
  return <li><div className="policy-row">
    <div className="min-w-0 wrap-anywhere">
      <span>{t("testLine", { kind: t(`kinds.${x.kind}`), date: day(x.tested_on) })}</span>
      <p className="text-sm text-muted typed-lines">{x.scenario}</p>
      <Measured label="recovery" real={x.recovery_minutes} goal={x.rto_minutes} />
      <Measured label="dataLoss" real={x.data_loss_minutes} goal={x.rpo_minutes} />
      {x.improvements ? <p className="text-sm typed-lines">{t("improvementsLine", { text: x.improvements })}</p> : null}
    </div>
    <Badge state={OUTCOME_STATE[x.outcome]}>{t(`outcomes.${x.outcome}`)}</Badge>
  </div></li>;
}

/** A time measured beside its objective, and whether it was within it: a comparison, not a verdict on the test. */
function Measured({ label, real, goal }: { label: "recovery" | "dataLoss"; real: number | null; goal: number }) {
  const t = useTranslations("routines.continuity");
  const span = useSpan();
  if (real === null) return null;
  const within = real <= goal;
  return <p className="text-sm">{t(`${label}Line`, { real: span(real, goal), goal: span(goal, real) })}{" "}<Badge state={within ? "objectiveMet" : "objectiveMissed"}>{t(within ? "within" : "beyond")}</Badge></p>;
}

function AddTest({ serviceId, orgId, panel }: { serviceId: string; orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.continuity");
  const add = useRecordContinuityTest(orgId, serviceId);
  const id = useId();
  const [kind, setKind] = useState<ContinuityTestInput["kind"] | "">("");
  const [outcome, setOutcome] = useState<ContinuityTestInput["outcome"] | "">("");
  const measured = kind !== "desk";
  const needed = outcome === "with_problems" || outcome === "failed";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!kind || !outcome) return;
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    add.mutate({ tested_on: text("tested_on"), kind, outcome, scenario: text("scenario"), improvements: text("improvements"),
      recovery_minutes: minutesOf(data, "recovery"), data_loss_minutes: minutesOf(data, "data_loss") },
    { onSuccess: () => { panel.close(); setKind(""); setOutcome(""); } });
  }
  return <CreatePanel panel={panel} title={t("addTest")} description={t("addTestHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-on`}>{t("testDate")}</label><input id={`${id}-on`} name="tested_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
      <span><label htmlFor={`${id}-kind`}>{t("kind")}</label><select id={`${id}-kind`} required value={kind} onChange={(e) => setKind(e.target.value as ContinuityTestInput["kind"])}>
        <option value="" disabled>{t("choose")}</option>{TEST_KINDS.map((k) => <option key={k} value={k}>{t(`kinds.${k}`)}</option>)}</select></span>
      <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label><select id={`${id}-outcome`} required value={outcome} onChange={(e) => setOutcome(e.target.value as ContinuityTestInput["outcome"])}>
        <option value="" disabled>{t("choose")}</option>{TEST_OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}</select></span>
      <DurationField name="recovery" label={t(measured ? "recovery" : "recoveryOptional")} required={measured} />
      <DurationField name="data_loss" label={t(measured ? "dataLoss" : "dataLossOptional")} required={measured} />
      <span className="routine-form-wide"><label htmlFor={`${id}-scenario`}>{t("scenario")}</label><textarea id={`${id}-scenario`} name="scenario" rows={2} required maxLength={2000} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-improve`}>{t(needed ? "improvements" : "improvementsOptional")}</label><textarea id={`${id}-improve`} name="improvements" rows={2} required={needed} maxLength={2000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("addTestAction")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </CreatePanel>;
}

const FIELDS = { name: "service", purpose: "purpose", impact_4h: "impactAfter.impact_4h", impact_1d: "impactAfter.impact_1d", impact_3d: "impactAfter.impact_3d", impact_1w: "impactAfter.impact_1w",
  tolerated_minutes: "tolerated", rto_minutes: "rto", rpo_minutes: "rpo", depends_on: "dependsOn", leader: "leader", plan: "plan", plan_url: "planDocument",
  review_months: "reviewMonths", test_months: "testMonths", ended_on: "endedOn" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ service }: { service: Continuity }) {
  const t = useTranslations("routines.continuity");
  const format = useFormatter();
  return <ol className="update-list">{service.versions.map((v, i) => {
    const before = service.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => v[k] !== before[k]).map((k) => t(FIELDS[k])) : [];
    return <li key={v.id}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("recorded")}</span>
    </li>;
  })}</ol>;
}
