"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Objective, type ObjectiveCloseInput, OUTCOMES, useChangeObjective, useCloseObjective, useMeasureObjective, useObjective, useReopenObjective } from "@/lib/api/governance";
import { useMembers } from "@/lib/api/hooks";
import { type Membership, orgGovernance, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { LineChart } from "./charts";
import { ObjectiveStatus, useAmounts } from "./management-facts";
import { ObjectiveForm } from "./objective-form";
import { RecordFacts, useDay } from "./record-facts";
import { isoToday } from "./supplier-form";

/** One objective (governance spec): its target, its values over time, how it ended and its history. */
export function ObjectiveView({ org, objectiveId }: { org: Membership; objectiveId: string }) {
  const g = useTranslations("governance");
  const t = useTranslations("governance.objectives");
  const orgId = org.organization_id;
  const query = useObjective(orgId, objectiveId);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: g("title"), href: orgGovernance(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("objective")} /><Loading /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("objective")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const o = query.data;
  const admin = canReviewControls(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: o.title }]} title={o.title} description={o.indicator} actions={<ObjectiveStatus objective={o} />} />
    {o.outcome ? <Outcome objective={o} orgId={orgId} admin={admin} /> : null}
    <Plan objective={o} orgId={orgId} canEdit={admin && !o.outcome} />
    <Values objective={o} orgId={orgId} canMeasure={isContributor(org.role) && !o.outcome && o.source === "manual"} />
    {admin && !o.outcome ? <Close objective={o} orgId={orgId} /> : null}
    <Panel title={g("history")}><History objective={o} /></Panel>
  </div>;
}

function Outcome({ objective: o, orgId, admin }: { objective: Objective; orgId: string; admin: boolean }) {
  const t = useTranslations("governance.objectives");
  const reopen = useReopenObjective(orgId, o.id);
  return <Panel title={t("outcome")} actions={admin ? <button type="button" className="dashboard-button" disabled={reopen.isPending} onClick={() => reopen.mutate(undefined)}>{t("reopen")}</button> : null}>
    <p className="action-text">{o.outcome_note}</p>
    {reopen.isError ? <ErrorMessage error={reopen.error} /> : null}
  </Panel>;
}

function Plan({ objective: o, orgId, canEdit }: { objective: Objective; orgId: string; canEdit: boolean }) {
  const t = useTranslations("governance.objectives");
  const g = useTranslations("governance");
  const day = useDay();
  const { target } = useAmounts();
  const members = useMembers(orgId);
  const change = useChangeObjective(orgId, o.id);
  const [editing, setEditing] = useState<string | null>(null); // the version the form was opened on
  const found = members.data?.find((m) => m.user_id === o.owner_user_id);
  const owner = !o.owner_user_id ? t("noOwner") : found ? found.display_name ?? found.email : t(members.isSuccess ? "formerMember" : "assigned"); // auditors see no names
  return <Panel title={t("plan")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(o.version_id)}>{t("edit")}</button> : null}>
    {editing ? <ObjectiveForm orgId={orgId} objective={o} pending={change.isPending} error={change.error} submitLabel={t("save")}
      onSubmit={(body) => change.mutate({ ...body, version_id: editing }, { onSuccess: () => setEditing(null) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { change.reset(); setEditing(null); }}>{g("cancel")}</button>} />
      : <RecordFacts facts={[[t("target"), target(o)], [t("dueOn"), day(o.due_on)], [t("owner"), owner],
        [t("check"), o.source !== "manual" ? t("automatic") : o.check_months ? t("every", { count: o.check_months }) : t("noCheck")],
        ...(o.next_check_on ? [[t("nextCheck"), day(o.next_check_on)] as const] : [])]} />}
  </Panel>;
}

function Values({ objective: o, orgId, canMeasure }: { objective: Objective; orgId: string; canMeasure: boolean }) {
  const t = useTranslations("governance.objectives");
  const day = useDay();
  const format = useFormatter();
  const { amount } = useAmounts();
  const percent = o.unit === "%";
  // The unit goes in the title: beside every tick it would not fit.
  const short = (v: number) => percent ? amount(v, "%") : format.number(v, { maximumFractionDigits: 2, notation: v >= 10_000 ? "compact" : "standard" });
  const [measuring, setMeasuring] = useState(false);
  const drawn = o.values.length > 1 && o.values.every((v) => v.value >= 0); // the chart starts at zero
  return <Panel title={t("values")} description={o.source === "manual" ? undefined : t("automaticHelp")}
    actions={canMeasure && !measuring ? <button type="button" className="dashboard-button" onClick={() => setMeasuring(true)}>{t("measure")}</button> : null}>
    {drawn ? <LineChart title={percent ? o.indicator : `${o.indicator} (${o.unit})`} points={o.values.map((v) => ({ label: day(v.measured_on), value: v.value }))} periodLabel={t("measuredOn")} valueLabel={t("valueIn", { unit: o.unit })} tableLabel={t("allValues")} format={short} />
      : o.values.length === 0 ? <p className="text-muted">{t(o.source === "manual" ? "noValues" : "notStarted")}</p>
      : o.source === "manual" ? null : <ul className="dossier-list">{o.values.map((v) => <li key={v.measured_on}>{day(v.measured_on)}: {amount(v.value, o.unit)}</li>)}</ul>}
    {o.measurements.length > 0 ? <ol className="update-list mt-4">{o.measurements.map((m) => <li key={m.recorded_at}>
      <span className="text-sm text-muted">{day(m.measured_on)}</span><span><span className="tabular-nums">{amount(m.value, o.unit)}</span>{m.note ? <span className="block text-sm text-muted">{m.note}</span> : null}</span></li>)}</ol> : null}
    {canMeasure && measuring ? <Measure objective={o} orgId={orgId} close={() => setMeasuring(false)} /> : null}
  </Panel>;
}

function Measure({ objective: o, orgId, close }: { objective: Objective; orgId: string; close: () => void }) {
  const g = useTranslations("governance");
  const t = useTranslations("governance.objectives");
  const id = useId();
  const measure = useMeasureObjective(orgId, o.id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    measure.mutate({ value: Number(data.get("value")), measured_on: String(data.get("measured_on")), note: String(data.get("note")) }, { onSuccess: close });
  }
  return <form onSubmit={submit} className="routine-form mt-4" aria-label={t("measure")}>
    <span><label htmlFor={`${id}-value`}>{t("valueIn", { unit: o.unit })}</label><input id={`${id}-value`} name="value" type="number" inputMode="decimal" step="0.01" required /></span>
    <span><label htmlFor={`${id}-on`}>{t("measuredOn")}</label><input id={`${id}-on`} name="measured_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
    <span><label htmlFor={`${id}-note`}>{t("note")}</label><input id={`${id}-note`} name="note" maxLength={1000} /></span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={measure.isPending}>{t("measure")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{g("cancel")}</button></div>
    {measure.isError ? <ErrorMessage error={measure.error} /> : null}
  </form>;
}

function Close({ objective: o, orgId }: { objective: Objective; orgId: string }) {
  const t = useTranslations("governance.objectives");
  const g = useTranslations("governance");
  const id = useId();
  const close = useCloseObjective(orgId, o.id);
  const [asking, setAsking] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    close.mutate({ outcome: String(data.get("outcome")) as ObjectiveCloseInput["outcome"], note: String(data.get("note")) });
  }
  return <Panel title={t("close")} description={t("closeHelp")}>
    {asking ? <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label>
        <select id={`${id}-outcome`} name="outcome" required defaultValue=""><option value="" disabled>{t("choose")}</option>{OUTCOMES.map((x) => <option key={x} value={x}>{t(`outcomes.${x}`)}</option>)}</select></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-note`}>{t("outcomeNote")}</label><textarea id={`${id}-note`} name="note" rows={2} required maxLength={1000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={close.isPending}>{t("close")}</button>
        <button type="button" className="dashboard-button" onClick={() => { close.reset(); setAsking(false); }}>{g("cancel")}</button></div>
      {close.isError ? <ErrorMessage error={close.error} /> : null}
    </form> : <button type="button" className="dashboard-button" onClick={() => setAsking(true)}>{t("close")}</button>}
  </Panel>;
}

const FIELDS = { title: "name", indicator: "indicator", source: "source", framework_key: "framework", direction: "direction", target: "target", unit: "unit", due_on: "dueOn", owner_user_id: "owner", check_months: "check", outcome: "outcome" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ objective: o }: { objective: Objective }) {
  const t = useTranslations("governance.objectives");
  const g = useTranslations("governance");
  const format = useFormatter();
  return <ol className="update-list">{o.versions.map((v, i) => {
    const before = o.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => v[k] !== before[k]).map((k) => t(FIELDS[k])) : [];
    return <li key={v.recorded_at}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{!before ? t("recorded") : v.outcome && !before.outcome ? t("closedAs", { outcome: t(`outcomes.${v.outcome}`) }) : !v.outcome && before.outcome ? t("reopened") : g("changed", { fields: format.list(changed, { type: "conjunction" }) })}</span>
    </li>;
  })}</ol>;
}
