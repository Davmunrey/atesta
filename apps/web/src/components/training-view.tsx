"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type TrainingCampaign, useTrainingCampaigns } from "@/lib/api/routines";
import { type Membership, orgHome, orgTrainingCampaign, orgTrainingPeople } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, useCreatePanel } from "./create-panel";
import { CreateTraining } from "./training-create";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "@/lib/today";

const utcDay = (day: string) => new Date(`${day}T00:00:00Z`);

/** Trainings (recorded-routines and employee-training specs): who has to complete each, and evidence. */
export function TrainingView({ org }: { org: Membership }) {
  const t = useTranslations("routines.training");
  const list = useTrainingCampaigns(org.organization_id);
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={isContributor(org.role) ? <><Link href={orgTrainingPeople(org.organization_id)} className="dashboard-button">{t("peopleLink")}</Link>
        {canReviewControls(org.role) ? <CreateButton panel={form}>{t("create")}</CreateButton> : null}</> : null} />
    {canReviewControls(org.role) ? <CreateTraining orgId={org.organization_id} panel={form} /> : null}
    {list.data?.length ? <RecordSummary state={states.training(list.data)} /> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("campaign")}</th><th scope="col">{t("people")}</th><th scope="col">{t("state")}</th></tr></thead>
          <tbody>{list.data.map((c) => <tr key={c.id}>
            <td data-label={t("campaign")}><Link href={orgTrainingCampaign(org.organization_id, c.id)} className="text-link underline">{c.title}</Link></td>
            <td data-label={t("people")} className="tabular-nums">{typeof c.expected === "number" ? t("progress", { done: c.expected - (c.missing ?? 0), people: c.expected }) : t("count", { count: c.acknowledged })}</td>
            <td data-label={t("state")}><CampaignState campaign={c} /></td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

export function CampaignState({ campaign }: { campaign: TrainingCampaign }) {
  const t = useTranslations("routines.training");
  const format = useFormatter();
  const day = (value: string) => format.dateTime(utcDay(value), { dateStyle: "medium", timeZone: "UTC" });
  if (campaign.closed_at) {
    return <Badge state="trainingClosed">{t("closedOn", { date: format.dateTime(new Date(campaign.closed_at), { dateStyle: "medium" }) })}</Badge>;
  }
  const ended = campaign.closes_on < isoToday();
  return ended
    ? <Badge state="trainingEnded">{t("ended", { date: day(campaign.closes_on) })}</Badge>
    : <Badge state="trainingOpen">{t("closesOn", { date: day(campaign.closes_on) })}</Badge>;
}
