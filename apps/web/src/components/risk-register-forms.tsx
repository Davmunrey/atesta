"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { useMembers } from "@/lib/api/hooks";
import type { RiskMethod } from "@/lib/api/risk";
import { CATEGORIES, type RiskAppetite, type RiskCategory, type RiskEvaluationInput, type RiskInput, type RiskSummary, useApproveAppetite, useEvaluateRisk } from "@/lib/api/risk-register";
import { useSuppliers } from "@/lib/api/suppliers";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FormField } from "@atesta/ui/form";
import { ScaleSelect, TREATMENTS, useTerm } from "./risk-forms";
import { isoToday } from "./supplier-form";

/** The level the method's table gives for an impact and a likelihood; null while either is missing. */
export function riskLevel(method: RiskMethod, impact: string, likelihood: string): string | null {
  return method.risk[impact]?.[method.likelihoods.findIndex((l) => l.key === likelihood)] ?? null;
}

/** One form records a risk and edits it; the supplier is chosen only when it is recorded. */
export function RiskForm({ orgId, method, risk, initial, pending, error, submitLabel, onSubmit, cancel }: {
  orgId: string; method: RiskMethod; risk?: RiskSummary; initial?: { title: string; supplier_id: string }; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: RiskInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("risks");
  const english = useLocale() === "en";
  const members = useMembers(orgId);
  const suppliers = useSuppliers(orgId);
  const id = useId();
  const [controls, setControls] = useState<string[]>(risk?.control_keys ?? []);
  const owner = risk?.owner_user_id ?? "";
  const people = members.data ?? [];
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    onSubmit({ title: text("title"), description: text("description"), category: text("category") as RiskCategory,
      owner_user_id: text("owner") || null, supplier_id: data.has("supplier") ? text("supplier") || null : initial?.supplier_id ?? null, control_keys: controls });
  }
  return <form onSubmit={submit} className="form-grid" aria-label={submitLabel}>
    <FormField id={`${id}-title`} label={t("name")} hint={t("nameHelp")} wide><input id={`${id}-title`} name="title" className="field" required maxLength={200} defaultValue={risk?.title ?? initial?.title} aria-describedby={`${id}-title-hint`} /></FormField>
    <FormField id={`${id}-description`} label={t("description")} hint={t("descriptionHelp")} wide><textarea id={`${id}-description`} name="description" className="field" maxLength={2000} defaultValue={risk?.description} aria-describedby={`${id}-description-hint`} /></FormField>
    <FormField id={`${id}-category`} label={t("category")}><select id={`${id}-category`} name="category" className="field" required defaultValue={risk?.category ?? ""}>
      <option value="" disabled>{t("choose")}</option>{CATEGORIES.map((c) => <option key={c} value={c}>{t(`categories.${c}`)}</option>)}</select></FormField>
    <FormField id={`${id}-owner`} label={t("owner")}><select key={members.isSuccess ? "loaded" : "loading"} id={`${id}-owner`} name="owner" className="field" defaultValue={owner}>
      <option value="">{t("noOwner")}</option>
      {owner && !people.some((m) => m.user_id === owner) ? <option value={owner}>{t(members.isSuccess ? "formerMember" : "assigned")}</option> : null}
      {people.filter((m) => isContributor(m.role) || m.user_id === owner).map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}</select></FormField>
    {!risk && suppliers.data?.length ? <FormField id={`${id}-supplier`} label={t("supplierOptional")} hint={t("supplierHelp")}><select id={`${id}-supplier`} name="supplier" className="field" defaultValue={initial?.supplier_id ?? ""} aria-describedby={`${id}-supplier-hint`}>
      <option value="">{t("noSupplier")}</option>{suppliers.data.filter((s) => !s.ended_on).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></FormField> : null}
    {method.controls.length > 0 ? <details className="form-wide"><summary>{t("controlsChosen", { count: controls.length })}</summary>
      <div className="risk-choices">{method.controls.map((c) => <label key={c.key} className="checkbox-row"><input type="checkbox" checked={controls.includes(c.key)}
        onChange={(e) => setControls(e.target.checked ? [...controls, c.key] : controls.filter((k) => k !== c.key))} />{english ? c.title_en : c.title_es}</label>)}</div></details> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}

type Judgement = { impact: string; likelihood: string };

/** Impact and likelihood, twice: before the controls and after them. A person chooses; the method's
 *  table only gives the level (ADR-005), and nothing is preselected. */
export function EvaluationForm({ orgId, risk, method, limit, admin, onDone }: {
  orgId: string; risk: RiskSummary; method: RiskMethod; limit: string | null; admin: boolean; onDone: () => void;
}) {
  const t = useTranslations("risks.evaluation");
  const term = useTerm();
  const save = useEvaluateRisk(orgId, risk.id);
  const id = useId();
  const [before, setBefore] = useState<Judgement>({ impact: "", likelihood: "" });
  const [after, setAfter] = useState<Judgement>({ impact: "", likelihood: "" });
  const [treatment, setTreatment] = useState("");
  const [on, setOn] = useState(isoToday);
  const order = method.risks.map((r) => r.key);
  const residual = riskLevel(method, after.impact, after.likelihood);
  const above = residual !== null && limit !== null && order.indexOf(residual) > order.indexOf(limit);
  const upTo = (scale: RiskMethod["levels"], key: string) => key ? scale.slice(0, scale.findIndex((s) => s.key === key) + 1) : scale;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    save.mutate({ ...before, residual_impact: after.impact, residual_likelihood: after.likelihood, treatment: treatment as RiskEvaluationInput["treatment"], rationale: text("rationale"),
      accepted_by: treatment === "accept" ? text("accepted_by") : null, limit, evaluated_on: on, review_on: text("review_on") }, { onSuccess: onDone });
  }
  const judge = (legend: string, help: string, value: Judgement, set: (v: Judgement) => void, name: string, cap?: Judgement) => <fieldset aria-describedby={`${id}-${name}-help`}>
    <legend>{legend}</legend><p id={`${id}-${name}-help`} className="form-hint">{help}</p>
    <div className="risk-dimensions">
      <FormField id={`${id}-${name}-impact`} label={t("impact")}><ScaleSelect id={`${id}-${name}-impact`} scale={upTo(method.levels, cap?.impact ?? "")} value={value.impact} onChange={(impact) => set({ ...value, impact })} empty={t("choose")} required /></FormField>
      <FormField id={`${id}-${name}-likelihood`} label={t("likelihood")}><ScaleSelect id={`${id}-${name}-likelihood`} scale={upTo(method.likelihoods, cap?.likelihood ?? "")} value={value.likelihood} onChange={(likelihood) => set({ ...value, likelihood })} empty={t("choose")} required /></FormField>
      <p className="risk-result" role="status"><span className="form-hint">{t("level")}</span><strong>{term(method.risks, riskLevel(method, value.impact, value.likelihood))}</strong></p>
    </div>
  </fieldset>;
  return <form onSubmit={submit} className="form-grid risk-form" aria-label={t("title")}>
    {judge(t("before"), t("beforeHelp"), before, (v) => { setBefore(v); setAfter({ impact: "", likelihood: "" }); }, "before")}
    {judge(t("after"), t("afterHelp"), after, setAfter, "after", before)}
    {above ? <p className="form-wide text-sm" role="status">{t("aboveLimit", { limit: term(method.risks, limit) })}</p> : null}
    <FormField id={`${id}-treatment`} label={t("treatment")} hint={admin ? undefined : t("acceptAdmin")}><select id={`${id}-treatment`} className="field" required value={treatment} aria-describedby={admin ? undefined : `${id}-treatment-hint`} onChange={(e) => setTreatment(e.target.value)}>
      <option value="" disabled>{t("choose")}</option>{TREATMENTS.filter((k) => admin || k !== "accept").map((k) => <option key={k} value={k}>{t(`treatments.${k}`)}</option>)}</select></FormField>
    {treatment === "accept" ? <FormField id={`${id}-who`} label={t("acceptedBy")} hint={t("acceptedByHelp")}><input id={`${id}-who`} name="accepted_by" className="field" required maxLength={200} aria-describedby={`${id}-who-hint`} /></FormField> : null}
    <FormField id={`${id}-why`} label={t(treatment === "accept" && above ? "rationaleRequired" : "rationale")} wide><textarea id={`${id}-why`} name="rationale" className="field" maxLength={2000} required={treatment === "accept" && above} /></FormField>
    <FormField id={`${id}-on`} label={t("evaluatedOn")}><input id={`${id}-on`} type="date" className="field" required max={isoToday()} value={on} onChange={(e) => setOn(e.target.value)} /></FormField>
    <FormField id={`${id}-review`} label={t("reviewOn")} hint={t("reviewHelp")}><input id={`${id}-review`} name="review_on" type="date" className="field" required min={nextDay(on)} max={yearAfter(on)} aria-describedby={`${id}-review-hint`} /></FormField>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={onDone}>{t("cancel")}</button></div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}

function nextDay(iso: string): string | undefined {
  if (!iso) return undefined;
  const day = new Date(`${iso}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + 1);
  return day.toISOString().slice(0, 10);
}

/** Twelve months later, on the same day or the last one of its month, as the API counts them. */
function yearAfter(iso: string): string | undefined {
  if (!iso) return undefined;
  const [year, month, day] = iso.split("-");
  return `${Number(year) + 1}-${month}-${month === "02" && day === "29" ? "28" : day}`;
}

/** The highest level management accepts in each category, and who approved it. */
export function AppetiteForm({ orgId, method, current, onDone }: { orgId: string; method: RiskMethod; current: RiskAppetite | null; onDone: () => void }) {
  const t = useTranslations("risks.appetite");
  const r = useTranslations("risks");
  const save = useApproveAppetite(orgId);
  const id = useId();
  const [limits, setLimits] = useState<Record<string, string>>(current?.limits ?? {});
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    save.mutate({ limits: Object.fromEntries(Object.entries(limits).filter(([, level]) => level)), statement: text("statement"), approver_name: text("approver"), approved_on: text("approved_on") }, { onSuccess: onDone });
  }
  return <form onSubmit={submit} className="form-grid risk-form" aria-label={t("title")}>
    <fieldset aria-describedby={`${id}-help`}><legend>{t("limits")}</legend><p id={`${id}-help`} className="form-hint">{t("limitsHelp")}</p>
      <div className="risk-dimensions">{CATEGORIES.map((c) => <FormField key={c} id={`${id}-${c}`} label={r(`categories.${c}`)}>
        <ScaleSelect id={`${id}-${c}`} scale={method.risks} value={limits[c] ?? ""} onChange={(level) => setLimits({ ...limits, [c]: level })} empty={t("none")} /></FormField>)}</div></fieldset>
    <FormField id={`${id}-statement`} label={t("statement")} hint={t("statementHelp")} wide><textarea id={`${id}-statement`} name="statement" className="field" maxLength={2000} defaultValue={current?.statement} aria-describedby={`${id}-statement-hint`} /></FormField>
    <FormField id={`${id}-approver`} label={t("approver")} hint={t("approverHelp")}><input id={`${id}-approver`} name="approver" className="field" required maxLength={200} aria-describedby={`${id}-approver-hint`} /></FormField>
    <FormField id={`${id}-on`} label={t("approvedOn")}><input id={`${id}-on`} name="approved_on" type="date" className="field" required max={isoToday()} defaultValue={isoToday()} /></FormField>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={onDone}>{r("cancel")}</button></div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}
