"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import type { Asset, AssetInput } from "@/lib/api/assets";
import { useRiskMethod } from "@/lib/api/risk";
import { ErrorMessage } from "@atesta/ui/error-message";
import { isoToday } from "@/lib/today";
import { useTerm } from "./risk-forms";

export const ASSET_CRITICALITIES = ["low", "important", "critical"] as const satisfies readonly Asset["criticality"][];

/** One form records an asset and changes it; the end date exists only once there is an asset. */
export function AssetForm({ orgId, asset, pending, error, submitLabel, onSubmit, cancel }: {
  orgId: string; asset?: Asset; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: AssetInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("assets");
  const id = useId();
  const term = useTerm();
  const types = useRiskMethod(orgId).data?.asset_types ?? [];
  const [type, setType] = useState(asset?.asset_type ?? ""); // the types may answer after the form opens
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    onSubmit({ name: text("name"), asset_type: type, description: text("description"), owner: text("owner"), location: text("location"),
      criticality: (text("criticality") || null) as AssetInput["criticality"], ended_on: text("ended_on") || null });
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={asset?.name} /></span>
    <span><label htmlFor={`${id}-type`}>{t("type")}</label>
      <select id={`${id}-type`} required value={type} onChange={(e) => setType(e.target.value)}>
        <option value="" disabled>{t("choose")}</option>
        {type && !types.some((s) => s.key === type) ? <option value={type}>{type}</option> : null}
        {types.map((s) => <option key={s.key} value={s.key}>{term(types, s.key)}</option>)}
      </select></span>
    <span><label htmlFor={`${id}-owner`}>{t("ownerField")}</label><input id={`${id}-owner`} name="owner" maxLength={200} defaultValue={asset?.owner} aria-describedby={`${id}-owner-help`} />
      <span id={`${id}-owner-help`} className="text-sm text-muted">{t("ownerHelp")}</span></span>
    <span><label htmlFor={`${id}-location`}>{t("locationField")}</label><input id={`${id}-location`} name="location" maxLength={200} defaultValue={asset?.location} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-criticality`}>{t("criticality")}</label>
      <select id={`${id}-criticality`} name="criticality" defaultValue={asset?.criticality ?? ""}>
        <option value="">{t("undecided")}</option>
        {ASSET_CRITICALITIES.map((c) => <option key={c} value={c}>{t(`criticalityHelp.${c}`)}</option>)}
      </select></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-description`}>{t("descriptionField")}</label><textarea id={`${id}-description`} name="description" rows={3} maxLength={1000} defaultValue={asset?.description} /></span>
    {asset ? <span className="routine-form-wide"><label htmlFor={`${id}-ended`}>{t("endedOn")}</label>
      <input id={`${id}-ended`} name="ended_on" type="date" max={isoToday()} defaultValue={asset.ended_on ?? ""} aria-describedby={`${id}-ended-help`} />
      <span id={`${id}-ended-help`} className="text-sm text-muted">{t("endedHelp")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
