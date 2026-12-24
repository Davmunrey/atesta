"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import type { Supplier } from "@/lib/api/suppliers";
import { type AssessmentSummary, type CreatedAssessment, MAX_ANSWER_DAYS, useCreateAssessment, useQuestionnaires, useSupplierAssessments } from "@/lib/api/supplier-assessments";
import { type Membership, orgQuestionnaire, orgQuestionnaires, orgSupplierAssessment } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { LinkOnce } from "./link-once";
import { RiskBadge } from "./supplier-risk";

const STATE = { waiting: "assessmentWaiting", late: "assessmentLate", answered: "assessmentAnswered", evaluated: "assessmentEvaluated", cancelled: "assessmentCancelled" } as const;
const daysAhead = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);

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
  return <Panel title={t("title")} description={t("help")}
    actions={supplier.risk ? <RiskBadge level={supplier.risk} named /> : null}>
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
    {!supplier.ended_on && canReviewControls(org.role) ? <SendQuestionnaire supplierId={supplier.id} orgId={orgId} /> : null}
  </Panel>;
}

function SendQuestionnaire({ supplierId, orgId }: { supplierId: string; orgId: string }) {
  const t = useTranslations("assessments");
  const id = useId();
  const questionnaires = useQuestionnaires(orgId);
  const create = useCreateAssessment(orgId, supplierId);
  const [created, setCreated] = useState<CreatedAssessment | null>(null);
  if (questionnaires.isPending) return null;
  if (questionnaires.isError) return <LoadError error={questionnaires.error} onRetry={() => void questionnaires.refetch()} />;
  const usable = questionnaires.data.filter((q) => !q.retired);
  if (usable.length === 0) {
    return <p className="panel-followup">{t("noQuestionnaire")} <Link href={orgQuestionnaire(orgId)} className="text-link underline">{t("writeOne")}</Link></p>;
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({ questionnaire_id: String(data.get("questionnaire") ?? ""), answer_by: String(data.get("answer_by") ?? "") }, { onSuccess: setCreated });
  }
  return <div className="panel-followup">
    <h3>{t("send")}</h3>
    <p className="text-sm text-muted">{t("sendHelp")} <Link href={orgQuestionnaires(orgId)} className="text-link underline">{t("seeQuestionnaires")}</Link></p>
    <form onSubmit={submit} className="routine-form" aria-label={t("send")}>
      <span><label htmlFor={`${id}-q`}>{t("questionnaire")}</label>
        <select id={`${id}-q`} name="questionnaire" required>{usable.map((q) => <option key={q.id} value={q.id}>{q.title}</option>)}</select></span>
      <AnswerDate id={`${id}-by`} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("createLink")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
    {created ? <AssessmentLink created={created} /> : null}
  </div>;
}
