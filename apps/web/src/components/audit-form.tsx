"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { AUDIT_KINDS, type AuditKind, type AuditNewInput, type AuditSummary } from "@/lib/api/audits";
import { useOverview } from "@/lib/api/hooks";
import { useReadiness } from "@/lib/api/register-hooks";
import { ErrorMessage } from "@atesta/ui/error-message";

/** One form plans an audit and changes it; its type is fixed once planned, and the reason to cancel exists only then. */
export function AuditForm({ orgId, audit, pending, error, submitLabel, onSubmit, cancel }: {
  orgId: string; audit?: AuditSummary; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: AuditNewInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("routines.audits");
  const id = useId();
  const [kind, setKind] = useState<AuditKind>(audit?.kind ?? "internal");
  const overview = useOverview(orgId);
  const readiness = useReadiness(orgId);
  const left = new Set((readiness.data ?? []).filter((r) => !r.followed).map((r) => r.key));
  const named = audit?.frameworks ?? [];
  // Those the organization follows, and any this audit already names (home-goals spec).
  const frameworks = (overview.data?.frameworks ?? []).filter((f) => !left.has(f.key) || named.includes(f.key));
  const lost = named.filter((key) => !frameworks.some((f) => f.key === key)); // kept as they are, never dropped by saving
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    onSubmit({
      kind,
      title: text("title"), scope: text("scope"), criteria: text("criteria"), auditor: text("auditor"), planned_on: text("planned_on"),
      frameworks: [...lost, ...data.getAll("frameworks").map(String)], cancelled_reason: text("cancelled_reason"),
    });
  }
  return <form onSubmit={submit} className="routine-form">
    {audit ? null : <span className="routine-form-wide"><label htmlFor={`${id}-kind`}>{t("type")}</label>
      <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value as AuditKind)}>{AUDIT_KINDS.map((k) => <option key={k} value={k}>{t(`typeHelp.${k}`)}</option>)}</select></span>}
    <span><label htmlFor={`${id}-title`}>{t("name")}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={audit?.title} /></span>
    <span><label htmlFor={`${id}-planned`}>{t("plannedOn")}</label><input id={`${id}-planned`} name="planned_on" type="date" required defaultValue={audit?.planned_on} /></span>
    <span><label htmlFor={`${id}-auditor`}>{t("auditorPlanned")}</label><input id={`${id}-auditor`} name="auditor" maxLength={200} defaultValue={audit?.auditor} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-scope`}>{t("scope")}</label><textarea id={`${id}-scope`} name="scope" rows={2} required maxLength={2000} defaultValue={audit?.scope} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-criteria`}>{t("criteria")}</label>
      <textarea id={`${id}-criteria`} name="criteria" rows={2} required maxLength={2000} defaultValue={audit?.criteria} aria-describedby={`${id}-criteria-help`} />
      <span id={`${id}-criteria-help`} className="text-sm text-muted">{t("criteriaHelp")}</span></span>
    {frameworks.length > 0 ? <fieldset className="routine-form-wide" aria-describedby={`${id}-frameworks-help`}><legend>{t("frameworks")}</legend>
      <p id={`${id}-frameworks-help`} className="text-sm text-muted">{t(kind === "internal" ? "frameworksHelp" : "frameworksExternal")}</p>
      <div className="choice-grid">{frameworks.map((f) => <span key={f.key} className="checkbox-row">
        <input id={`${id}-${f.key}`} name="frameworks" value={f.key} type="checkbox" defaultChecked={named.includes(f.key)} /><label htmlFor={`${id}-${f.key}`}>{f.name}</label></span>)}</div>
    </fieldset> : null}
    {audit ? <span className="routine-form-wide"><label htmlFor={`${id}-cancelled`}>{t("cancelledReason")}</label>
      <input id={`${id}-cancelled`} name="cancelled_reason" maxLength={1000} defaultValue={audit.cancelled_reason} aria-describedby={`${id}-cancelled-help`} />
      <span id={`${id}-cancelled-help`} className="text-sm text-muted">{t("cancelledHelp")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending || overview.isPending}>{submitLabel}</button>{cancel}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}
