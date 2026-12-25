"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type QuestionnaireSummary, useClientQuestionnaires } from "@/lib/api/client-questionnaires";
import { type Membership, orgClientQuestionnaire, orgHome } from "@/lib/org";
import { isoToday } from "@/lib/today";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { NewClientQuestionnaire } from "./client-questionnaire-form";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { useDay } from "./record-facts";

export function QuestionnaireState({ questionnaire: q }: { questionnaire: Pick<QuestionnaireSummary, "status" | "due_on"> }) {
  const t = useTranslations("clientQuestionnaires.states");
  const late = q.status === "open" && Boolean(q.due_on) && q.due_on! < isoToday();
  return <Badge state={late ? "clientQuestionnaireLate" : ({ open: "clientQuestionnaireOpen", sent: "clientQuestionnaireSent", dropped: "clientQuestionnaireDropped" } as const)[q.status]}>{t(late ? "late" : q.status)}</Badge>;
}

/** The questionnaires the organization's own clients send it (client-questionnaires spec). */
export function ClientQuestionnairesView({ org }: { org: Membership }) {
  const t = useTranslations("clientQuestionnaires");
  const orgId = org.organization_id;
  const query = useClientQuestionnaires(orgId);
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("intro")} description={t("lead")}
      actions={<CreateButton panel={form}>{t("bring")}</CreateButton>} />
    <CreatePanel panel={form} title={t("bring")} description={t("bringHelp")}><NewClientQuestionnaire orgId={orgId} spoken={org.organization_locale} /></CreatePanel>
    <Panel>
      {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
        : query.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <List orgId={orgId} rows={query.data} />}
    </Panel>
  </div>;
}

function List({ orgId, rows }: { orgId: string; rows: QuestionnaireSummary[] }) {
  const t = useTranslations("clientQuestionnaires");
  const day = useDay();
  return <div className="table-region" role="region" aria-label={t("title")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("questionnaire")}</th><th scope="col">{t("state")}</th><th scope="col">{t("due")}</th><th scope="col">{t("answered")}</th><th scope="col">{t("toReview")}</th></tr></thead>
    <tbody>{rows.map((q) => <tr key={q.id}>
      <td data-label={t("questionnaire")} className="wrap-anywhere"><Link href={orgClientQuestionnaire(orgId, q.id)} className="text-link underline">{q.title}</Link>
        <span className="block text-sm text-muted">{q.client}</span></td>
      <td data-label={t("state")}><QuestionnaireState questionnaire={q} /></td>
      <td data-label={t("due")}>{q.sent_on ? t("sentOn", { date: day(q.sent_on) }) : q.due_on ? day(q.due_on) : t("noDue")}</td>
      <td data-label={t("answered")} className="tabular-nums">{t("of", { answered: q.answered, total: q.questions })}</td>
      <td data-label={t("toReview")} className="tabular-nums">{q.contradicted > 0 ? <Badge state="clientAnswerContradicted">{q.contradicted}</Badge> : 0}</td>
    </tr>)}</tbody>
  </table></div>;
}
