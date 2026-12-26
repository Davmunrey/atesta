"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import type { ObjectiveInput, ObjectiveSummary } from "@/lib/api/governance";
import { useMembers, useOverview } from "@/lib/api/hooks";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";

const SOURCES = ["manual", "implemented", "assessed"] as const;
const PERCENT = "%";

/** One form sets an objective and changes it (governance spec). An indicator Grulla reads needs only
 *  its framework: the unit is a share, and nobody has to measure it. */
export function ObjectiveForm({ orgId, objective: o, pending, error, submitLabel, onSubmit, cancel }: {
  orgId: string; objective?: ObjectiveSummary; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: ObjectiveInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("governance.objectives");
  const id = useId();
  const overview = useOverview(orgId);
  const members = useMembers(orgId);
  const frameworks = overview.data?.frameworks ?? [];
  const people = members.data ?? [];
  const owner = o?.owner_user_id ?? "";
  const [source, setSource] = useState<ObjectiveInput["source"]>(o?.source ?? "manual");
  const automatic = source !== "manual";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const key = text("framework_key");
    const kept = o !== undefined && o.source === source && o.framework_key === key; // its wording is the author's
    const name = frameworks.find((f) => f.key === key)?.name ?? key;
    onSubmit({
      title: text("title"), target: Number(text("target")), due_on: text("due_on"), owner_user_id: text("owner") || null, source,
      ...(automatic
        ? { indicator: kept ? o.indicator : t(`read.${source as "implemented"}`, { framework: name }), unit: PERCENT, direction: "at_least", framework_key: key, check_months: null }
        : { indicator: text("indicator"), unit: text("unit"), direction: text("direction") as ObjectiveInput["direction"], framework_key: null, check_months: Number(text("check_months")) || null }),
    });
  }
  return <form onSubmit={submit} className="routine-form">
    <span className="routine-form-wide"><label htmlFor={`${id}-title`}>{t("name")}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={o?.title} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-source`}>{t("source")}</label>
      <select id={`${id}-source`} value={source} onChange={(e) => setSource(e.target.value as ObjectiveInput["source"])} aria-describedby={`${id}-source-help`}>
        {SOURCES.map((s) => <option key={s} value={s}>{t(`sources.${s}`)}</option>)}</select>
      <span id={`${id}-source-help`} className="text-sm text-muted">{t(automatic ? "automaticHelp" : "manualHelp")}</span></span>
    {automatic ? <span className="routine-form-wide"><label htmlFor={`${id}-framework`}>{t("framework")}</label>
      <select key={overview.isPending ? "loading" : "loaded"} id={`${id}-framework`} name="framework_key" required defaultValue={o?.framework_key ?? ""}><option value="" disabled>{t("choose")}</option>
        {o?.framework_key && !frameworks.some((f) => f.key === o.framework_key) ? <option value={o.framework_key}>{o.framework_key}</option> : null}
        {frameworks.map((f) => <option key={f.key} value={f.key}>{f.name}</option>)}</select></span>
      : <>
        <span className="routine-form-wide"><label htmlFor={`${id}-indicator`}>{t("indicator")}</label>
          <input id={`${id}-indicator`} name="indicator" required maxLength={300} defaultValue={o?.source === "manual" ? o.indicator : ""} aria-describedby={`${id}-indicator-help`} />
          <span id={`${id}-indicator-help`} className="text-sm text-muted">{t("indicatorHelp")}</span></span>
        <span><label htmlFor={`${id}-direction`}>{t("direction")}</label>
          <select id={`${id}-direction`} name="direction" defaultValue={o?.direction ?? "at_least"}><option value="at_least">{t("directions.at_least")}</option><option value="at_most">{t("directions.at_most")}</option></select></span>
      </>}
    <span><label htmlFor={`${id}-target`}>{t(automatic ? "targetShare" : "target")}</label>
      <input id={`${id}-target`} name="target" type="number" inputMode="decimal" step="0.01" required min={automatic ? 0 : undefined} max={automatic ? 100 : undefined} defaultValue={o?.target} /></span>
    {automatic ? null : <span><label htmlFor={`${id}-unit`}>{t("unit")}</label><input id={`${id}-unit`} name="unit" required maxLength={30} defaultValue={o?.unit ?? PERCENT} /></span>}
    <span><label htmlFor={`${id}-due`}>{t("dueOn")}</label><input id={`${id}-due`} name="due_on" type="date" required defaultValue={o?.due_on} /></span>
    <span><label htmlFor={`${id}-owner`}>{t("owner")}</label>
      <select key={members.isSuccess ? "loaded" : "loading"} id={`${id}-owner`} name="owner" defaultValue={owner}><option value="">{t("noOwner")}</option>
        {owner && !people.some((m) => m.user_id === owner) ? <option value={owner}>{t(members.isSuccess ? "formerMember" : "assigned")}</option> : null}
        {people.filter((m) => isContributor(m.role) || m.user_id === owner).map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}</select></span>
    {automatic ? null : <span><label htmlFor={`${id}-check`}>{t("check")}</label>
      <select id={`${id}-check`} name="check_months" defaultValue={o?.check_months ?? ""}><option value="">{t("noCheck")}</option>
        {[1, 3, 6, 12].concat(o?.check_months ?? []).filter((n, i, all) => all.indexOf(n) === i).sort((a, b) => a - b).map((n) => <option key={n} value={n}>{t("every", { count: n })}</option>)}</select></span>}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending || (automatic && overview.isPending)}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
