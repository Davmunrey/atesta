"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type ContinuitySummary, useContinuity, useCreateContinuity } from "@/lib/api/continuity";
import { goTo } from "@/lib/navigation";
import { type Membership, orgContinuityService, orgHome } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { ContinuityForm } from "./continuity-form";
import { useSpan } from "./duration";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "./supplier-form";

/** Business continuity (business-continuity spec): each service, how fast it must come back and whether that was tried. */
export function ContinuityView({ org }: { org: Membership }) {
  const t = useTranslations("routines.continuity");
  const format = useFormatter();
  const span = useSpan();
  const list = useContinuity(org.organization_id);
  const create = useCreateContinuity(org.organization_id);
  const states = useRecordStates();
  const form = useCreatePanel();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={isContributor(org.role) ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {isContributor(org.role) ? <CreatePanel panel={form} title={t("create")} description={t("createHelp")}>
      <ContinuityForm pending={create.isPending} error={create.error} submitLabel={t("add")}
        onSubmit={(body) => create.mutate(body, { onSuccess: (s) => goTo(orgContinuityService(org.organization_id, s.id)) })} />
    </CreatePanel> : null}
    {list.data?.length ? <RecordSummary state={states.continuity(list.data)} /> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("service")}</th><th scope="col">{t("rto")}</th><th scope="col">{t("rpo")}</th><th scope="col">{t("lastTest")}</th><th scope="col">{t("status")}</th></tr></thead>
          <tbody>{list.data.map((s) => <tr key={s.id}>
            <td data-label={t("service")}><Link href={orgContinuityService(org.organization_id, s.id)} className="text-link underline">{s.name}</Link><span className="block text-sm text-muted">{s.purpose}</span></td>
            <td data-label={t("rto")}>{span(s.rto_minutes)}</td>
            <td data-label={t("rpo")}>{span(s.rpo_minutes)}</td>
            <td data-label={t("lastTest")}>{s.last_test ? <>{day(s.last_test.tested_on)}<span className="block text-sm text-muted">{t(`outcomes.${s.last_test.outcome}`)}</span></> : <span className="text-muted">{t("never")}</span>}</td>
            <td data-label={t("status")}><ContinuityStatus service={s} /></td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

/** The first thing a service needs, or that it needs nothing. */
export function ContinuityStatus({ service: s }: { service: ContinuitySummary }) {
  const t = useTranslations("routines.continuity");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  const today = isoToday();
  if (s.ended_on) return <Badge state="continuityEnded">{t("endedSince", { date: day(s.ended_on) })}</Badge>;
  if (!s.approval) return <Badge state="continuityUnapproved">{t("unapproved")}</Badge>;
  if (s.next_review_on && s.next_review_on < today) return <Badge state="continuityReviewOverdue">{t("reviewOverdue", { date: day(s.next_review_on) })}</Badge>;
  if (!s.next_test_on) return <Badge state="continuityUntested">{t("untested")}</Badge>;
  if (s.next_test_on < today) return <Badge state="continuityTestOverdue">{t("testOverdue", { date: day(s.next_test_on) })}</Badge>;
  if (s.last_test?.outcome === "failed") return <Badge state="testFailed">{t("lastFailed")}</Badge>;
  if (s.last_test?.outcome === "with_problems") return <Badge state="testProblems">{t("lastProblems")}</Badge>;
  return <Badge state="continuityCurrent">{t("current")}</Badge>;
}
