"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { AI_GROUPS, AI_OUTCOMES, type AiAssessmentInput, type AiRules, type AiSystemDetail, useAiRules, useAiSystem, useAssessAiSystem, useChangeAiSystem } from "@/lib/api/ai-systems";
import { type Membership, orgAiSystems, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { addDays, isoToday } from "@/lib/today";
import { announce } from "@atesta/ui/announcer";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useFormFocus } from "@atesta/ui/focus";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AiSystemForm } from "./ai-system-form";
import { AiStateBadge } from "./ai-systems-view";
import { LegalNotice, OfficialText, ruleOf, useRule } from "./privacy-rules";
import { RecordFacts, useDay } from "./record-facts";

type Assessment = AiSystemDetail["assessments"][number];

/** One AI system (ai-systems spec): what it does, what an administrator decided about it, and its history. */
export function AiSystemView({ org, systemId }: { org: Membership; systemId: string }) {
  const t = useTranslations("aiSystems");
  const orgId = org.organization_id;
  const query = useAiSystem(orgId, systemId);
  const rules = useAiRules(orgId);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgAiSystems(orgId) }];
  if (!query.data || !rules.data) {
    const failed = query.isError ? query : rules.isError ? rules : null;
    return <><PageHeader crumbs={crumbs} title={t("title")} />{failed ? <LoadError error={failed.error} onRetry={() => void failed.refetch()} /> : <Loading label={t("loading")} />}</>;
  }
  const system = query.data;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: system.name }]} title={system.name} actions={<AiStateBadge system={system} />} />
    <Profile orgId={orgId} system={system} rules={rules.data} canEdit={isContributor(org.role)} />
    <Assessed orgId={orgId} system={system} rules={rules.data} canAssess={canReviewControls(org.role) && !system.ended_on} />
    <Panel title={t("history")}><History system={system} /></Panel>
    <LegalNotice rules={rules.data} />
  </div>;
}

function Profile({ orgId, system, rules, canEdit }: { orgId: string; system: AiSystemDetail; rules: AiRules; canEdit: boolean }) {
  const t = useTranslations("aiSystems");
  const day = useDay();
  const read = useRule();
  const format = useFormatter();
  const change = useChangeAiSystem(orgId, system.id);
  const [editing, setEditing] = useState<AiSystemDetail | null>(null); // the version the form was opened on
  const scope = useFormFocus<HTMLDivElement>(editing !== null);
  const done = () => { change.reset(); setEditing(null); };
  const roles = system.roles.map((k) => { const r = ruleOf(rules.roles, k); return r ? read(r).title : k; });
  return <div ref={scope}><Panel title={t("profile")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" data-opens-form onClick={() => setEditing(system)}>{t("edit")}</button> : null}>
    {editing ? <AiSystemForm orgId={orgId} system={editing} rules={rules} pending={change.isPending} error={change.error} submitLabel={t("save")}
      onSubmit={(body) => change.mutate({ ...body, version_id: editing.version_id }, { onSuccess: () => { done(); announce(t("saved")); } })}
      cancel={<button type="button" className="dashboard-button" onClick={done}>{t("cancel")}</button>} />
      : <RecordFacts facts={[[t("fields.purpose"), system.purpose], [t("use"), system.started_on && !system.ended_on ? t("since", { date: day(system.started_on) }) : t(`uses.${system.use}`)],
        [t("fields.supplier"), system.supplier_name], [t("fields.model"), system.model], [t("fields.owner"), system.owner], [t("fields.people"), system.people], [t("fields.oversight"), system.oversight],
        [t("fields.data"), system.data], [t("fields.personal_data"), system.personal_data === null ? null : t(system.personal_data ? "personal.yes" : "personal.no")],
        [t("fields.roles"), roles.length > 0 ? format.list(roles, { type: "conjunction" }) : null]]} />}
  </Panel></div>;
}

/** The latest decision and the earlier ones. Grulla quotes the categories and proposes none. */
function Assessed({ orgId, system, rules, canAssess }: { orgId: string; system: AiSystemDetail; rules: AiRules; canAssess: boolean }) {
  const t = useTranslations("aiSystems");
  const [editing, setEditing] = useState<AiSystemDetail | null>(null); // the version the person reads
  const scope = useFormFocus<HTMLDivElement>(editing !== null);
  const [latest, ...earlier] = system.assessments;
  return <div ref={scope}><Panel title={t("assessment")} description={t("assessmentHelp")}
    actions={canAssess && !editing ? <button type="button" className="dashboard-button" data-opens-form onClick={() => setEditing(system)}>{t(latest ? "assessAgain" : "assess")}</button> : null}>
    {editing ? <AssessForm orgId={orgId} system={editing} rules={rules} onDone={() => setEditing(null)} />
      : !latest ? <p className="text-muted">{t(canAssess ? "notAssessed" : "notAssessedAdmin")}</p> : <>
        {system.state === "changed" ? <p className="missing-line">{t("changedSince")}</p> : null}
        {system.state === "stop" && system.use === "in_use" ? <p className="missing-line">{t("stillInUse")}</p> : null}
        <Decision assessment={latest} rules={rules} />
        {earlier.length > 0 ? <details><summary>{t("earlier", { count: earlier.length })}</summary>
          <ol className="update-list">{earlier.map((a) => <li key={a.id}><Decision assessment={a} rules={rules} /></li>)}</ol></details> : null}
      </>}
  </Panel></div>;
}

function Decision({ assessment: a, rules }: { assessment: Assessment; rules: AiRules }) {
  const t = useTranslations("aiSystems");
  const day = useDay();
  const read = useRule();
  const every = AI_GROUPS.flatMap((g) => rules[g]);
  const named = a.categories.map((k) => { const r = ruleOf(every, k); return <li key={k}>{r ? `${read(r).title} (${read(r).cite})` : k}</li>; });
  return <RecordFacts facts={[[t("outcome"), t(`outcomes.${a.outcome}`)], [t("decidedOn"), day(a.decided_on)], [t("nextReview"), a.next_review_on ? day(a.next_review_on) : null],
    [t("categories"), named.length > 0 ? <ul className="dossier-list">{named}</ul> : t("noCategories")], [t("effects"), a.effects], [t("measures"), a.measures], [t("reasons"), a.reasoning]]} />;
}

function AssessForm({ orgId, system, rules, onDone }: { orgId: string; system: AiSystemDetail; rules: AiRules; onDone: () => void }) {
  const t = useTranslations("aiSystems");
  const id = useId();
  const read = useRule();
  const assess = useAssessAiSystem(orgId, system.id);
  const latest = system.assessments[0];
  const [chosen, setChosen] = useState<string[]>(latest?.categories ?? []);
  const [decided, setDecided] = useState(isoToday);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    assess.mutate({ version_id: system.version_id, categories: chosen, effects: text("effects"), measures: text("measures"), outcome: text("outcome") as AiAssessmentInput["outcome"],
      reasoning: text("reasoning"), decided_on: decided, next_review_on: text("next_review_on") || null }, { onSuccess: () => { onDone(); announce(t("assessed")); } });
  }
  return <form onSubmit={submit} className="routine-form">
    {AI_GROUPS.map((group) => <fieldset key={group} className="form-group"><legend>{t(`groups.${group}`)}</legend>
      <div className="criteria-choices routine-form-wide">{rules[group].map((r) => <div key={r.key}>
        <span className="checkbox-row"><input id={`${id}-${r.key}`} type="checkbox" checked={chosen.includes(r.key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.key] : chosen.filter((k) => k !== r.key))} />
          <label htmlFor={`${id}-${r.key}`}>{read(r).title}</label></span>
        <OfficialText rule={r} /></div>)}</div>
      {group === "high_risk" ? <OfficialText rule={rules.high_risk_exception} summary={t("exception")} /> : null}
    </fieldset>)}
    {/* Nothing marked must be somebody's answer, never a form that was not read. */}
    <span className="routine-form-wide checkbox-row"><input id={`${id}-none`} type="checkbox" required={chosen.length === 0} disabled={chosen.length > 0} /><label htmlFor={`${id}-none`}>{t("noneApplies")}</label></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-effects`}>{t("effects")}</label><textarea id={`${id}-effects`} name="effects" rows={4} required maxLength={5000} defaultValue={latest?.effects} aria-describedby={`${id}-effects-help`} />
      <span id={`${id}-effects-help`} className="text-sm text-muted">{t("effectsHelp")}</span></span>
    <div className="routine-form-wide"><OfficialText rule={rules.impact} summary={t("impactContents")} /></div>
    <span className="routine-form-wide"><label htmlFor={`${id}-measures`}>{t("measuresOptional")}</label><textarea id={`${id}-measures`} name="measures" rows={3} maxLength={5000} defaultValue={latest?.measures} /></span>
    <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label><select id={`${id}-outcome`} name="outcome" required defaultValue=""><option value="" disabled>{t("choose")}</option>{AI_OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}</select></span>
    <span><label htmlFor={`${id}-on`}>{t("decidedOn")}</label><input id={`${id}-on`} type="date" required max={isoToday()} value={decided} onChange={(e) => setDecided(e.target.value)} /></span>
    <span><label htmlFor={`${id}-next`}>{t("nextReviewOptional")}</label><input id={`${id}-next`} name="next_review_on" type="date" min={addDays(decided || isoToday(), 1)} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-why`}>{t("reasons")}</label><textarea id={`${id}-why`} name="reasoning" rows={3} required maxLength={2000} /></span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={assess.isPending}>{t("record")}</button><button type="button" className="dashboard-button" onClick={onDone}>{t("cancel")}</button></div>
    {assess.isError ? <ErrorMessage error={assess.error} /> : null}
  </form>;
}

const FIELDS = { name: "name", purpose: "purpose", roles: "roles", supplier_id: "supplier", model: "model", data: "data", personal_data: "personal_data", people: "people", owner: "owner", oversight: "oversight", started_on: "started", ended_on: "ended" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ system }: { system: AiSystemDetail }) {
  const t = useTranslations("aiSystems");
  const format = useFormatter();
  return <ol className="update-list">{system.versions.map((v, i) => {
    const before = system.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => String(v[k]) !== String(before[k])).map((k) => t(`fields.${FIELDS[k]}`)) : [];
    return <li key={v.id}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("recorded")}</span>
    </li>;
  })}</ol>;
}
