"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId } from "react";
import { CRITICALITIES, type SupplierInput, type SupplierSummary } from "@/lib/api/suppliers";
import { ErrorMessage } from "@atesta/ui/error-message";

/** Today as the API reads it, in Spain: the UTC day is still yesterday just after midnight. */
export const isoToday = (at = new Date()) => at.toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });

/** One form records a supplier and edits it; the end date exists only once there is a supplier. */
export function SupplierForm({ supplier, initialName, pending, error, submitLabel, onSubmit, cancel }: {
  supplier?: SupplierSummary; initialName?: string; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: SupplierInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("routines.suppliers");
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    onSubmit({
      name: text("name"), service: text("service"), criticality: text("criticality") as SupplierInput["criticality"],
      cloud: data.get("cloud") === "on", personal_data: data.get("personal_data") === "on",
      data_location: text("data_location"), subcontractors: text("subcontractors"), security_contact: text("security_contact"),
      review_months: Number(text("review_months")), ended_on: text("ended_on") || null,
    });
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={supplier?.name ?? initialName} /></span>
    <span><label htmlFor={`${id}-service`}>{t("service")}</label><input id={`${id}-service`} name="service" required maxLength={500} defaultValue={supplier?.service} /></span>
    <span><label htmlFor={`${id}-months`}>{t("reviewMonths")}</label><input id={`${id}-months`} name="review_months" type="number" min={1} max={36} required defaultValue={supplier?.review_months ?? 12} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-criticality`}>{t("criticality")}</label>
      <select id={`${id}-criticality`} name="criticality" required defaultValue={supplier?.criticality ?? ""}>
        <option value="" disabled>{t("choose")}</option>
        {CRITICALITIES.map((c) => <option key={c} value={c}>{t(`criticalityHelp.${c}`)}</option>)}
      </select></span>
    <span className="routine-form-wide checkbox-row"><input id={`${id}-cloud`} name="cloud" type="checkbox" defaultChecked={supplier?.cloud} /><label htmlFor={`${id}-cloud`}>{t("cloud")}</label></span>
    <span className="routine-form-wide checkbox-row"><input id={`${id}-personal`} name="personal_data" type="checkbox" defaultChecked={supplier?.personal_data} /><label htmlFor={`${id}-personal`}>{t("personalData")}</label></span>
    <span><label htmlFor={`${id}-location`}>{t("dataLocation")}</label><input id={`${id}-location`} name="data_location" maxLength={200} defaultValue={supplier?.data_location} /></span>
    <span><label htmlFor={`${id}-contact`}>{t("securityContact")}</label><input id={`${id}-contact`} name="security_contact" maxLength={320} defaultValue={supplier?.security_contact} /></span>
    <span><label htmlFor={`${id}-sub`}>{t("subcontractors")}</label><input id={`${id}-sub`} name="subcontractors" maxLength={1000} defaultValue={supplier?.subcontractors} /></span>
    {supplier ? <span className="routine-form-wide"><label htmlFor={`${id}-ended`}>{t("endedOn")}</label>
      <input id={`${id}-ended`} name="ended_on" type="date" max={isoToday()} defaultValue={supplier.ended_on ?? ""} aria-describedby={`${id}-ended-help`} />
      <span id={`${id}-ended-help`} className="text-sm text-muted">{t("endedHelp")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
