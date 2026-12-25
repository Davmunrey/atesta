"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type IncidentCriterion, type IncidentSituation, useCreateIncident, useIncidentCriteria, useIncidents, useIncidentSituations } from "@/lib/api/routines";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgIncident } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Badge, ClockBadge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AuthorityReportsPanel } from "./authority-reports-panel";
import { IncidentFilePanel } from "./incident-exchange";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";

/** The value of a datetime-local input for a moment, in the browser's time zone. */
export function localInput(at: Date): string {
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** Incident register (recorded-routines spec): what happened, when you knew, and the deadlines. */
export function IncidentsView({ org }: { org: Membership }) {
  const t = useTranslations("routines.incidents");
  const format = useFormatter();
  const list = useIncidents(org.organization_id);
  const time = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} description={t("yourDecision")} help={t("intro")}
      actions={isContributor(org.role) ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {isContributor(org.role) ? <CreateIncident orgId={org.organization_id} panel={form} /> : null}
    {list.data?.length ? <RecordSummary state={states.incidents(list.data)} /> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("incident")}</th><th scope="col">{t("aware")}</th><th scope="col">{t("state")}</th></tr></thead>
          <tbody>{list.data.map((i) => <tr key={i.id}>
            <td data-label={t("incident")}><Link href={orgIncident(org.organization_id, i.id)} className="text-link underline">{i.title}</Link></td>
            <td data-label={t("aware")} className="tabular-nums">{time(i.aware_at)}</td>
            <td data-label={t("state")}>{i.closed_at ? <Badge state="incidentClosed">{t("closed")}</Badge>
              : i.overdue > 0 ? <Badge state="incidentOverdue">{t("overdue", { count: i.overdue })}</Badge>
              : i.next_due_at ? <><ClockBadge dueAt={i.next_due_at} /><span className="block text-sm text-muted">{t("next", { time: time(i.next_due_at) })}</span></>
              : <span className="text-muted">{t(i.unfollowed.length > 0 ? "noClocksFollowed" : "noClocks")}</span>}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
    <IncidentFilePanel org={org} />
    <AuthorityReportsPanel org={org} incidentId={null} />
  </div>;
}

function CreateIncident({ orgId, panel }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.incidents");
  const create = useCreateIncident(orgId);
  const criteria = useIncidentCriteria(orgId).data ?? [];
  const situations = (useIncidentSituations(orgId).data ?? []).filter((s) => s.followed);
  const [cases, setCases] = useState<string[]>([]);
  const ids = { cases: useId(), title: useId(), aware: useId(), significant: useId(), help: useId(), personal: useId(), classified: useId(), classifiedHelp: useId() };
  const now = localInput(new Date());
  const [significant, setSignificant] = useState(false);
  // One that follows another is offered, and sent, only with it.
  const offered = situations.filter((s) => s.after === null || cases.includes(s.after));
  const chosen = offered.filter((s) => cases.includes(s.ref)).map((s) => s.ref);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const classified = String(data.get("classified_at") ?? "");
    create.mutate({
      title: String(data.get("title") ?? ""),
      aware_at: new Date(String(data.get("aware_at") ?? "")).toISOString(),
      significant,
      personal_data: data.get("personal_data") === "on",
      classified_at: significant && classified ? new Date(classified).toISOString() : null,
      situations: chosen,
    }, { onSuccess: (created) => goTo(orgIncident(orgId, created.id)) });
  }
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={ids.title}>{t("incidentTitle")}</label><input id={ids.title} name="title" required maxLength={200} /></span>
      <span><label htmlFor={ids.aware}>{t("awareAt")}</label><input id={ids.aware} name="aware_at" type="datetime-local" required defaultValue={now} max={now} /></span>
      <span className="routine-form-wide checkbox-row"><input id={ids.significant} name="significant" type="checkbox" aria-describedby={ids.help} checked={significant} onChange={(e) => setSignificant(e.target.checked)} />
        <label htmlFor={ids.significant}>{t("significant")}</label><span id={ids.help} className="text-sm text-muted">{t("significantHelp")}</span>
        <Criteria items={criteria.filter((c) => c.needs === "significant")} /></span>
      {significant ? <span><label htmlFor={ids.classified}>{t("classifiedAt")}</label><input id={ids.classified} name="classified_at" type="datetime-local" max={now} aria-describedby={ids.classifiedHelp} />
        <span id={ids.classifiedHelp} className="text-sm text-muted">{t("classifiedHelp")}</span></span> : null}
      <span className="routine-form-wide checkbox-row"><input id={ids.personal} name="personal_data" type="checkbox" />
        <label htmlFor={ids.personal}>{t("personalData")}</label>
        <Criteria items={criteria.filter((c) => c.needs === "personal_data")} /></span>
      {offered.length > 0 ? <div className="routine-form-wide situation-list" role="group" aria-labelledby={ids.cases}>
        <p id={ids.cases} className="font-medium">{t("situations")}</p>
        {offered.map((s) => <span key={s.ref} className="checkbox-row"><input id={`${ids.cases}-${s.ref}`} type="checkbox" checked={chosen.includes(s.ref)}
          onChange={(e) => setCases(e.target.checked ? [...cases, s.ref] : cases.filter((ref) => ref !== s.ref))} />
          <label htmlFor={`${ids.cases}-${s.ref}`}>{s.title_en}</label>
          <SituationText item={s} /></span>)}
      </div> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("record")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
  </CreatePanel>;
}

/** The official text behind a flag, grouped by framework; never a verdict (ADR-005). */
function Criteria({ items }: { items: IncidentCriterion[] }) {
  const t = useTranslations("routines.incidents");
  if (items.length === 0) return null;
  const groups = new Map<string, [IncidentCriterion, ...IncidentCriterion[]]>();
  for (const c of items) {
    const group = groups.get(c.framework_key);
    if (group) group.push(c); else groups.set(c.framework_key, [c]);
  }
  const titleOf = (c: IncidentCriterion) => c.title_en ?? c.title_es;
  return <span className="criteria">{[...groups.entries()].map(([key, [first, ...rest]]) => rest.length === 0
    ? <Criterion key={key} item={first} summary={t("criteria", { framework: first.framework_name, title: titleOf(first) })} />
    : <details key={key}>
      <summary>{t("criteriaGroup", { framework: first.framework_name, count: rest.length + 1 })}</summary>
      <div className="criteria-group">{[first, ...rest].map((c) => <Criterion key={c.requirement} item={c} summary={titleOf(c)} />)}</div>
    </details>)}</span>;
}

/** The official text that defines a case with deadlines of its own (incident-situations spec). */
export function SituationText({ item }: { item: IncidentSituation }) {
  const t = useTranslations("routines.incidents");
  return <span className="criteria"><Criterion item={item} summary={t("criteria", { framework: item.framework_name, title: item.section })} /></span>;
}

function Criterion({ item, summary }: { item: Pick<IncidentCriterion, "text_en" | "text_es" | "source">; summary: string }) {
  const t = useTranslations("routines.incidents");
  const official = item.text_en;
  return <details>
    <summary>{summary}</summary>
    <div lang={official ? undefined : "es"} className="criteria-text">{(official ?? item.text_es).split("\n\n").map((p, i) => <p key={i}>{p}</p>)}</div>
    <a href={item.source} className="text-link underline text-sm" rel="noopener noreferrer" target="_blank">{t("criteriaSource")}</a>
  </details>;
}
