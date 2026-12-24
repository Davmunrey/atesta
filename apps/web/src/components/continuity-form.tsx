"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type ContinuityInput, type ContinuitySummary, IMPACT_TIMES, IMPACTS } from "@/lib/api/continuity";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { DurationField, minutesOf } from "./duration";
import { isoToday } from "./supplier-form";

/** What the API would refuse, said beside the button in the person's words. */
function problemIn(body: ContinuityInput): "impactFalls" | "rtoTooLong" | null {
  const impacts = IMPACT_TIMES.map((k) => IMPACTS.indexOf(body[k]));
  if (impacts.some((v, i) => v < (impacts[i - 1] ?? 0))) return "impactFalls";
  return body.rto_minutes > body.tolerated_minutes ? "rtoTooLong" : null;
}

/** One form records a service and changes it; the end date exists only once there is a service. */
export function ContinuityForm({ service: s, pending, error, submitLabel, onSubmit, cancel }: {
  service?: ContinuitySummary; pending: boolean; error: unknown; submitLabel: string; onSubmit: (body: ContinuityInput) => void; cancel?: ReactNode;
}) {
  const t = useTranslations("routines.continuity");
  const id = useId();
  const [problem, setProblem] = useState<ReturnType<typeof problemIn>>(null);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const impact = (name: (typeof IMPACT_TIMES)[number]) => text(name) as ContinuityInput["impact_4h"];
    const body: ContinuityInput = {
      name: text("name"), purpose: text("purpose"), depends_on: text("depends_on"),
      impact_4h: impact("impact_4h"), impact_1d: impact("impact_1d"), impact_3d: impact("impact_3d"), impact_1w: impact("impact_1w"),
      tolerated_minutes: minutesOf(data, "tolerated") ?? 0, rto_minutes: minutesOf(data, "rto") ?? 0, rpo_minutes: minutesOf(data, "rpo") ?? 0,
      leader: text("leader"), plan: text("plan"), plan_url: text("plan_url") || null,
      review_months: Number(text("review_months")), test_months: Number(text("test_months")), ended_on: text("ended_on") || null,
    };
    const found = problemIn(body);
    setProblem(found);
    if (!found) onSubmit(body);
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-name`}>{t("service")}</label><input id={`${id}-name`} name="name" required maxLength={200} defaultValue={s?.name} /></span>
    <span className="routine-form-rest"><label htmlFor={`${id}-purpose`}>{t("purpose")}</label><input id={`${id}-purpose`} name="purpose" required maxLength={1000} defaultValue={s?.purpose} /></span>
    <fieldset className="routine-form-wide" aria-describedby={`${id}-impact-help`}><legend>{t("impact")}</legend>
      <p id={`${id}-impact-help`} className="text-sm text-muted">{t("impactHelp")}</p>
      <div className="impact-grid">{IMPACT_TIMES.map((k) => <span key={k}><label htmlFor={`${id}-${k}`}>{t(`after.${k}`)}</label>
        <select id={`${id}-${k}`} name={k} required defaultValue={s?.[k] ?? ""}><option value="" disabled>{t("choose")}</option>
          {IMPACTS.map((i) => <option key={i} value={i}>{t(`impacts.${i}`)}</option>)}</select></span>)}</div>
    </fieldset>
    <DurationField name="tolerated" label={t("tolerated")} help={t("toleratedHelp")} minutes={s?.tolerated_minutes} />
    <DurationField name="rto" label={t("rto")} help={t("rtoHelp")} minutes={s?.rto_minutes} />
    <DurationField name="rpo" label={t("rpo")} help={t("rpoHelp")} minutes={s?.rpo_minutes} />
    <span className="routine-form-wide"><label htmlFor={`${id}-depends`}>{t("dependsOn")}</label>
      <textarea id={`${id}-depends`} name="depends_on" rows={2} maxLength={2000} defaultValue={s?.depends_on} aria-describedby={`${id}-depends-help`} />
      <span id={`${id}-depends-help`} className="text-sm text-muted">{t("dependsOnHelp")}</span></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-plan`}>{t("plan")}</label>
      <textarea id={`${id}-plan`} name="plan" rows={4} required maxLength={4000} defaultValue={s?.plan} aria-describedby={`${id}-plan-help`} />
      <span id={`${id}-plan-help`} className="text-sm text-muted">{t("planHelp")}</span></span>
    <span><label htmlFor={`${id}-leader`}>{t("leader")}</label><input id={`${id}-leader`} name="leader" required maxLength={200} defaultValue={s?.leader} /></span>
    <span className="routine-form-rest"><label htmlFor={`${id}-url`}>{t("planUrl")}</label><input id={`${id}-url`} name="plan_url" type="url" pattern="https://.+" maxLength={2000} defaultValue={s?.plan_url ?? ""} /></span>
    <span><label htmlFor={`${id}-review`}>{t("reviewMonths")}</label><input id={`${id}-review`} name="review_months" type="number" min={1} max={36} required defaultValue={s?.review_months ?? 12} /></span>
    <span><label htmlFor={`${id}-test`}>{t("testMonths")}</label><input id={`${id}-test`} name="test_months" type="number" min={1} max={36} required defaultValue={s?.test_months ?? 12} /></span>
    {s ? <span className="routine-form-wide"><label htmlFor={`${id}-ended`}>{t("endedOn")}</label>
      <input id={`${id}-ended`} name="ended_on" type="date" max={isoToday()} defaultValue={s.ended_on ?? ""} aria-describedby={`${id}-ended-help`} />
      <span id={`${id}-ended-help`} className="text-sm text-muted">{t("endedHelp")}</span></span> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>{cancel}</div>
    {problem ? <p role="alert" className="routine-form-wide rounded-md border border-danger px-3 py-2 text-danger"><Icon name="overdue" />{t(problem)}</p> : error ? <ErrorMessage error={error} /> : null}
  </form>;
}
