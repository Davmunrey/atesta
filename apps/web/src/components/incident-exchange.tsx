"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { type Incident, incidentFileUrl, type IncidentExchange, useIncidentExchanges, useRateIncident } from "@/lib/api/routines";
import type { Membership } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { Panel } from "@atesta/ui/page-frame";
import { useGuideReference } from "./expected-evidence";

/** The yearly incident file of each framework whose guide publishes one (status-report-exchange
 *  spec). Absent when no active pack declares it. */
export function IncidentFilePanel({ org }: { org: Membership }) {
  const t = useTranslations("routines.exchange");
  const cite = useGuideReference();
  const exchanges = (useIncidentExchanges(org.organization_id).data ?? []).filter((e) => e.years.length > 0);
  return <>{exchanges.map((e) => <Panel key={e.framework_key} title={t("title", { framework: e.framework_name })} description={t("help", { platform: e.platform })}>
    <div className="table-region" role="region" aria-label={t("title", { framework: e.framework_name })} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("year")}</th><th scope="col">{t("rated")}</th><th scope="col">{t("file")}</th></tr></thead>
      <tbody>{e.years.map((y) => <tr key={y.year}>
        <td data-label={t("year")} className="tabular-nums">{y.year}</td>
        <td data-label={t("rated")} className="tabular-nums">{t("progress", { rated: y.rated, count: y.incidents })}</td>
        <td data-label={t("file")}>{y.rated === y.incidents
          ? <a className="text-link underline" href={incidentFileUrl(org.organization_id, e.framework_key, y.year)} download>{t("download", { year: y.year })}</a>
          : <span className="text-muted">{t("missing", { count: y.incidents - y.rated })}</span>}</td>
      </tr>)}</tbody>
    </table></div>
    <p className="text-sm text-muted">{t("source", { refs: e.refs.map(cite).join("; "), platform: e.platform })}</p>
  </Panel>)}</>;
}

/** Class and impact of one incident, in the guide's words. A closed incident takes them too: the
 *  report is filed after the year ends. */
export function IncidentRatings({ org, incident }: { org: Membership; incident: Incident }) {
  const exchanges = useIncidentExchanges(org.organization_id).data ?? [];
  return <>{exchanges.map((e) => <RatingPanel key={e.framework_key} org={org} incident={incident} exchange={e} />)}</>;
}

function RatingPanel({ org, incident, exchange }: { org: Membership; incident: Incident; exchange: IncidentExchange }) {
  const t = useTranslations("routines.exchange");
  const rate = useRateIncident(org.organization_id, incident.id);
  const ids = { kind: useId(), impact: useId() };
  const current = incident.updates.findLast((u) => u.rating?.framework_key === exchange.framework_key)?.rating;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    rate.mutate({ framework_key: exchange.framework_key, incident_class: String(data.get("incident_class")), impact: String(data.get("impact")) });
  }
  const choice = (id: string, name: string, label: string, values: string[], value: string | undefined) => <span>
    <label htmlFor={id}>{label}</label>
    <select id={id} name={name} required defaultValue={value ?? ""}>
      <option value="" disabled>{t("choose")}</option>
      {values.map((v) => <option key={v} value={v} lang="es">{v}</option>)}
    </select></span>;
  return <Panel title={t("rateTitle", { framework: exchange.framework_name })} description={t("rateHelp", { guide: exchange.classification_guide })}>
    {isContributor(org.role) ? null : current
      ? <p>{t.rich("current", { incidentClass: current.incident_class, impact: current.impact, official: (chunks) => <span lang="es">{chunks}</span> })}</p>
      : <p className="text-muted">{t("none")}</p>}
    {isContributor(org.role) ? <form onSubmit={submit} className="routine-form">
      {choice(ids.kind, "incident_class", t("class"), exchange.classes, current?.incident_class)}
      {choice(ids.impact, "impact", t("impact"), exchange.impacts, current?.impact)}
      <div className="form-actions"><button type="submit" className="dashboard-button" disabled={rate.isPending}>{t("save")}</button></div>
      {rate.isError ? <ErrorMessage error={rate.error} /> : null}
      {rate.isSuccess ? <p role="status" className="notice routine-form-wide"><Icon name="done" />{t("saved")}</p> : null}
    </form> : null}
  </Panel>;
}
