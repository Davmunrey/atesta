"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import type { AiRules, AiSystem, AiSystemInput } from "@/lib/api/ai-systems";
import { useSuppliers } from "@/lib/api/suppliers";
import { isoToday } from "@/lib/today";
import { ErrorMessage } from "@atesta/ui/error-message";
import { OfficialText, useRule } from "./privacy-rules";

/** One form records an AI system and changes it; the end date exists only once there is a system. */
export function AiSystemForm({ orgId, system, rules, pending, error, submitLabel, onSubmit, cancel }: {
  orgId: string; system?: AiSystem; rules: AiRules; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: AiSystemInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("aiSystems");
  const id = useId();
  const read = useRule();
  const suppliers = useSuppliers(orgId);
  const [supplier, setSupplier] = useState(system?.supplier_id ?? ""); // the suppliers may answer after the form opens
  const choices = (suppliers.data ?? []).filter((s) => !s.ended_on || s.id === system?.supplier_id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const personal = text("personal_data");
    onSubmit({ name: text("name"), purpose: text("purpose"), roles: data.getAll("roles").map(String), supplier_id: supplier || null, model: text("model"), data: text("data"),
      personal_data: personal === "" ? null : personal === "yes", people: text("people"), owner: text("owner"), oversight: text("oversight"),
      started_on: text("started_on") || null, ended_on: text("ended_on") || null });
  }
  const line = (name: "model" | "owner", help = false) => <span><label htmlFor={`${id}-${name}`}>{t(`fields.${name}Optional`)}</label>
    <input id={`${id}-${name}`} name={name} maxLength={200} defaultValue={system?.[name]} aria-describedby={help ? `${id}-${name}-help` : undefined} />
    {help ? <span id={`${id}-${name}-help`} className="text-sm text-muted">{t(`help.${name}`)}</span> : null}</span>;
  const area = (name: "data" | "people" | "oversight", max: number) => <span className="routine-form-wide"><label htmlFor={`${id}-${name}`}>{t(`fields.${name}Optional`)}</label>
    <textarea id={`${id}-${name}`} name={name} rows={2} maxLength={max} defaultValue={system?.[name]} aria-describedby={`${id}-${name}-help`} />
    <span id={`${id}-${name}-help`} className="text-sm text-muted">{t(`help.${name}`)}</span></span>;
  return <form onSubmit={submit} className="routine-form">
    <span className="routine-form-wide"><label htmlFor={`${id}-name`}>{t("fields.name")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={system?.name} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-purpose`}>{t("fields.purpose")}</label><textarea id={`${id}-purpose`} name="purpose" rows={3} required maxLength={2000} defaultValue={system?.purpose} aria-describedby={`${id}-purpose-help`} />
      <span id={`${id}-purpose-help`} className="text-sm text-muted">{t("help.purpose")}</span></span>
    <span><label htmlFor={`${id}-supplier`}>{t("fields.supplierOptional")}</label>
      <select id={`${id}-supplier`} value={supplier} onChange={(e) => setSupplier(e.target.value)}>
        <option value="">{t("noSupplier")}</option>
        {choices.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      </select></span>
    {line("model")}
    {line("owner", true)}
    <span><label htmlFor={`${id}-started`}>{t("fields.startedOptional")}</label><input id={`${id}-started`} name="started_on" type="date" max={isoToday()} defaultValue={system?.started_on ?? ""} aria-describedby={`${id}-started-help`} />
      <span id={`${id}-started-help`} className="text-sm text-muted">{t("help.started")}</span></span>
    {area("people", 1000)}
    {area("oversight", 1000)}
    {area("data", 2000)}
    <span><label htmlFor={`${id}-personal`}>{t("fields.personal_data")}</label>
      <select id={`${id}-personal`} name="personal_data" defaultValue={system?.personal_data == null ? "" : system.personal_data ? "yes" : "no"}>
        <option value="">{t("personal.unknown")}</option><option value="yes">{t("personal.yes")}</option><option value="no">{t("personal.no")}</option>
      </select></span>
    <fieldset className="routine-form-wide"><legend>{t("fields.rolesOptional")}</legend>
      <div className="criteria-choices">{rules.roles.map((r) => <div key={r.key}>
        <span className="checkbox-row"><input id={`${id}-${r.key}`} type="checkbox" name="roles" value={r.key} defaultChecked={system?.roles.includes(r.key)} /><label htmlFor={`${id}-${r.key}`}>{read(r).title}</label></span>
        <OfficialText rule={r} /></div>)}</div>
    </fieldset>
    {system ? <span className="routine-form-wide"><label htmlFor={`${id}-ended`}>{t("fields.endedOptional")}</label>
      <input id={`${id}-ended`} name="ended_on" type="date" max={isoToday()} defaultValue={system.ended_on ?? ""} aria-describedby={`${id}-ended-help`} />
      <span id={`${id}-ended-help`} className="text-sm text-muted">{t("help.ended")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
