"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { type AuditFinding, useCheckFinding, useRecordCause } from "@/lib/api/audits";
import { isoToday } from "@/lib/today";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useDay } from "./record-facts";

type Props = { finding: AuditFinding; auditId: string; orgId: string; close: () => void };

/** The causes given and the checks made (external-audits spec), latest first: none replaces the record of another. */
export function Followups({ finding: f }: { finding: AuditFinding }) {
  const t = useTranslations("routines.audits");
  const day = useDay();
  if (f.followups.length === 0) return null;
  return <ul className="finding-followups">{f.followups.map((x) => <li key={x.recorded_at}>
    <strong>{t(x.kind === "cause" ? "causeOn" : x.worked ? "workedOn" : "failedOn", { date: day(isoToday(new Date(x.recorded_at))) })}</strong>
    <p className="typed-lines">{x.note}</p>
  </li>)}</ul>;
}

export function CauseForm({ finding: f, auditId, orgId, close }: Props) {
  const t = useTranslations("routines.audits");
  const id = useId();
  const save = useRecordCause(orgId, auditId, f.id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    save.mutate({ cause: String(new FormData(e.currentTarget).get("cause") ?? "") }, { onSuccess: close });
  }
  return <form onSubmit={submit} className="register-form" aria-label={`${t("cause")} ${t("which", { title: f.title })}`}>
    <label htmlFor={id}>{t("cause")}</label>
    <textarea id={id} name="cause" rows={3} required autoFocus maxLength={2000} defaultValue={f.followups.find((x) => x.kind === "cause")?.note} aria-describedby={`${id}-help`} />
    <span id={`${id}-help`} className="text-sm text-muted">{t("causeHelp")}</span>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("causeSave")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}

/** A person says whether the correction worked and what they looked at; Grulla never decides it (ADR-005). */
export function CheckForm({ finding: f, auditId, orgId, close }: Props) {
  const t = useTranslations("routines.audits");
  const id = useId();
  const save = useCheckFinding(orgId, auditId, f.id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    save.mutate({ worked: data.get("worked") === "yes", note: String(data.get("note") ?? "") }, { onSuccess: close });
  }
  return <form onSubmit={submit} className="register-form" aria-label={`${t("check")} ${t("which", { title: f.title })}`}>
    <fieldset><legend>{t("checkQuestion")}</legend>
      {(["yes", "no"] as const).map((v) => <span key={v} className="checkbox-row"><input id={`${id}-${v}`} type="radio" name="worked" value={v} required />
        <label htmlFor={`${id}-${v}`}>{t(v === "yes" ? "checkYes" : "checkNo")}</label></span>)}
    </fieldset>
    <label htmlFor={`${id}-note`}>{t("checkNote")}</label>
    <textarea id={`${id}-note`} name="note" rows={3} required maxLength={2000} />
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("checkSave")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}
