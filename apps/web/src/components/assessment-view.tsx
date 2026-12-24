"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import type { SupplierReviewInput } from "@/lib/api/suppliers";
import { ANSWERS, type AnswerValue, type Correction, type CreatedAssessment, type Question, type SupplierAssessment, useCancelAssessment, useEvaluateAssessment, useReplaceAssessmentLink, useRiskPreview, useSupplierAssessment } from "@/lib/api/supplier-assessments";
import { type Membership, orgHome, orgSupplier, orgSuppliers } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AnswerDate, AssessmentLink, AssessmentStatus, useAssessmentDay } from "./supplier-assessments";
import { AddFollowup, FollowupList } from "./supplier-followups";
import { RiskBadge, RiskExplanation } from "./supplier-risk";
import { ReviewFields, reviewOf } from "./supplier-view";

type Corrections = Record<number, { value: AnswerValue; reason: string }>;
type Response = NonNullable<SupplierAssessment["response"]>;

/** One questionnaire sent to a supplier (supplier-assessment spec): its answers, the risk they leave and the review a person records. */
export function AssessmentView({ org, assessmentId }: { org: Membership; assessmentId: string }) {
  const t = useTranslations("assessments");
  const s = useTranslations("routines.suppliers");
  const day = useAssessmentDay();
  const query = useSupplierAssessment(org.organization_id, assessmentId);
  const [recorded, setRecorded] = useState(false);
  const orgId = org.organization_id;
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: s("title"), href: orgSuppliers(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const a = query.data;
  const canAct = canReviewControls(org.role) && a.supplier_active;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: a.supplier_name, href: orgSupplier(orgId, a.supplier_id) }, { label: a.questionnaire_title }]} title={a.questionnaire_title}
      description={<><Link href={orgSupplier(orgId, a.supplier_id)} className="text-link underline">{a.supplier_name}</Link> · {t("createdOn", { date: day(a.created_at) })} · {a.submitted_at ? t("answeredOn", { date: day(a.submitted_at) }) : t("answerByDate", { date: day(a.answer_by) })}</>}
      actions={<AssessmentStatus assessment={a} />} />
    <div role="status" className="live-note">{recorded ? <p className="notice"><Icon name="done" />{t("evaluationRecorded")}</p> : null}</div>
    {a.response ? <Answered key={a.evaluation?.id} assessment={a} response={a.response} org={org} canAct={canAct} onRecorded={() => setRecorded(true)} />
      : <Unanswered assessment={a} orgId={orgId} canAct={canAct && a.status !== "cancelled"} />}
  </div>;
}

function Unanswered({ assessment: a, orgId, canAct }: { assessment: SupplierAssessment; orgId: string; canAct: boolean }) {
  const t = useTranslations("assessments");
  const id = useId();
  const replace = useReplaceAssessmentLink(orgId, a.id);
  const cancel = useCancelAssessment(orgId, a.id);
  const [created, setCreated] = useState<CreatedAssessment | null>(null);
  const [confirming, setConfirming] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    replace.mutate({ answer_by: String(new FormData(e.currentTarget).get("answer_by") ?? "") }, { onSuccess: setCreated });
  }
  return <>
    <Panel title={t("waitingTitle")}>
      <p>{t(`waiting.${a.status === "late" ? "late" : a.status === "cancelled" ? "cancelled" : "waiting"}`)}</p>
      {canAct ? <div className="panel-followup">
        <h3>{t("newLink")}</h3>
        <p className="text-sm text-muted">{t("newLinkHelp")}</p>
        <form onSubmit={submit} className="routine-form" aria-label={t("newLink")}>
          <AnswerDate id={`${id}-by`} />
          <div className="form-actions"><button type="submit" className="button-primary" disabled={replace.isPending}>{t("createNewLink")}</button>
            {confirming ? null : <button type="button" className="dashboard-button" onClick={() => setConfirming(true)}>{t("cancelAssessment")}</button>}</div>
          {replace.isError ? <ErrorMessage error={replace.error} /> : null}
        </form>
        {confirming ? <span className="confirm-row" role="group" aria-label={t("cancelAssessment")}>
          <span>{t("cancelConfirm")}</span>
          <button type="button" className="button-danger" disabled={cancel.isPending} onClick={() => cancel.mutate(undefined, { onSuccess: () => setCreated(null), onSettled: () => setConfirming(false) })}>{t("cancelAssessment")}</button>
          <button type="button" className="dashboard-button" onClick={() => setConfirming(false)}>{t("keepWaiting")}</button>
        </span> : null}
        {cancel.isError ? <ErrorMessage error={cancel.error} /> : null}
        {created ? <AssessmentLink created={created} /> : null}
      </div> : null}
    </Panel>
    <Panel title={t("questions")}><QuestionList questions={a.questions} /></Panel>
  </>;
}

/** The questions in order, under their topics; `children` adds what belongs to each one. */
function QuestionList({ questions, children }: { questions: Question[]; children?: (question: Question, number: number) => ReactNode }) {
  const t = useTranslations("assessments");
  return <ol className="answer-list">{questions.map((q, i) => <li key={i}>
    {q.topic && q.topic !== questions[i - 1]?.topic ? <h3>{q.topic}</h3> : null}
    <p className="answer-question"><span className="tabular-nums">{i + 1}.</span> {q.text} {q.kind === "control" && q.weight > 1 ? <span className="tag">{t(`weights.${q.weight}`)}</span> : null}</p>
    {children?.(q, i + 1)}
  </li>)}</ol>;
}

function Answered({ assessment: a, response, org, canAct, onRecorded }: { assessment: SupplierAssessment; response: Response; org: Membership; canAct: boolean; onRecorded: () => void }) {
  const t = useTranslations("assessments");
  const day = useAssessmentDay();
  const orgId = org.organization_id;
  const formId = useId();
  const [again, setAgain] = useState(false);
  const editing = canAct && (a.evaluation === null || again);
  const recorded = (): Corrections => Object.fromEntries((a.evaluation?.corrections ?? []).map((c) => [c.question, { value: c.value, reason: c.reason }]));
  const [corrections, setCorrections] = useState(recorded);
  const list: Correction[] = Object.entries(corrections).map(([question, c]) => ({ question: Number(question), ...c }));
  const live = editing || a.evaluation === null;
  const preview = useRiskPreview(orgId, a.id, list.map(({ question, value }) => ({ question, value })), live);
  const risk = live ? preview.data : a.evaluation;
  const correct = (question: number, next: { value: AnswerValue; reason: string } | null) => setCorrections((before) => {
    const rest = Object.fromEntries(Object.entries(before).filter(([k]) => Number(k) !== question));
    return next ? { ...rest, [question]: next } : rest;
  });
  return <>
    <Panel title={t("risk.title")} description={t(a.evaluation && !live ? "risk.evaluated" : "risk.preview", { date: a.evaluation ? day(a.evaluation.recorded_at) : "" })}
      actions={canAct && a.evaluation && !again ? <button type="button" className="dashboard-button" onClick={() => setAgain(true)}>{t("evaluateAgain")}</button> : null}>
      {a.evaluation?.outdated && !live ? <p className="notice">{t("outdated")}</p> : null}
      {live && preview.isError ? <ErrorMessage error={preview.error} /> : risk ? <RiskExplanation risk={risk} questions={a.questions} /> : <Loading label={t("loading")} />}
    </Panel>
    <Panel title={t("answers")} description={t("answersFrom", { name: response.full_name, email: response.email, date: day(response.submitted_at) })}>
      <p className="text-sm text-muted">{t("answersUnchecked")}</p>
      <QuestionList questions={a.questions}>{(q, n) => <Answer question={q} number={n} answer={response.answers[n - 1]!} correction={corrections[n]}
        onCorrect={editing ? (next) => correct(n, next) : undefined} formId={formId} assessment={a} orgId={orgId} canAct={canAct} />}</QuestionList>
    </Panel>
    {editing ? <Evaluate assessment={a} orgId={orgId} formId={formId} corrections={list} risk={preview.isError ? null : risk ?? null}
      onRecorded={onRecorded}
      cancel={again ? () => { setCorrections(recorded()); setAgain(false); } : null} /> : null}
    <Panel title={t("followups.title")} description={t("followups.fromThis")}>
      {a.followups.length === 0 ? <p className="text-muted">{t("followups.empty")}</p> : <FollowupList items={a.followups} supplierId={a.supplier_id} org={org} />}
    </Panel>
  </>;
}

function Answer({ question: q, number, answer, correction, onCorrect, formId, assessment: a, orgId, canAct }: {
  question: Question; number: number; answer: Response["answers"][number]; correction: Corrections[number] | undefined;
  onCorrect: ((next: Corrections[number] | null) => void) | undefined; formId: string; assessment: SupplierAssessment; orgId: string; canAct: boolean;
}) {
  const t = useTranslations("assessments");
  const id = useId();
  const [asking, setAsking] = useState(false);
  const others = ANSWERS.filter((v) => v !== answer.value);
  return <div className="answer-body">
    {answer.value ? <p><strong>{t("declared", { value: t(`values.${answer.value}`) })}</strong></p> : null}
    {/* The supplier's text is untrusted: shown as text, and its link with the domain in view. */}
    {answer.comment ? <p className="action-text">{answer.comment}</p> : null}
    {answer.document_url ? <p className="text-sm wrap-anywhere"><a href={answer.document_url} className="text-link underline" rel="noopener noreferrer nofollow" target="_blank">{t("document", { domain: new URL(answer.document_url).hostname })}</a> <span className="text-muted">{t("documentUnchecked")}</span></p> : null}
    {correction && !onCorrect ? <p className="answer-correction">{t("accepted", { value: t(`values.${correction.value}`), reason: correction.reason })}</p> : null}
    {correction && onCorrect ? <div className="answer-correct">
      <span><label htmlFor={`${id}-value`}>{t("acceptedValue")}</label>
        <select id={`${id}-value`} value={correction.value} onChange={(e) => onCorrect({ ...correction, value: e.target.value as AnswerValue })}>{others.map((v) => <option key={v} value={v}>{t(`values.${v}`)}</option>)}</select></span>
      <span><label htmlFor={`${id}-reason`}>{t("reason")}</label>
        <input id={`${id}-reason`} form={formId} required maxLength={1000} value={correction.reason} onChange={(e) => onCorrect({ ...correction, reason: e.target.value })} /></span>
      <button type="button" className="dashboard-button" onClick={() => onCorrect(null)}>{t("undoCorrection")}{" "}<span className="sr-only">{t("risk.question", { number })}</span></button>
    </div> : null}
    {asking ? <AddFollowup supplierId={a.supplier_id} orgId={orgId} assessmentId={a.id} question={{ number, text: q.text }} close={() => setAsking(false)} />
      : canAct && (onCorrect && answer.value && !correction || answer.value !== "yes") ? <div className="answer-actions">
        {onCorrect && answer.value && !correction ? <button type="button" className="dashboard-button" onClick={() => onCorrect({ value: others.includes("no") ? "no" : "yes", reason: "" })}>{t("correct")}{" "}<span className="sr-only">{t("risk.question", { number })}</span></button> : null}
        {answer.value !== "yes" ? <button type="button" className="dashboard-button" onClick={() => setAsking(true)}>{t("followups.ask")}{" "}<span className="sr-only">{t("risk.question", { number })}</span></button> : null}
      </div> : null}
  </div>;
}

/** Evaluating is a supplier review: the same fields, and one evidence statement that also says the risk. */
function Evaluate({ assessment: a, orgId, formId, corrections, risk, onRecorded, cancel }: {
  assessment: SupplierAssessment; orgId: string; formId: string; corrections: Correction[]; risk: { level: SupplierAssessment["level"]; score: number } | null; onRecorded: () => void; cancel: (() => void) | null;
}) {
  const t = useTranslations("assessments");
  const evaluate = useEvaluateAssessment(orgId, a.id);
  const [outcome, setOutcome] = useState<SupplierReviewInput["outcome"] | "">("");
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!outcome) return;
    // The refreshed assessment replaces this form, often before a callback given to mutate() would run; the promise still settles.
    evaluate.mutateAsync({ ...reviewOf(e.currentTarget, outcome), corrections }).then(onRecorded, () => undefined);
  }
  return <Panel title={t("evaluate")} description={t("evaluateHelp")}>
    <div role="status">{risk?.level ? <p className="supplier-risk-result"><RiskBadge level={risk.level} /><span>{t("riskWith", { count: corrections.length })}</span></p> : null}</div>
    <form id={formId} onSubmit={submit} className="routine-form" aria-label={t("evaluate")}>
      <ReviewFields outcome={outcome} onOutcome={setOutcome} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={evaluate.isPending || risk === null}>{t("recordEvaluation")}</button>
        {cancel ? <button type="button" className="dashboard-button" onClick={cancel}>{t("cancel")}</button> : null}</div>
      {evaluate.isError ? <ErrorMessage error={evaluate.error} /> : null}
    </form>
  </Panel>;
}
