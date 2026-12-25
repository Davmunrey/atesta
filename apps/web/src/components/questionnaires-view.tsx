"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useQuestionnaires } from "@/lib/api/supplier-assessments";
import { type Membership, orgHome, orgQuestionnaire, orgSuppliers } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";

/** The questionnaires an organization writes for its suppliers (supplier-assessment spec). */
export function QuestionnairesView({ org }: { org: Membership }) {
  const t = useTranslations("questionnaires");
  const s = useTranslations("routines.suppliers");
  const format = useFormatter();
  const orgId = org.organization_id;
  const list = useQuestionnaires(orgId);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: s("title"), href: orgSuppliers(orgId) }, { label: t("title") }]} title={t("title")} description={t("intro")}
      actions={canReviewControls(org.role) ? <Link href={orgQuestionnaire(orgId)} className="button-primary action-link">{t("new")}</Link> : null} />
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty>{t("empty")}</Empty>
        : <div className="table-region" role="region" aria-label={t("title")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("questionnaire")}</th><th scope="col">{t("questions")}</th><th scope="col">{t("changed")}</th><th scope="col">{t("use")}</th></tr></thead>
          <tbody>{list.data.map((q) => <tr key={q.id}>
            <td data-label={t("questionnaire")}><Link href={orgQuestionnaire(orgId, q.id)} className="text-link underline">{q.title}</Link></td>
            <td data-label={t("questions")} className="tabular-nums">{format.number(q.questions.length)}</td>
            <td data-label={t("changed")}>{t("version", { number: q.versions, date: format.dateTime(new Date(q.recorded_at), { dateStyle: "medium" }) })}</td>
            <td data-label={t("use")}>{t(q.retired ? "retired" : "inUse")}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}
