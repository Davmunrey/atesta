"use client";

import Link from "next/link";
import { useFormatter, useNow, useTranslations } from "next-intl";
import { type FormEvent, useId, useRef, useState } from "react";
import { type Readiness, useSetGoal } from "@/lib/api/register-hooks";
import { orgAudit } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { isoToday } from "@/lib/today";

const DAY = 86_400_000;

/** Days from today to the audit, and how many open measures a week that takes. A division of
 *  recorded counts, never a forecast (home-goals spec, ADR-005). */
export function auditPace(open: number, auditOn: string, today: string): { days: number; perWeek: number } {
  const days = Math.round((Date.parse(`${auditOn}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / DAY);
  return { days, perWeek: Math.ceil(open / Math.max(days / 7, 1)) };
}

/** The audit's date on the lead framework: how long is left and the pace it takes. One that an external audit sets is
 *  changed there, where its preparation is (external-audits spec). */
export function AuditDate({ r, orgId, canEdit }: { r: Readiness; orgId: string; canEdit: boolean }) {
  const t = useTranslations("cockpit.audit");
  const format = useFormatter();
  const today = isoToday(useNow());
  const save = useSetGoal(orgId);
  const id = useId();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(r.audit_on ?? "");
  const button = useRef<HTMLButtonElement>(null);
  const close = () => { setEditing(false); requestAnimationFrame(() => button.current?.focus()); };
  if (editing) return <form className="audit-date register-form" onSubmit={(e: FormEvent) => {
    e.preventDefault();
    save.mutate({ frameworkKey: r.key, body: { followed: true, audit_on: value || null } }, { onSuccess: close });
  }}>
    <label htmlFor={id}>{t("label")}</label>
    <input id={id} type="date" min={today} value={value} autoFocus onChange={(e) => setValue(e.target.value)} />
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
  if (!r.audit_on) return canEdit ? <p className="audit-date"><button ref={button} type="button" className="text-link text-sm action-link" onClick={() => setEditing(true)}>{t("set")}</button></p> : null;
  const open = r.total - r.to_confirm - r.implemented - r.not_applicable;
  const { days, perWeek } = auditPace(open, r.audit_on, today);
  const date = format.dateTime(new Date(`${r.audit_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" });
  return <div className="audit-date">
    <p><strong>{days < 0 ? t("past", { date }) : t("left", { date, days })}</strong>
      {r.audit_id ? <> <Link className="text-link text-sm action-link" href={orgAudit(orgId, r.audit_id)}>{t(canEdit ? "prepare" : "see")}</Link></>
        : canEdit ? <> <button ref={button} type="button" className="text-link text-sm action-link" onClick={() => { setValue(r.audit_on ?? ""); setEditing(true); }}>{t("change")}</button></> : null}</p>
    <p className="text-sm text-muted">{open === 0 ? t("none") : days < 0 ? t("open", { count: open }) : t("pace", { count: open, perWeek })}</p>
  </div>;
}
