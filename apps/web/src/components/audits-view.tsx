"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type AuditSummary, useAudits, usePlanAudit } from "@/lib/api/audits";
import { goTo } from "@/lib/navigation";
import { type Membership, orgAudit, orgHome } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { AuditForm } from "./audit-form";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "@/lib/today";

/** Audits, internal and external (internal-audits and external-audits specs): what is audited and when, what was found and who answers it. */
export function AuditsView({ org }: { org: Membership }) {
  const t = useTranslations("routines.audits");
  const list = useAudits(org.organization_id);
  const plan = usePlanAudit(org.organization_id);
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={canReviewControls(org.role) ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {canReviewControls(org.role) ? <CreatePanel panel={form} title={t("create")} description={t("createHelp")}>
      <AuditForm orgId={org.organization_id} pending={plan.isPending} error={plan.error} submitLabel={t("add")}
        onSubmit={(body) => plan.mutate(body, { onSuccess: (a) => goTo(orgAudit(org.organization_id, a.id)) })} />
    </CreatePanel> : null}
    {list.data?.length ? <RecordSummary state={states.audits(list.data)} /> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("audit")}</th><th scope="col">{t("auditor")}</th><th scope="col">{t("findings")}</th><th scope="col">{t("status")}</th></tr></thead>
          <tbody>{list.data.map((a) => <tr key={a.id}>
            <td data-label={t("audit")}><Link href={orgAudit(org.organization_id, a.id)} className="text-link underline">{a.title}</Link><span className="block text-sm text-muted">{t(`types.${a.kind}`)}</span><span className="block text-sm text-muted">{a.scope}</span></td>
            <td data-label={t("auditor")}>{a.report?.auditor || a.auditor || <span className="text-muted">{t("undecided")}</span>}</td>
            <td data-label={t("findings")}>{t("findingCounts", { major: a.major, minor: a.minor, observations: a.observations })}
              {a.report && a.without_action > 0 ? <span className="block"><Badge state="auditUnanswered">{t("unanswered", { count: a.without_action })}</Badge></span> : null}
              {a.report && a.to_check > 0 ? <span className="block"><Badge state="auditToCheck">{t("toCheck", { count: a.to_check })}</Badge></span> : null}</td>
            <td data-label={t("status")}><AuditStatus audit={a} /></td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

/** Where an audit stands: concluded, cancelled, past its date or planned. */
export function AuditStatus({ audit }: { audit: AuditSummary }) {
  const t = useTranslations("routines.audits");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  if (audit.report) return <Badge state="auditConcluded">{t("concludedOn", { date: day(audit.report.finished_on) })}</Badge>;
  if (audit.cancelled_reason) return <Badge state="auditCancelled">{t("cancelled")}</Badge>;
  return audit.planned_on < isoToday()
    ? <Badge state="auditOverdue">{t("lateSince", { date: day(audit.planned_on) })}</Badge>
    : <Badge state="auditPlanned">{t("plannedFor", { date: day(audit.planned_on) })}</Badge>;
}
