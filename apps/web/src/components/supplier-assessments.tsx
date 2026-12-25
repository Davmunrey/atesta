"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import type { Supplier } from "@/lib/api/suppliers";
import { type AssessmentSummary, type CreatedAssessment, MAX_ANSWER_DAYS, type Questionnaire, useCreateAssessment, useQuestionnaires, useSupplierAssessments } from "@/lib/api/supplier-assessments";
import { type Membership, orgQuestionnaire, orgQuestionnaires, orgSupplierAssessment } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { LinkOnce } from "./link-once";
import { RiskBadge } from "./supplier-risk";
import { addDays, isoToday } from "@/lib/today";

const STATE = { waiting: "assessmentWaiting", late: "assessmentLate", answered: "assessmentAnswered", evaluated: "assessmentEvaluated", cancelled: "assessmentCancelled" } as const;
const daysAhead = (days: number) => addDays(isoToday(), days);

export function useAssessmentDay() {
  const format = useFormatter();
  return (value: string) => value.length === 10 ? format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })
    : format.dateTime(new Date(value), { dateStyle: "medium" });
}

export function AssessmentStatus({ assessment: a }: { assessment: Pick<AssessmentSummary, "status" | "answer_by"> }) {
  const t = useTranslations("assessments");
  return <Badge state={STATE[a.status]}>{t(`status.${a.status}`)}</Badge>;
}

/** The date the supplier must answer by: the same field to send a questionnaire and to renew its link. */
export function AnswerDate({ id }: { id: string }) {
  const t = useTranslations("assessments");
  return <span><label htmlFor={id}>{t("answerBy")}</label>
    <input id={id} name="answer_by" type="date" required min={daysAhead(1)} max={daysAhead(MAX_ANSWER_DAYS)} defaultValue={daysAhead(14)} /></span>;
}

export function AssessmentLink({ created }: { created: CreatedAssessment }) {
  const t = useTranslations("assessments");
  const day = useAssessmentDay();
  return <LinkOnce key={created.link} link={created.link} title={t("linkTitle")} help={t("linkHelp", { date: day(created.answer_by) })} label={t("linkLabel")} copy={t("copy")} copied={t("copied")} />;
}

/** The questionnaires sent to a supplier and the risk evaluated last (supplier-assessment spec). */
export function SupplierAssessments({ supplier, org }: { supplier: Supplier; org: Membership }) {
  const t = useTranslations("assessments");
  const day = useAssessmentDay();
  const orgId = org.organization_id;
  const list = useSupplierAssessments(orgId, supplier.id);
  const sending = useCreatePanel();
  const questionnaires = useQuestionnaires(orgId);
  const canSend = !supplier.ended_on && canReviewControls(org.role);
  const usable = questionnaires.data?.filter((q) => !q.retired) ?? [];
  return <Panel title={t("title")} help={t("help")}
    actions={<>{supplier.risk ? <RiskBadge level={supplier.risk} named /> : null}
      {canSend && usable.length > 0 ? <CreateButton panel={sending} secondary>{t("send")}</CreateButton> : null}</>}>
    {supplier.risk_outdated ? <p className="notice">{t("outdated")}</p> : null}
    {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
      : list.data.length === 0 ? <p className="text-muted">{t("empty")}</p>
      : <ul className="policy-list">{list.data.map((a) => <li key={a.id}><div className="policy-row">
        <div className="min-w-0 wrap-anywhere">
          <Link href={orgSupplierAssessment(orgId, a.id)} className="text-link underline">{a.questionnaire_title}</Link>
          <p className="text-sm text-muted">{t("createdOn", { date: day(a.created_at) })} · {a.submitted_at ? t("answeredOn", { date: day(a.submitted_at) }) : t("answerByDate", { date: day(a.answer_by) })}</p>
        </div>
        <AssessmentStatus assessment={a} />
        {a.level ? <RiskBadge level={a.level} named /> : null}
      </div></li>)}</ul>}
    {!canSend || questionnaires.isPending ? null : !questionnaires.data ? <LoadError error={questionnaires.error} onRetry={() => void questionnaires.refetch()} />
      : usable.length === 0 ? <p className="panel-followup">{t("noQuestionnaire")} <Link href={orgQuestionnaire(orgId)} className="text-link underline">{t("writeOne")}</Link></p> : null}
    {/* Always here: it holds a link shown once, whatever is read again behind it. */}
    <SendQuestionnaire panel={sending} supplierId={supplier.id} orgId={orgId} usable={usable} />
  </Panel>;
}

/** The link is shown once, so it takes the form's place and only the panel's own button closes it. */
function SendQuestionnaire({ panel, supplierId, orgId, usable }: { panel: CreateState; supplierId: string; orgId: string; usable: Questionnaire[] }) {
  const t = useTranslations("assessments");
  const id = useId();
  const create = useCreateAssessment(orgId, supplierId);
  // Closed before the answer came, it opens again with it: a link nobody saw would be lost.
  const close = () => { if (!create.isPending) create.reset(); panel.close(); };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({ questionnaire_id: String(data.get("questionnaire") ?? ""), answer_by: String(data.get("answer_by") ?? "") }, { onSettled: panel.show });
  }
  return <CreatePanel panel={{ ...panel, close }} title={t("send")} hold={create.isPending || create.isSuccess}
    description={create.data ? undefined : <>{t("sendHelp")} <Link href={orgQuestionnaires(orgId)} className="text-link underline">{t("seeQuestionnaires")}</Link></>}>
    {create.data ? <AssessmentLink created={create.data} /> : <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-q`}>{t("questionnaire")}</label>
        <select id={`${id}-q`} name="questionnaire" required>{usable.map((q) => <option key={q.id} value={q.id}>{q.title}</option>)}</select></span>
      <AnswerDate id={`${id}-by`} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("createLink")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>}
  </CreatePanel>;
}
