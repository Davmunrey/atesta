"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useCreateIncident, useIncidents } from "@/lib/api/routines";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgIncident } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge, ClockBadge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AuthorityReportsPanel } from "./authority-reports-panel";
import { EmployeeReportsPanel } from "./employee-reports-panel";
import { IncidentFilePanel } from "./incident-exchange";
import { IncidentForm } from "./incident-form";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";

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
    {isContributor(org.role) ? <EmployeeReportsPanel org={org} /> : null}
    <IncidentFilePanel org={org} />
    <AuthorityReportsPanel org={org} incidentId={null} />
  </div>;
}

function CreateIncident({ orgId, panel }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.incidents");
  const create = useCreateIncident(orgId);
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <IncidentForm orgId={orgId} create={create} onCreated={(created) => goTo(orgIncident(orgId, created.id))} />
  </CreatePanel>;
}
