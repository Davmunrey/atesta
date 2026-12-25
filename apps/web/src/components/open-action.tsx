"use client";

import Link from "next/link";
import type { UseMutationResult } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import type { AuditFinding, AuditFindingActionInput } from "@/lib/api/audits";
import { useOverview } from "@/lib/api/hooks";
import { useRegister } from "@/lib/api/register-hooks";
import { orgFramework } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Loading } from "@atesta/ui/page-frame";
import { PlanFields, planOf } from "./corrective-actions";
import { useFrameworkName } from "./record-facts";
import { isoToday } from "@/lib/today";

/** The corrective action a finding or a decision opened: where it is, and how it stands there. */
export function OpenedAction({ action: x, orgId }: { action: NonNullable<AuditFinding["action"]>; orgId: string }) {
  const t = useTranslations("routines.audits");
  const c = useTranslations("correctiveActions");
  const nameOf = useFrameworkName(orgId);
  const late = x.status === "open" && x.due_on !== null && x.due_on < isoToday();
  return <p className="text-sm">{t.rich("actionIn", { framework: nameOf(x.framework_key), link: (text) => <Link className="text-link underline" href={`${orgFramework(orgId, x.framework_key)}#corrective-actions`}>{text}</Link> })}{" "}
    <Badge state={late ? "actionOverdue" : x.status === "open" ? "actionOpen" : x.status === "done" ? "actionDone" : "actionDropped"}>{c(`status.${late ? "overdue" : x.status}`)}</Badge></p>;
}

/** Turns a finding or a decision, whose title and detail become the action, into work: only where, who and by when are asked. */
export function OpenAction({ title, prefer = [], orgId, open, close }: {
  title: string; prefer?: string[]; orgId: string; open: Pick<UseMutationResult<unknown, Error, AuditFindingActionInput>, "mutate" | "isPending" | "error">; close: () => void;
}) {
  const t = useTranslations("routines.audits");
  const id = useId();
  const overview = useOverview(orgId);
  const frameworks = overview.data?.frameworks ?? [];
  const [chosen, setChosen] = useState<string | null>(null);
  const framework = chosen ?? frameworks.find((f) => prefer.includes(f.key))?.key ?? "";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    open.mutate({ framework_key: framework, requirement_code: String(new FormData(form).get("code") ?? "") || null, ...planOf(form) }, { onSuccess: close });
  }
  if (overview.isPending) return <Loading label={t("loading")} />;
  return <form onSubmit={submit} className="register-form" aria-label={`${t("openAction")} ${t("which", { title })}`}>
    <label htmlFor={`${id}-framework`}>{t("actionFramework")}</label>
    <select id={`${id}-framework`} required value={framework} onChange={(e) => setChosen(e.target.value)}>
      <option value="" disabled>{t("choose")}</option>
      {frameworks.map((f) => <option key={f.key} value={f.key}>{f.name}</option>)}
    </select>
    {framework ? <Measure key={framework} id={`${id}-code`} orgId={orgId} framework={framework} /> : null}
    <PlanFields orgId={orgId} id={id} owner="" start="" due="" />
    {open.error ? <ErrorMessage error={open.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={open.isPending}>{t("openAction")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}

function Measure({ id, orgId, framework }: { id: string; orgId: string; framework: string }) {
  const c = useTranslations("correctiveActions");
  const register = useRegister(orgId, framework);
  return <><label htmlFor={id}>{c("measure")}</label>
    <select id={id} name="code" defaultValue=""><option value="">{c("noMeasure")}</option>{(register.data?.items ?? []).map((i) => <option key={i.code}>{i.code}</option>)}</select></>;
}
