"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type Activity, ACTIVITY_ROLES, type ActivityInput, type PrivacyRules } from "@/lib/api/privacy";
import type { SupplierSummary } from "@/lib/api/suppliers";
import { ErrorMessage } from "@atesta/ui/error-message";
import { RuleSelect } from "./privacy-rules";
import { isoToday } from "./supplier-form";

/** One form records a processing activity and edits it (privacy-register spec, issue 608). What a role
 *  does not need is not asked: a processor has no legal basis of its own to record. */
export function ActivityForm({ activity: a, rules, suppliers, pending, error, submitLabel, onSubmit, cancel }: {
  activity?: Activity; rules: PrivacyRules; suppliers: SupplierSummary[]; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: ActivityInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("privacy.activity");
  const id = useId();
  const [role, setRole] = useState<ActivityInput["role"]>(a?.role ?? "controller");
  const [special, setSpecial] = useState(a?.special_data ?? false);
  const [transfers, setTransfers] = useState(a?.transfers ?? "");
  const controls = role !== "processor";
  const choices = suppliers.filter((s) => !s.ended_on || a?.supplier_ids.includes(s.id));
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    onSubmit({
      name: text("name"), role, others: role === "controller" ? "" : text("others"), purpose: text("purpose"), people: text("people"), data: text("data"),
      special_data: special, criminal_data: data.get("criminal_data") === "on", legal_basis: text("legal_basis") || null, basis_detail: text("basis_detail"),
      special_basis: special ? text("special_basis") || null : null, recipients: text("recipients"), transfers, safeguard: transfers.trim() ? text("safeguard") || null : null,
      retention: text("retention"), security: text("security"), supplier_ids: data.getAll("supplier_ids").map(String), ended_on: text("ended_on") || null,
    });
  }
  const area = (name: "purpose" | "people" | "data" | "basis_detail" | "recipients" | "retention" | "security", max: number, required = false) =>
    <span className="routine-form-wide"><label htmlFor={`${id}-${name}`}>{t(required ? name : `${name}Optional`)}</label>
      <textarea id={`${id}-${name}`} name={name} rows={2} required={required} maxLength={max} defaultValue={a?.[name]} aria-describedby={`${id}-${name}-help`} />
      <span id={`${id}-${name}-help`} className="text-sm text-muted">{t(`${name}Help`)}</span></span>;
  return <form onSubmit={submit} className="routine-form">
    <fieldset className="form-group"><legend>{t("groupWhat")}</legend>
      <span className="routine-form-wide"><label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={a?.name} aria-describedby={`${id}-name-help`} />
        <span id={`${id}-name-help`} className="text-sm text-muted">{t("nameHelp")}</span></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-role`}>{t("role")}</label>
        <select id={`${id}-role`} value={role} onChange={(e) => setRole(e.target.value as ActivityInput["role"])}>
          {ACTIVITY_ROLES.map((r) => <option key={r} value={r}>{t(`roleHelp.${r}`)}</option>)}
        </select></span>
      {role === "controller" ? null : <span className="routine-form-wide"><label htmlFor={`${id}-others`}>{t(role === "joint" ? "othersJoint" : "othersProcessor")}</label>
        <input id={`${id}-others`} name="others" required maxLength={1000} defaultValue={a?.others} /></span>}
      {area("purpose", 2000, true)}
    </fieldset>
    <fieldset className="form-group"><legend>{t("groupData")}</legend>
      {area("people", 1000, controls)}
      {area("data", 2000, controls)}
      <span className="routine-form-wide checkbox-row"><input id={`${id}-special`} type="checkbox" checked={special} onChange={(e) => setSpecial(e.target.checked)} aria-describedby={`${id}-special-help`} />
        <label htmlFor={`${id}-special`}>{t("special_data")}</label><span id={`${id}-special-help`} className="text-sm text-muted">{t("specialHelp")}</span></span>
      <span className="routine-form-wide checkbox-row"><input id={`${id}-criminal`} name="criminal_data" type="checkbox" defaultChecked={a?.criminal_data} /><label htmlFor={`${id}-criminal`}>{t("criminal_data")}</label></span>
    </fieldset>
    <fieldset className="form-group"><legend>{t("groupBasis")}</legend>
      <RuleSelect label={t(controls ? "legal_basis" : "legal_basisOptional")} name="legal_basis" rules={rules.legal_bases} value={a?.legal_basis} required={controls} empty={t(controls ? "choose" : "noneChosen")} key={`basis-${controls}`} />
      {area("basis_detail", 1000)}
      {special ? <RuleSelect label={t("special_basis")} name="special_basis" rules={rules.special_bases} value={a?.special_basis} empty={t("noneChosen")} /> : null}
    </fieldset>
    <fieldset className="form-group"><legend>{t("groupWho")}</legend>
      {area("recipients", 2000)}
      {choices.length > 0 ? <fieldset className="routine-form-wide" aria-describedby={`${id}-suppliers-help`}><legend>{t("supplier_ids")}</legend>
        <p id={`${id}-suppliers-help`} className="text-sm text-muted">{t("suppliersHelp")}</p>
        <div className="supplier-terms">{choices.map((s) => <span key={s.id} className="checkbox-row"><input id={`${id}-${s.id}`} name="supplier_ids" value={s.id} type="checkbox" defaultChecked={a?.supplier_ids.includes(s.id)} />
          <label htmlFor={`${id}-${s.id}`}>{s.name}</label></span>)}</div>
      </fieldset> : <p className="routine-form-wide text-sm text-muted">{t("noSuppliers")}</p>}
      <span className="routine-form-wide"><label htmlFor={`${id}-transfers`}>{t("transfersOptional")}</label>
        <input id={`${id}-transfers`} value={transfers} onChange={(e) => setTransfers(e.target.value)} maxLength={1000} aria-describedby={`${id}-transfers-help`} />
        <span id={`${id}-transfers-help`} className="text-sm text-muted">{t("transfersHelp")}</span></span>
      {transfers.trim() ? <RuleSelect label={t("safeguard")} name="safeguard" rules={rules.safeguards} value={a?.safeguard} empty={t("noneChosen")} /> : null}
    </fieldset>
    <fieldset className="form-group"><legend>{t("groupKeep")}</legend>
      {area("retention", 1000)}
      {area("security", 2000)}
      {a ? <span className="routine-form-wide"><label htmlFor={`${id}-ended`}>{t("ended_onOptional")}</label>
        <input id={`${id}-ended`} name="ended_on" type="date" max={isoToday()} defaultValue={a.ended_on ?? ""} aria-describedby={`${id}-ended-help`} />
        <span id={`${id}-ended-help`} className="text-sm text-muted">{t("endedHelp")}</span></span> : null}
    </fieldset>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
