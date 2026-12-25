"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type SupplierSummary, useCreateSupplier, useSuppliers } from "@/lib/api/suppliers";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgImport, orgQuestionnaires, orgReadDocument, orgSupplier } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ReadDocumentLink } from "./document-reader";
import { CreateButton, CreateFrom, CreatePanel, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";
import { RiskBadge } from "./supplier-risk";
import { SupplierForm } from "./supplier-form";
import { isoToday } from "@/lib/today";

/** Supplier register (supplier-register spec): who you depend on, what covers it, and when a person reviews it. */
export function SuppliersView({ org }: { org: Membership }) {
  const t = useTranslations("routines.suppliers");
  const list = useSuppliers(org.organization_id);
  const create = useCreateSupplier(org.organization_id);
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={<><Link href={orgQuestionnaires(org.organization_id)} className="dashboard-button action-link">{t("questionnaires")}</Link>
        {isContributor(org.role) ? <CreateButton panel={form}>{t("create")}</CreateButton> : null}</>} />
    <CreatePanel panel={form} title={t("create")} description={t("createHelp")}>
      <CreateFrom><ReadDocumentLink href={orgReadDocument(org.organization_id)}>{t("readDocument")}</ReadDocumentLink>
        <Link className="dashboard-button" href={orgImport(org.organization_id)}>{t("import")}</Link></CreateFrom>
      <SupplierForm pending={create.isPending} error={create.error} submitLabel={t("add")}
        onSubmit={(body) => create.mutate(body, { onSuccess: (s) => goTo(orgSupplier(org.organization_id, s.id)) })} />
    </CreatePanel>
    {list.data?.length ? <RecordSummary state={states.suppliers(list.data)} /> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("supplier")}</th><th scope="col">{t("criticality")}</th><th scope="col">{t("documents")}</th><th scope="col">{t("review")}</th><th scope="col">{t("risk")}</th></tr></thead>
          <tbody>{list.data.map((s) => <tr key={s.id}>
            <td data-label={t("supplier")}><Link href={orgSupplier(org.organization_id, s.id)} className="text-link underline">{s.name}</Link><span className="block text-sm text-muted">{s.service}</span></td>
            <td data-label={t("criticality")}>{t(`criticalities.${s.criticality}`)}</td>
            <td data-label={t("documents")} data-plain>{t("inForce", { contracts: s.contracts, certificates: s.certificates })}
              {s.expired > 0 ? <span className="block"><Badge state="supplierDocumentExpired">{t("expiredCount", { count: s.expired })}</Badge></span> : null}</td>
            <td data-label={t("review")} data-plain><SupplierStatus supplier={s} /></td>
            <td data-label={t("risk")} data-none={s.risk ? undefined : true}>{s.risk ? <><RiskBadge level={s.risk} />{s.risk_outdated ? <span className="block text-sm text-muted">{t("riskOutdated")}</span> : null}</> : <span className="text-muted">{t("riskNone")}</span>}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

/** Where a supplier's review stands: ended, never reviewed, not accepted, overdue or current. */
export function SupplierStatus({ supplier }: { supplier: SupplierSummary }) {
  const t = useTranslations("routines.suppliers");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  if (supplier.ended_on) return <Badge state="supplierEnded">{t("ended", { date: day(supplier.ended_on) })}</Badge>;
  if (!supplier.next_review_on) return <Badge state="supplierUnreviewed">{t("unreviewed")}</Badge>;
  if (supplier.last_review?.outcome === "not_acceptable") return <Badge state="supplierRejected">{t("outcomes.not_acceptable")}</Badge>;
  return supplier.next_review_on < isoToday()
    ? <Badge state="supplierReviewOverdue">{t("reviewOverdue", { date: day(supplier.next_review_on) })}</Badge>
    : <Badge state="supplierCurrent">{t("reviewBy", { date: day(supplier.next_review_on) })}</Badge>;
}
