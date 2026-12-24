"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type RiskAnalysis, type RiskAsset, type RiskMethod, type RiskTerm, type RiskThreat, type RiskThreatInput, useAcceptRisk, useRecordAsset, useRecordThreat } from "@/lib/api/risk";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FormField } from "@atesta/ui/form";
import { isoToday } from "./supplier-form";

type Levels = Record<string, string>;
type Base = { orgId: string; analysis: RiskAnalysis; method: RiskMethod };
export const TREATMENTS = ["mitigate", "avoid", "share", "finance", "accept"] as const;

/** A method term in the reader's language. */
export function useTerm() {
  const english = useLocale() === "en";
  return (scale: RiskTerm[], key: string | null | undefined) => {
    const term = scale.find((s) => s.key === key);
    return term ? (english ? term.en : term.es) : key ?? "—";
  };
}

export function ScaleSelect({ id, scale, value, onChange, empty, required }: { id: string; scale: RiskTerm[]; value: string; onChange: (v: string) => void; empty: string; required?: boolean }) {
  const term = useTerm();
  return <select id={id} className="field" value={value} required={required} onChange={(e) => onChange(e.target.value)}>
    <option value="">{empty}</option>{scale.map((s) => <option key={s.key} value={s.key}>{term(scale, s.key)}</option>)}</select>;
}

/** One select per dimension; an empty one leaves the dimension out. */
function DimensionFields({ legend, help, dimensions, scale, value, onChange, empty, required }: {
  legend: string; help?: ReactNode; dimensions: RiskTerm[]; scale: RiskTerm[]; value: Levels; onChange: (v: Levels) => void; empty: string; required?: boolean;
}) {
  const id = useId();
  const term = useTerm();
  function set(key: string, level: string) {
    const next = { ...value };
    if (level) next[key] = level; else delete next[key];
    onChange(next);
  }
  return <fieldset aria-describedby={help ? `${id}-help` : undefined}><legend>{legend}</legend>
    {help ? <p id={`${id}-help`} className="form-hint">{help}</p> : null}
    <div className="risk-dimensions">{dimensions.map((d) => <FormField key={d.key} id={`${id}-${d.key}`} label={term(dimensions, d.key)}>
      <ScaleSelect id={`${id}-${d.key}`} scale={scale} value={value[d.key] ?? ""} onChange={(v) => set(d.key, v)} empty={empty} required={required} /></FormField>)}</div>
  </fieldset>;
}

function Actions({ pending, label, onCancel, disabled }: { pending: boolean; label: string; onCancel: () => void; disabled?: boolean }) {
  const t = useTranslations("risk");
  return <div className="form-actions"><button type="submit" className="button-primary" disabled={pending || disabled}>{label}</button>
    <button type="button" className="dashboard-button" onClick={onCancel}>{t("cancel")}</button></div>;
}

export function AssetForm({ orgId, analysis, method, asset, onDone }: Base & { asset?: RiskAsset; onDone: () => void }) {
  const t = useTranslations("risk.asset");
  const save = useRecordAsset(orgId, analysis.id);
  const ids = { name: useId(), type: useId(), owner: useId(), depends: useId() };
  const [revision] = useState(asset?.revision ?? null); // the one the form was opened on
  const [type, setType] = useState(asset?.asset_type ?? "");
  const [values, setValues] = useState<Levels>(asset?.values ?? {});
  const [depends, setDepends] = useState<string[]>(asset?.depends_on ?? []);
  const others = analysis.asset_rows.filter((a) => a.asset_id !== asset?.asset_id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    save.mutate({ asset_id: asset?.asset_id ?? null, revision, name: String(data.get("name") ?? ""), asset_type: type, owner: String(data.get("owner") ?? ""), values, depends_on: depends }, { onSuccess: onDone });
  }
  return <form onSubmit={submit} className="form-grid risk-form" aria-label={asset ? t("editNamed", { name: asset.name }) : t("add")}>
    <FormField id={ids.name} label={t("name")}><input id={ids.name} name="name" className="field" required maxLength={200} defaultValue={asset?.name} /></FormField>
    <FormField id={ids.type} label={t("type")}><ScaleSelect id={ids.type} scale={method.asset_types} value={type} onChange={setType} empty={t("choose")} required /></FormField>
    <FormField id={ids.owner} label={t("owner")} hint={t("ownerHelp")}><input id={ids.owner} name="owner" className="field" maxLength={200} defaultValue={asset?.owner} aria-describedby={`${ids.owner}-hint`} /></FormField>
    <DimensionFields legend={t("values")} help={t("valuesHelp")} dimensions={method.dimensions} scale={method.levels} value={values} onChange={setValues} empty={t("noValue")} />
    {others.length > 0 ? <fieldset aria-describedby={`${ids.depends}-help`}><legend>{t("dependsOn")}</legend>
      <p id={`${ids.depends}-help`} className="form-hint">{t("dependsHelp")}</p>
      <div className="risk-choices">{others.map((a) => <label key={a.asset_id} className="checkbox-row"><input type="checkbox" checked={depends.includes(a.asset_id)}
        onChange={(e) => setDepends(e.target.checked ? [...depends, a.asset_id] : depends.filter((d) => d !== a.asset_id))} />{a.name}</label>)}</div>
    </fieldset> : null}
    <Actions pending={save.isPending} label={t("save")} onCancel={onDone} />
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}

type Draft = Omit<RiskThreatInput, "treatment"> & { treatment: string };

function draftOf(threat: RiskThreat | undefined): Draft {
  return {
    asset_id: threat?.asset_id ?? "", revision: threat?.revision ?? null, threat: threat?.threat ?? "", likelihood: threat?.likelihood ?? "", degradation: threat?.degradation ?? {},
    safeguards: threat?.safeguards ?? "", control_keys: threat?.control_keys ?? [], residual_likelihood: threat?.residual_likelihood ?? "",
    residual_degradation: threat?.residual_degradation ?? {}, treatment: threat?.treatment ?? "", action: threat?.action ?? "", responsible: threat?.responsible ?? "", due_on: threat?.due_on ?? "",
  };
}

/** Likelihood and degradation as a person judges them, then again with safeguards. Nothing is preselected (ADR-005). */
export function ThreatForm({ orgId, analysis, method, threat, onDone }: Base & { threat?: RiskThreat; onDone: () => void }) {
  const t = useTranslations("risk.threat");
  const english = useLocale() === "en";
  const save = useRecordThreat(orgId, analysis.id);
  const ids = { asset: useId(), threat: useId(), likelihood: useId(), safeguards: useId(), after: useId(), treatment: useId(), action: useId(), who: useId(), due: useId() };
  const [draft, setDraft] = useState<Draft>(() => draftOf(threat));
  const set = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));
  const type = analysis.asset_rows.find((a) => a.asset_id === draft.asset_id)?.asset_type;
  const taken = new Set(analysis.threat_rows.filter((r) => r.asset_id === draft.asset_id && r !== threat).map((r) => r.threat));
  const free = method.threats.filter((m) => !taken.has(m.code));
  const usual = free.filter((m) => type !== undefined && m.asset_types.includes(type));
  const rest = free.filter((m) => !usual.includes(m));
  const affected = method.dimensions.filter((d) => draft.degradation[d.key]);
  const typical = method.threats.find((m) => m.code === draft.threat)?.dimensions ?? [];
  const after = draft.residual_degradation ?? {};
  const residualStarted = Boolean(draft.residual_likelihood) || affected.some((d) => after[d.key]);
  const options = (list: typeof free) => list.map((m) => <option key={m.code} value={m.code} lang="es">{m.code} · {m.title_es}</option>);
  function submit(e: FormEvent) {
    e.preventDefault();
    const residual = Object.fromEntries(affected.map((d) => [d.key, after[d.key] ?? ""]));
    save.mutate({ ...draft, residual_likelihood: residualStarted ? draft.residual_likelihood || null : null, residual_degradation: residualStarted ? residual : null,
      treatment: (draft.treatment || null) as RiskThreatInput["treatment"], due_on: draft.due_on || null }, { onSuccess: onDone });
  }
  return <form onSubmit={submit} className="form-grid risk-form" aria-label={threat ? t("editNamed", { code: threat.threat }) : t("add")}>
    {threat ? null : <>
      <FormField id={ids.asset} label={t("asset")}><select id={ids.asset} className="field" required value={draft.asset_id} onChange={(e) => set({ asset_id: e.target.value, threat: "" })}>
        <option value="">{t("choose")}</option>{analysis.asset_rows.map((a) => <option key={a.asset_id} value={a.asset_id}>{a.name}</option>)}</select></FormField>
      <FormField id={ids.threat} label={t("threat")} hint={t("threatHelp", { method: method.name })}><select id={ids.threat} className="field" required disabled={!draft.asset_id} value={draft.threat} aria-describedby={`${ids.threat}-hint`} onChange={(e) => set({ threat: e.target.value })}>
        <option value="">{t("choose")}</option>
        {usual.length > 0 ? <optgroup label={t("usual")}>{options(usual)}</optgroup> : null}
        {rest.length > 0 ? <optgroup label={t("others")}>{options(rest)}</optgroup> : null}</select></FormField>
    </>}
    <FormField id={ids.likelihood} label={t("likelihood")}><ScaleSelect id={ids.likelihood} scale={method.likelihoods} value={draft.likelihood} onChange={(likelihood) => set({ likelihood })} empty={t("choose")} required /></FormField>
    <DimensionFields legend={t("degradation")} help={<>{t("degradationHelp")}{typical.length > 0 ? ` ${t("typical", { list: typical.map((k) => { const d = method.dimensions.find((m) => m.key === k); return (english ? d?.en : d?.es) ?? k; }).join(", ") })}` : null}</>}
      dimensions={method.dimensions} scale={method.degradations} value={draft.degradation} onChange={(degradation) => set({ degradation })} empty={t("notAffected")} />
    <FormField id={ids.safeguards} label={t("safeguards")} hint={t("safeguardsHelp")} wide><textarea id={ids.safeguards} className="field" maxLength={2000} value={draft.safeguards} aria-describedby={`${ids.safeguards}-hint`} onChange={(e) => set({ safeguards: e.target.value })} /></FormField>
    {method.controls.length > 0 ? <details className="form-wide"><summary>{t("controls", { count: draft.control_keys?.length ?? 0 })}</summary>
      <div className="risk-choices">{method.controls.map((c) => <label key={c.key} className="checkbox-row"><input type="checkbox" checked={draft.control_keys?.includes(c.key)}
        onChange={(e) => set({ control_keys: e.target.checked ? [...draft.control_keys ?? [], c.key] : draft.control_keys?.filter((k) => k !== c.key) })} />{english ? c.title_en : c.title_es}</label>)}</div></details> : null}
    {affected.length > 0 ? <>
      <FormField id={ids.after} label={t("likelihoodAfter")}><ScaleSelect id={ids.after} scale={method.likelihoods} value={draft.residual_likelihood ?? ""} onChange={(residual_likelihood) => set({ residual_likelihood })} empty={t("notYet")} required={residualStarted} /></FormField>
      <DimensionFields legend={t("degradationAfter")} help={t("afterHelp")} dimensions={affected} scale={method.degradations} value={after} onChange={(residual_degradation) => set({ residual_degradation })} empty={t("notYet")} required={residualStarted} />
    </> : null}
    <FormField id={ids.treatment} label={t("treatment")}><select id={ids.treatment} className="field" value={draft.treatment} onChange={(e) => set({ treatment: e.target.value })}>
      <option value="">{t("notYet")}</option>{TREATMENTS.map((k) => <option key={k} value={k}>{t(`treatments.${k}`)}</option>)}</select></FormField>
    <FormField id={ids.who} label={t("responsible")}><input id={ids.who} className="field" maxLength={200} value={draft.responsible} onChange={(e) => set({ responsible: e.target.value })} /></FormField>
    <FormField id={ids.action} label={t("action")} hint={t("actionHelp")}><input id={ids.action} className="field" maxLength={1000} required={Boolean(draft.treatment) && draft.treatment !== "accept"} value={draft.action} aria-describedby={`${ids.action}-hint`} onChange={(e) => set({ action: e.target.value })} /></FormField>
    <FormField id={ids.due} label={t("due")}><input id={ids.due} type="date" className="field" value={draft.due_on ?? ""} onChange={(e) => set({ due_on: e.target.value })} /></FormField>
    <Actions pending={save.isPending} label={t("save")} onCancel={onDone} disabled={affected.length === 0} />
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}

/** Who accepts the residual risk and when it is looked at again: it locks the analysis. */
export function AcceptanceForm({ orgId, analysis }: { orgId: string; analysis: RiskAnalysis }) {
  const t = useTranslations("risk.acceptance");
  const accept = useAcceptRisk(orgId, analysis.id);
  const ids = { name: useId(), date: useId(), review: useId() };
  const today = isoToday();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    accept.mutate({ version: analysis.version, approver_name: String(data.get("approver") ?? ""), accepted_on: String(data.get("accepted_on") ?? ""), review_on: String(data.get("review_on") ?? "") });
  }
  if (analysis.threats === 0 || analysis.incomplete > 0) return <p>{analysis.threats === 0 ? t("noThreats") : t("blocked", { count: analysis.incomplete })}</p>;
  return <form onSubmit={submit} className="form-grid">
    <FormField id={ids.name} label={t("approver")} hint={t("approverHelp")}><input id={ids.name} name="approver" className="field" required maxLength={200} aria-describedby={`${ids.name}-hint`} /></FormField>
    <FormField id={ids.date} label={t("acceptedOn")}><input id={ids.date} name="accepted_on" type="date" className="field" required max={today} defaultValue={today} /></FormField>
    <FormField id={ids.review} label={t("reviewOn")} hint={t("reviewHelp")}><input id={ids.review} name="review_on" type="date" className="field" required min={today} aria-describedby={`${ids.review}-hint`} /></FormField>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={accept.isPending}>{t("accept")}</button></div>
    {accept.isError ? <ErrorMessage error={accept.error} /> : null}
  </form>;
}
