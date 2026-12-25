"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Breach, BREACH_RISKS, type BreachInput, NATURES, type PrivacyRules, useBreach, usePrivacyRules, useSaveBreach } from "@/lib/api/privacy";
import type { Incident } from "@/lib/api/routines";
import type { Membership } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { sentenceCase } from "@/lib/summaries";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { localInput } from "./incidents-view";
import { RuleSelect, ruleOf, useDay, useRule } from "./privacy-rules";
import { isoToday } from "./supplier-form";

/** The personal data breach of an incident (privacy-register spec, issue 611): what an authority's form
 *  asks for, recorded with the incident. The risk is a person's judgement (ADR-005). */
export function BreachPanel({ org, incident }: { org: Membership; incident: Incident }) {
  const t = useTranslations("privacy.breach");
  const p = useTranslations("privacy");
  const format = useFormatter();
  const query = useBreach(org.organization_id, incident.id);
  const rules = usePrivacyRules(org.organization_id);
  const [editing, setEditing] = useState(false);
  const canEdit = isContributor(org.role) && !incident.closed_at;
  if (!incident.personal_data && !canEdit) return null;
  if (query.isPending || rules.isPending) return <Panel title={t("title")}><Loading /></Panel>;
  if (query.isError || rules.isError) return <Panel title={t("title")}><LoadError error={query.error ?? rules.error} onRetry={() => { void query.refetch(); void rules.refetch(); }} /></Panel>;
  const [now, ...earlier] = query.data.versions;
  return <Panel title={t("title")} description={t("help")} actions={<>
    {incident.personal_data ? <Badge state={now ? "breachDocumented" : "breachUndocumented"}>{p(now ? "breachRecorded" : "breachMissing")}</Badge> : null}
    {canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(true)}>{t(now ? "edit" : "record")}</button> : null}</>}>
    {editing ? <BreachForm now={now} rules={rules.data} orgId={org.organization_id} incident={incident} done={() => setEditing(false)} />
      : now ? <Recorded breach={now} rules={rules.data} /> : <p className="text-muted">{t(incident.personal_data ? "none" : "notFlagged")}</p>}
    {!editing && earlier.length > 0 ? <p className="text-sm text-muted">{t("versions", { count: earlier.length + 1, time: format.dateTime(new Date(now!.recorded_at), { dateStyle: "medium", timeStyle: "short" }) })}</p> : null}
  </Panel>;
}

function Recorded({ breach: b, rules }: { breach: Breach; rules: PrivacyRules }) {
  const t = useTranslations("privacy.breach");
  const s = useTranslations("routines.suppliers");
  const format = useFormatter();
  const day = useDay();
  const read = useRule();
  const exception = ruleOf(rules.breach_exceptions, b.not_told_reason);
  const counted = (text: string, count: number | null) => [count === null ? null : t("approx", { number: format.number(count) }), text].filter(Boolean).join(": ");
  const facts: [string, string][] = [
    [t("role"), t(`roles.${b.role}`)], [t("nature"), sentenceCase(format.list(b.nature.map((n) => t(`natures.${n}`)), { type: "conjunction" }))], [t("awareAt"), b.aware_at ? format.dateTime(new Date(b.aware_at), { dateStyle: "medium", timeStyle: "short" }) : t("awareSame")], [t("facts"), b.facts],
    [t("people"), counted(b.people, b.people_count)], [t("data"), counted(b.data, b.records_count)], [t("consequences"), b.consequences], [t("measures"), b.measures],
    [t("risk"), [t(`risks.${b.risk ?? "not_assessed"}`), b.risk_reasoning].filter(Boolean).join(". ")],
    b.role === "processor" ? [t("controllerTold"), b.controller_told_on ? day(b.controller_told_on) : ""]
      : [t("peopleTold"), b.people_told_on ? day(b.people_told_on) : exception ? t("exception", { title: read(exception).title, cite: read(exception).cite }) : ""],
  ];
  return <>
    <dl className="record-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className={v ? undefined : "text-muted"}>{v || s("notRecorded")}</dd></div>)}</dl>
    {b.role === "processor" || b.risk === "unlikely" ? <p className="text-sm">{t(b.role === "processor" ? "stoppedProcessor" : "stoppedUnlikely")}</p> : null}
  </>;
}

function BreachForm({ now, rules, orgId, incident, done }: { now: Breach | undefined; rules: PrivacyRules; orgId: string; incident: Incident; done: () => void }) {
  const t = useTranslations("privacy.breach");
  const p = useTranslations("privacy");
  const s = useTranslations("routines.suppliers");
  const id = useId();
  const save = useSaveBreach(orgId, incident.id);
  const format = useFormatter();
  const time = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium", timeStyle: "short" });
  const [role, setRole] = useState<BreachInput["role"]>(now?.role ?? "controller");
  const [nature, setNature] = useState<BreachInput["nature"]>(now?.nature ?? []);
  const [risk, setRisk] = useState(now?.risk ?? "");
  const [told, setTold] = useState(now?.people_told_on ?? "");
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const count = (name: string) => (text(name) === "" ? null : Number(text(name)));
    const aware = text("aware_at");
    save.mutate({ aware_at: aware ? new Date(aware).toISOString() : null, role, nature, facts: text("facts"), people: text("people"), people_count: count("people_count"), data: text("data"), records_count: count("records_count"), consequences: text("consequences"),
      measures: text("measures"), risk: (risk || null) as BreachInput["risk"], risk_reasoning: text("risk_reasoning"), controller_told_on: text("controller_told_on") || null, people_told_on: told || null, not_told_reason: text("not_told_reason") || null }, { onSuccess: done });
  }
  const area = (name: "facts" | "people" | "data" | "consequences" | "measures", max: number, required = false) => <span className="routine-form-wide"><label htmlFor={`${id}-${name}`}>{t(required ? name : `${name}Optional`)}</label>
    <textarea id={`${id}-${name}`} name={name} rows={2} required={required} maxLength={max} defaultValue={now?.[name]} /></span>;
  const number = (name: "people_count" | "records_count") => <span><label htmlFor={`${id}-${name}`}>{t(name)}</label><input id={`${id}-${name}`} name={name} type="number" min={0} max={2_000_000_000} defaultValue={now?.[name] ?? ""} /></span>;
  return <form onSubmit={submit} className="routine-form">
    <span className="routine-form-wide"><label htmlFor={`${id}-role`}>{t("role")}</label>
      <select id={`${id}-role`} value={role} onChange={(e) => { setRole(e.target.value as BreachInput["role"]); setTold(""); }}>{(["controller", "processor"] as const).map((r) => <option key={r} value={r}>{t(`roleHelp.${r}`)}</option>)}</select></span>
    <fieldset className="routine-form-wide"><legend>{t("nature")}</legend>
      <div className="supplier-terms">{NATURES.map((n, i) => <span key={n} className="checkbox-row"><input id={`${id}-${n}`} type="checkbox" checked={nature.includes(n)} required={i === 0 && nature.length === 0} onChange={(e) => setNature(e.target.checked ? [...nature, n] : nature.filter((x) => x !== n))} />
        <label htmlFor={`${id}-${n}`}>{t(`natureHelp.${n}`)}</label></span>)}</div></fieldset>
    <span className="routine-form-wide"><label htmlFor={`${id}-aware`}>{t("awareAtOptional")}</label>
      <input id={`${id}-aware`} name="aware_at" type="datetime-local" min={localInput(new Date(incident.aware_at))} max={localInput(new Date())} defaultValue={now?.aware_at ? localInput(new Date(now.aware_at)) : ""} aria-describedby={`${id}-aware-help`} />
      <span id={`${id}-aware-help`} className="text-sm text-muted">{t("awareHelp", { time: time(incident.aware_at) })}</span></span>
    {area("facts", 2000, true)}
    {area("people", 1000)}{number("people_count")}
    {area("data", 1000)}{number("records_count")}
    {area("consequences", 2000)}
    {area("measures", 2000)}
    <span className="routine-form-wide"><label htmlFor={`${id}-risk`}>{t("risk")}</label>
      <select id={`${id}-risk`} value={risk} onChange={(e) => setRisk(e.target.value as typeof risk)} aria-describedby={`${id}-risk-help`}><option value="">{t("risks.not_assessed")}</option>{BREACH_RISKS.map((r) => <option key={r} value={r}>{t(`risks.${r}`)}</option>)}</select>
      <span id={`${id}-risk-help`} className="text-sm text-muted">{t("riskHelp")}</span></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-why`}>{t(risk ? "risk_reasoning" : "risk_reasoningOptional")}</label><textarea id={`${id}-why`} name="risk_reasoning" rows={2} required={Boolean(risk)} maxLength={2000} defaultValue={now?.risk_reasoning} /></span>
    {role === "processor" ? <span><label htmlFor={`${id}-controller`}>{t("controllerTold")}</label><input id={`${id}-controller`} name="controller_told_on" type="date" max={isoToday()} defaultValue={now?.controller_told_on ?? ""} /></span>
      : <><span><label htmlFor={`${id}-told`}>{t("peopleTold")}</label><input id={`${id}-told`} type="date" max={isoToday()} value={told} onChange={(e) => setTold(e.target.value)} /></span>
        {told ? null : <RuleSelect label={t("notToldReason")} name="not_told_reason" rules={rules.breach_exceptions} value={now?.not_told_reason} empty={p("activity.noneChosen")} />}</>}
    <p className="routine-form-wide text-sm text-muted">{rules.reviewed_by ? p("reviewedBy", { name: rules.reviewed_by }) : p("pendingReview")}</p>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{s("save")}</button><button type="button" className="dashboard-button" onClick={done}>{s("cancel")}</button></div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}
