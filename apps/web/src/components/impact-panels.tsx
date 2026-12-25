"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type ActivityDetail, type Impact, IMPACT_OUTCOMES, type ImpactDecisionInput, type ImpactRisk, LEVELS, type PrivacyRules, useDecideImpact, useImpact, useSaveAssessment, useScreenActivity } from "@/lib/api/privacy";
import type { Membership } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge, type Severity } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import type { State } from "@atesta/ui/severity";
import { OfficialText, ruleOf, useDay, useRule } from "./privacy-rules";
import { isoToday } from "./supplier-form";

const STATES = { not_screened: "impactNotScreened", not_needed: "impactNotNeeded", needed: "impactUndecided", drafted: "impactUndecided",
  proceed: "impactDecided", consult: "impactConsult", stop: "impactStop", with_controller: "impactNotNeeded" } as const satisfies Record<ActivityDetail["impact"]["state"], State>;

/** The impact assessment of one activity (privacy-register spec, issue 609): the check, the assessment
 *  and the decision, each by a person. Atesta quotes the criteria and concludes nothing (ADR-005). */
export function ImpactPanels({ activity: a, rules, org }: { activity: ActivityDetail; rules: PrivacyRules; org: Membership }) {
  const t = useTranslations("privacy.impact");
  const query = useImpact(org.organization_id, a.id);
  if (a.role === "processor") return <Panel title={t("title")}><p className="text-muted">{t("controllerDoes")}</p></Panel>;
  if (query.isPending) return <Panel title={t("title")}><Loading /></Panel>;
  if (query.isError) return <Panel title={t("title")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  const impact = query.data;
  const open = !a.ended_on;
  return <>
    <Screening activity={a} impact={impact} rules={rules} orgId={org.organization_id} canEdit={open && isContributor(org.role)} />
    {impact.screenings[0]?.needed || impact.assessments.length > 0
      ? <Assessment key={impact.assessments[0]?.id ?? "new"} activity={a} impact={impact} rules={rules} orgId={org.organization_id} canEdit={open && isContributor(org.role)} canDecide={open && canReviewControls(org.role)} /> : null}
  </>;
}

function Screening({ activity: a, impact, rules, orgId, canEdit }: { activity: ActivityDetail; impact: Impact; rules: PrivacyRules; orgId: string; canEdit: boolean }) {
  const t = useTranslations("privacy.impact");
  const p = useTranslations("privacy");
  const s = useTranslations("routines.suppliers");
  const read = useRule();
  const day = useDay();
  const id = useId();
  const save = useScreenActivity(orgId, a.id);
  const latest = impact.screenings[0];
  const [editing, setEditing] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [needed, setNeeded] = useState("");
  const listed = rules.impact_criteria.filter((c) => c.group === "list" && chosen.includes(c.key)).length;
  const required = rules.impact_criteria.filter((c) => c.group === "required" && chosen.includes(c.key)).length;
  function start() {
    setChosen(latest?.criteria ?? []);
    setNeeded(latest ? String(latest.needed) : "");
    setEditing(true);
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    save.mutate({ criteria: chosen, needed: needed === "true", reasoning: String(new FormData(e.currentTarget).get("reasoning") ?? "") }, { onSuccess: () => setEditing(false) });
  }
  const group = (kind: "required" | "list") => <fieldset className="routine-form-wide"><legend>{t(`group.${kind}`)}</legend>
    <div className="criteria-choices">{rules.impact_criteria.filter((c) => c.group === kind).map((c) => { const r = read(c); return <div key={c.key}>
      <span className="checkbox-row"><input id={`${id}-${c.key}`} type="checkbox" checked={chosen.includes(c.key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, c.key] : chosen.filter((k) => k !== c.key))} />
        <label htmlFor={`${id}-${c.key}`}>{r.title}</label></span>
      <OfficialText rule={c} /></div>; })}</div>
  </fieldset>;
  return <Panel title={t("check")} description={t("checkHelp")} actions={<><Badge state={STATES[a.impact.state]}>{p(`impactStates.${a.impact.state}`)}</Badge>
    {canEdit && !editing ? <button type="button" className="dashboard-button" onClick={start}>{t(latest ? "checkAgain" : "checkNow")}</button> : null}</>}>
    {editing ? <form onSubmit={submit} className="routine-form">
      {group("required")}
      {group("list")}
      <p className="routine-form-wide text-sm" role="status">{t("counted", { required, listed })}</p>
      <span><label htmlFor={`${id}-needed`}>{t("needed")}</label>
        <select id={`${id}-needed`} required value={needed} onChange={(e) => setNeeded(e.target.value)}><option value="" disabled>{p("activity.choose")}</option><option value="true">{t("neededYes")}</option><option value="false">{t("neededNo")}</option></select></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-why`}>{t("why")}</label><textarea id={`${id}-why`} name="reasoning" rows={3} required maxLength={2000} defaultValue={latest?.reasoning} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("saveCheck")}</button><button type="button" className="dashboard-button" onClick={() => { save.reset(); setEditing(false); }}>{s("cancel")}</button></div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
    </form> : latest ? <>
      <p><strong>{t(latest.needed ? "neededYes" : "neededNo")}</strong> · <span className="text-muted">{day(latest.recorded_at)}</span></p>
      <p className="wrap-anywhere">{latest.reasoning}</p>
      {latest.criteria.length > 0 ? <ul className="dossier-list">{latest.criteria.map((k) => { const c = ruleOf(rules.impact_criteria, k); return c ? <li key={k}>{read(c).title} ({read(c).cite})</li> : null; })}</ul>
        : <p className="text-sm text-muted">{t("noCriteria")}</p>}
      {a.impact.changed_since && a.impact.state === "not_needed" ? <p className="missing-line">{t("changedSinceCheck")}</p> : null}
    </> : <p className="text-muted">{t("notChecked")}</p>}
  </Panel>;
}

const RISK: ImpactRisk = { risk: "", likelihood: "medium", severity: "medium", measures: "", remaining: "medium" };
const LEVEL_SEVERITY: Record<ImpactRisk["remaining"], Severity> = { low: "done", medium: "pending", high: "overdue" };

function Assessment({ activity: a, impact, rules, orgId, canEdit, canDecide }: { activity: ActivityDetail; impact: Impact; rules: PrivacyRules; orgId: string; canEdit: boolean; canDecide: boolean }) {
  const t = useTranslations("privacy.impact");
  const s = useTranslations("routines.suppliers");
  const day = useDay();
  const id = useId();
  const save = useSaveAssessment(orgId, a.id);
  const latest = impact.assessments[0];
  const decision = impact.decisions[0];
  const [editing, setEditing] = useState(false);
  const [risks, setRisks] = useState<(ImpactRisk & { key: number })[]>([]);
  const [next, setNext] = useState(1);
  const high = latest?.risks.some((r) => r.remaining === "high") ?? false;
  function start() {
    const rows = latest?.risks.length ? latest.risks : [RISK];
    setRisks(rows.map((r, key) => ({ ...r, key })));
    setNext(rows.length);
    setEditing(true);
  }
  const change = (key: number, over: Partial<ImpactRisk>) => setRisks(risks.map((r) => (r.key === key ? { ...r, ...over } : r)));
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    save.mutate({ description: text("description"), necessity: text("necessity"), officer_advice: text("officer_advice"), people_views: text("people_views"),
      risks: risks.map(({ risk, likelihood, severity, measures, remaining }) => ({ risk, likelihood, severity, measures, remaining })) }, { onSuccess: () => setEditing(false) });
  }
  const area = (name: "description" | "necessity" | "officer_advice" | "people_views", max: number, required: boolean) => <span className="routine-form-wide"><label htmlFor={`${id}-${name}`}>{t(required ? name : `${name}Optional`)}</label>
    <textarea id={`${id}-${name}`} name={name} rows={required ? 4 : 2} required={required} maxLength={max} defaultValue={latest?.[name]} /></span>;
  const level = (r: ImpactRisk & { key: number }, field: "likelihood" | "severity" | "remaining") => <span><label htmlFor={`${id}-${field}-${r.key}`}>{t(field)}</label>
    <select id={`${id}-${field}-${r.key}`} value={r[field]} onChange={(e) => change(r.key, { [field]: e.target.value })}>{LEVELS.map((l) => <option key={l} value={l}>{t(`levels.${l}`)}</option>)}</select></span>;
  return <Panel title={t("title")} description={t("help")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={start}>{t(latest ? "edit" : "write")}</button> : null}>
    {editing ? <form onSubmit={submit} className="routine-form">
      <div className="routine-form-wide"><OfficialText rule={rules.impact_contents} /></div>
      {area("description", 5000, true)}
      {area("necessity", 5000, true)}
      {risks.map((r, i) => <fieldset key={r.key} className="form-group"><legend>{t("riskNumber", { number: i + 1 })}</legend>
        <span className="routine-form-wide"><label htmlFor={`${id}-risk-${r.key}`}>{t("risk")}</label><input id={`${id}-risk-${r.key}`} required maxLength={500} value={r.risk} onChange={(e) => change(r.key, { risk: e.target.value })} /></span>
        {level(r, "likelihood")}{level(r, "severity")}{level(r, "remaining")}
        <span className="routine-form-wide"><label htmlFor={`${id}-measures-${r.key}`}>{t("measures")}</label><input id={`${id}-measures-${r.key}`} maxLength={1000} value={r.measures} onChange={(e) => change(r.key, { measures: e.target.value })} /></span>
        {risks.length > 1 ? <div className="routine-form-wide"><button type="button" className="dashboard-button" onClick={() => setRisks(risks.filter((x) => x.key !== r.key))}>{t("removeRisk", { number: i + 1 })}</button></div> : null}
      </fieldset>)}
      {risks.length < 50 ? <div className="routine-form-wide"><button type="button" className="dashboard-button" onClick={() => { setRisks([...risks, { ...RISK, key: next }]); setNext(next + 1); }}>{t("addRisk")}</button></div> : null}
      {area("officer_advice", 2000, false)}
      {area("people_views", 2000, false)}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("save")}</button><button type="button" className="dashboard-button" onClick={() => { save.reset(); setEditing(false); }}>{s("cancel")}</button></div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
    </form> : !latest ? <><p className="text-muted">{t("notWritten")}</p><OfficialText rule={rules.impact_contents} /></> : <>
      <dl className="record-facts">
        <div><dt>{t("description")}</dt><dd>{latest.description}</dd></div>
        <div><dt>{t("necessity")}</dt><dd>{latest.necessity}</dd></div>
        {latest.officer_advice ? <div><dt>{t("officer_advice")}</dt><dd>{latest.officer_advice}</dd></div> : null}
        {latest.people_views ? <div><dt>{t("people_views")}</dt><dd>{latest.people_views}</dd></div> : null}
      </dl>
      <div className="table-region risk-table" role="region" aria-label={t("risks")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("risk")}</th><th scope="col">{t("likelihood")}</th><th scope="col">{t("severity")}</th><th scope="col">{t("measures")}</th><th scope="col">{t("remaining")}</th></tr></thead>
        <tbody>{latest.risks.map((r, i) => <tr key={i}><td data-label={t("risk")}>{r.risk}</td><td data-label={t("likelihood")}>{t(`levels.${r.likelihood}`)}</td><td data-label={t("severity")}>{t(`levels.${r.severity}`)}</td>
          <td data-label={t("measures")} className={r.measures ? undefined : "text-muted"}>{r.measures || s("notRecorded")}</td><td data-label={t("remaining")}><Badge severity={LEVEL_SEVERITY[r.remaining]}>{t(`levels.${r.remaining}`)}</Badge></td></tr>)}</tbody>
      </table></div>
      <p className="text-sm text-muted">{t("written", { date: day(latest.recorded_at), count: impact.assessments.length })}</p>
      {high ? <div className="high-risk"><p>{t("highRemains")}</p><OfficialText rule={rules.prior_consultation} /></div> : null}
      <h3 className="panel-subtitle">{t("decision")}</h3>
      {decision ? <p className="wrap-anywhere"><strong>{t(`outcomes.${decision.outcome}`)}</strong> · <span className="text-muted">{day(decision.decided_on)}{decision.next_review_on ? ` · ${t("nextReview", { date: day(decision.next_review_on) })}` : null}</span><span className="block">{decision.reasoning}</span></p>
        : <p className="text-muted">{t("undecided")}</p>}
      {decision && decision.assessment_id !== latest.id ? <p className="missing-line">{t("newerText")}</p> : decision && a.impact.changed_since ? <p className="missing-line">{t("changedSince")}</p> : null}
      {canDecide ? <Decide activityId={a.id} assessmentId={latest.id} orgId={orgId} /> : null}
    </>}
  </Panel>;
}

function Decide({ activityId, assessmentId, orgId }: { activityId: string; assessmentId: string; orgId: string }) {
  const t = useTranslations("privacy.impact");
  const p = useTranslations("privacy");
  const id = useId();
  const decide = useDecideImpact(orgId, activityId);
  const [decided, setDecided] = useState(isoToday);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const text = (name: string) => String(data.get(name) ?? "");
    decide.mutate({ assessment_id: assessmentId, outcome: text("outcome") as ImpactDecisionInput["outcome"], reasoning: text("reasoning"), decided_on: decided, next_review_on: text("next_review_on") || null }, { onSuccess: () => form.reset() });
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label><select id={`${id}-outcome`} name="outcome" required defaultValue=""><option value="" disabled>{p("activity.choose")}</option>{IMPACT_OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}</select></span>
    <span><label htmlFor={`${id}-on`}>{t("decidedOn")}</label><input id={`${id}-on`} type="date" required max={isoToday()} value={decided} onChange={(e) => setDecided(e.target.value)} /></span>
    <span><label htmlFor={`${id}-next`}>{t("reviewOn")}</label><input id={`${id}-next`} name="next_review_on" type="date" min={decided} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-why`}>{t("reasons")}</label><textarea id={`${id}-why`} name="reasoning" rows={3} required maxLength={2000} /></span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={decide.isPending}>{t("decide")}</button></div>
    {decide.isError ? <ErrorMessage error={decide.error} /> : null}
    {decide.isSuccess ? <p role="status" className="routine-form-wide text-sm">{t("decided")}</p> : null}
  </form>;
}
