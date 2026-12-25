"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FormField } from "@atesta/ui/form";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { type Incident, type IncidentUpdate, type NewIncident, useOpenIncident, useServiceStatus, useUpdateIncident } from "@/lib/api/service-status";
import { canAnswer } from "@/lib/roles";
import { useStaff } from "./portal-shell";

/** The service's incidents (operator-portal spec, "Service status"): what is written here is public at once. */
export function ServiceStatus() {
  const t = useTranslations("serviceStatus");
  const org = useTranslations("organization");
  if (!canAnswer(useStaff().role)) return <><PageHeader title={t("title")} /><Empty>{org("notForRole")}</Empty></>;
  return <><PageHeader title={t("title")} description={t("description")} /><Published /></>;
}

function Published() {
  const t = useTranslations("serviceStatus");
  const query = useServiceStatus();
  if (query.isPending) return <Loading />;
  if (query.isError) return <LoadError error={query.error} onRetry={() => void query.refetch()} />;
  const { parts, open, solved } = query.data;
  const free = parts.filter((p) => !open.some((i) => i.part === p)); // more about an open one is an update
  return <div className="panel-grid">
    {open.map((i) => <IncidentPanel key={i.id} incident={i} />)}
    {free.length > 0 ? <OpenIncident parts={free} /> : null}
    <Panel title={t("solved")}>{solved.length === 0 ? <Empty>{t("noneSolved")}</Empty>
      : <ul className="grid gap-6">{solved.map((i) => <li key={i.id}><p className="font-medium">{t(`part.${i.part}`)}</p><Updates incident={i} /></li>)}</ul>}</Panel>
  </div>;
}

const text = (data: FormData, name: string) => String(data.get(name) ?? "");

function Texts({ id }: { id: string }) {
  const t = useTranslations("serviceStatus");
  return (["es", "en"] as const).map((l) => <FormField key={l} id={`${id}-${l}`} label={t(`body.${l}`)}>
    <textarea id={`${id}-${l}`} name={`body_${l}`} lang={l} className="field" required maxLength={1000} rows={4} /></FormField>);
}

function OpenIncident({ parts }: { parts: Incident["part"][] }) {
  const t = useTranslations("serviceStatus");
  const id = useId();
  const open = useOpenIncident();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget, data = new FormData(form);
    open.mutate({ part: text(data, "part") as NewIncident["part"], severity: text(data, "severity") as NewIncident["severity"], body_es: text(data, "body_es"), body_en: text(data, "body_en") }, { onSuccess: () => form.reset() });
  };
  return <Panel title={t("openTitle")} description={t("openHint")}>
    <form className="form-grid" onSubmit={submit}>
      <FormField id={`${id}-part`} label={t("partLabel")}><select id={`${id}-part`} name="part" className="field">{parts.map((p) => <option key={p} value={p}>{t(`part.${p}`)}</option>)}</select></FormField>
      <FormField id={`${id}-severity`} label={t("severityLabel")}><select id={`${id}-severity`} name="severity" className="field">{(["degraded", "down"] as const).map((s) => <option key={s} value={s}>{t(s)}</option>)}</select></FormField>
      <Texts id={id} />
      {open.isError ? <ErrorMessage error={open.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={open.isPending}>{t("publish")}</button></div>
    </form>
  </Panel>;
}

function IncidentPanel({ incident }: { incident: Incident }) {
  const t = useTranslations("serviceStatus");
  const id = useId();
  const update = useUpdateIncident(incident.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget, data = new FormData(form);
    update.mutate({ state: text(data, "state") as IncidentUpdate["state"], body_es: text(data, "body_es"), body_en: text(data, "body_en") }, { onSuccess: () => form.reset() });
  };
  return <Panel title={t(`part.${incident.part}`)} actions={<Badge severity={incident.severity === "down" ? "overdue" : "missing"}>{t(incident.severity)}</Badge>}>
    <Updates incident={incident} />
    <form className="form-grid mt-6" onSubmit={submit}>
      <FormField id={`${id}-state`} label={t("stateLabel")} wide><select id={`${id}-state`} name="state" className="field">{(["investigating", "fixing", "solved"] as const).map((s) => <option key={s} value={s}>{t(`state.${s}`)}</option>)}</select></FormField>
      <Texts id={id} />
      {update.isError ? <ErrorMessage error={update.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={update.isPending}>{t("publishUpdate")}</button></div>
    </form>
  </Panel>;
}

function Updates({ incident }: { incident: Incident }) {
  const t = useTranslations("serviceStatus");
  const format = useFormatter();
  return <ol className="grid gap-4">{incident.updates.map((u) => <li key={u.written_at} className="grid gap-1">
    <p className="text-sm text-muted">{t(`state.${u.state}`)} · <time dateTime={u.written_at}>{format.dateTime(new Date(u.written_at), { dateStyle: "medium", timeStyle: "short" })}</time></p>
    <p lang="es" className="whitespace-pre-line wrap-anywhere">{u.body_es}</p>
    <p lang="en" className="whitespace-pre-line wrap-anywhere text-muted">{u.body_en}</p>
  </li>)}</ol>;
}
