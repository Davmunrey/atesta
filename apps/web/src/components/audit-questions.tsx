"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type AuditQuestion, type Conclusion, useAskQuestion, useAuditQuestions, useAuditSamples, useQuestionTurn } from "@/lib/api/audit-questions";
import { useMembers } from "@/lib/api/hooks";
import { type Membership, orgMeasure, orgFrameworks, orgHome } from "@/lib/org";
import { type Role, isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AuditSamples, RequestSample } from "./audit-samples";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { QuestionBadge } from "./question-badge";

type Status = AuditQuestion["status"];
const CONCLUSIONS: Conclusion[] = ["sufficient", "insufficient"];

/** Whose turn it is, said to the reader: "waits for you" only when they can take it. */
const waitsForReader = (q: AuditQuestion, role: Role) => q.can_reply && q.status === (role === "auditor" ? "waiting_auditor" : "waiting_organization");
export const waitingForMe = (questions: AuditQuestion[] | undefined, role: Role) => (questions ?? []).filter((q) => waitsForReader(q, role));

/** The auditors' samples, then every other question and its answers (auditor-questions spec). */
export function AuditQuestionsView({ org }: { org: Membership }) {
  const t = useTranslations("auditQuestions");
  const query = useAuditQuestions(org.organization_id);
  const samples = useAuditSamples(org.organization_id);
  const request = useCreatePanel();
  const [open, setOpen] = useState<string | null>(null);
  const auditor = org.role === "auditor";
  const questions = query.data ?? [];
  const sampled = samples.data ?? [];
  // A measure of a sample is in its sample. While the samples cannot be read, it is with the rest.
  const inSample = new Set(sampled.flatMap((s) => s.question_ids));
  const loose = questions.filter((q) => !inSample.has(q.id));
  const order: Status[] = auditor ? ["waiting_auditor", "waiting_organization"] : ["waiting_organization", "waiting_auditor"];
  const of = (status: Status) => loose.filter((q) => q.status === status);
  const resolved = of("resolved");
  const shown = questions.find((q) => q.id === open);
  return <>
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t(auditor ? "helpAuditor" : "help")}
      actions={auditor ? <CreateButton panel={request}>{t("samples.request")}</CreateButton> : null} />
    <CreatePanel panel={request} title={t("samples.request")} description={t("samples.requestSampleHelp")}><RequestSample orgId={org.organization_id} onDone={request.close} /></CreatePanel>
    <div className="panel-grid">
      {query.isPending || samples.isPending ? <Loading label={t("loading")} />
        : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
        : questions.length === 0 ? <Panel><Empty>{t(auditor ? "emptyAuditor" : "empty")}{" "}
          {auditor ? <Link href={orgFrameworks(org.organization_id)} className="text-link underline">{t("seeMeasures")}</Link> : null}</Empty></Panel>
        : <>
          {samples.isError ? <LoadError error={samples.error} onRetry={() => void samples.refetch()} /> : null}
          <AuditSamples org={org} samples={sampled} questions={questions} onOpen={setOpen} />
          {order.map((status) => of(status).length > 0 ? <Panel key={status} title={t(`group.${auditor ? "auditor" : "organization"}.${status}`)}>
            <QuestionList questions={of(status)} onOpen={setOpen} /></Panel> : null)}
          {resolved.length > 0 ? <details className="catalog-about" open={resolved.length === loose.length}><summary>{t("resolvedCount", { count: resolved.length })}</summary>
            <QuestionList questions={resolved} onOpen={setOpen} /></details> : null}
        </>}
    </div>
    {shown ? <QuestionPanel question={shown} orgId={org.organization_id} role={org.role} onClose={() => setOpen(null)} /> : null}
  </>;
}

function QuestionList({ questions, onOpen, bare = false }: { questions: AuditQuestion[]; onOpen: (id: string) => void; bare?: boolean }) {
  const format = useFormatter();
  return <ul className="action-list question-list">{questions.map((q) => {
    const asked = q.messages.findLast((m) => m.turn === "question")!;
    const last = q.messages.at(-1)!;
    return <li key={q.id}>
      <button type="button" className="audit-question-row" onClick={() => onOpen(q.id)}>
        {bare ? null : <span className="text-sm text-muted">{q.framework_name} · <span className="requirement-code">{q.requirement_code}</span> <MeasureTitle question={q} /></span>}
        <span className="question-text">{asked.body}</span>
        <span className="question-meta"><QuestionBadge question={q} />
          <time dateTime={last.written_at} className="text-sm text-muted">{format.dateTime(new Date(last.written_at), { dateStyle: "medium" })}</time></span>
      </button>
    </li>;
  })}</ul>;
}

/** The measure's title in the reader's language; a title published only in Spanish is marked as such. */
function MeasureTitle({ question: q }: { question: AuditQuestion }) {
  return <span lang={!q.title_en ? "es" : undefined}>{q.title_en ?? q.title_es}</span>;
}

/** One question at the side: what was said, and the reader's turn when they have one. */
function QuestionPanel({ question: q, orgId, role, onClose, inPlace = false }: { question: AuditQuestion; orgId: string; role: Role; onClose: () => void; inPlace?: boolean }) {
  const t = useTranslations("auditQuestions");
  const format = useFormatter();
  const id = useId();
  const people = isContributor(role); // auditors do not see who works in the organization (rbac spec)
  const members = useMembers(orgId, people);
  const turn = useQuestionTurn(orgId, q.id);
  const [draft, setDraft] = useState(false); // text someone is writing outlives a refresh that closes the question
  const auditor = role === "auditor";
  const name = (user: string) => {
    const found = members.data?.find((m) => m.user_id === user);
    return found ? found.display_name ?? found.email : null;
  };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    turn.mutate({ kind: "reply", body: String(new FormData(form).get("body") ?? "") }, { onSuccess: () => { form.reset(); setDraft(false); } });
  };
  const over = !auditor && q.status === "resolved";
  const mayWrite = q.can_reply && (!over || draft);
  const field = !auditor ? (q.status === "waiting_auditor" ? "addAnswer" : "answer") : q.status === "resolved" ? "reopen" : "followUp";
  return <SidePanel title={t("about", { code: q.requirement_code })} onClose={onClose}>
    <div className="question-panel">
      <p className="text-sm">{inPlace ? <MeasureTitle question={q} /> : <Link href={orgMeasure(orgId, q.framework_key, q.requirement_code)} className="text-link underline"><MeasureTitle question={q} /></Link>}
        <span className="text-muted"> · {q.framework_name}</span></p>
      <p role="status"><QuestionBadge question={q} /></p>
      <ol className="question-thread">{q.messages.map((m) => {
        const who = name(m.written_by);
        return <li key={`${m.written_at}:${m.turn}`} data-turn={m.turn}>
          <p className="text-sm text-muted">{t(m.conclusion ? `concluded.${m.conclusion}` : `turn.${m.turn}`)}{who ? ` · ${who}` : ""} · <time dateTime={m.written_at}>{format.dateTime(new Date(m.written_at), { dateStyle: "medium", timeStyle: "short" })}</time></p>
          {m.body ? <p className="action-text">{m.body}</p> : null}
        </li>;
      })}</ol>
      {mayWrite ? <form onSubmit={submit} className="register-form">
        <label htmlFor={`${id}-body`}>{t(field)}</label>
        <textarea id={`${id}-body`} name="body" required maxLength={4000} rows={4} onInput={(e) => setDraft(e.currentTarget.value !== "")} />
        {over ? <p role="status" className="text-sm">{t("closed")}</p> : null}
        {turn.isError ? <ErrorMessage error={turn.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={turn.isPending || over}>{t(auditor ? "send" : "sendAnswer")}</button>
          {auditor && q.status !== "resolved" && !q.sample_id ? <button type="button" className="dashboard-button" disabled={turn.isPending} onClick={() => turn.mutate({ kind: "accept", read: q.messages.length })}>{t("accept")}</button> : null}</div>
      </form> : <p className="text-sm text-muted">{t(q.can_reply ? "closed" : "notYours")}</p>}
      {auditor && q.sample_id && q.status !== "resolved" ? <Conclude question={q} turn={turn} /> : null}
    </div>
  </SidePanel>;
}

/** The auditor closes a measure of their sample: enough or not, and why (issue 816). */
function Conclude({ question: q, turn }: { question: AuditQuestion; turn: ReturnType<typeof useQuestionTurn> }) {
  const t = useTranslations("auditQuestions");
  const id = useId();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    turn.mutate({ kind: "accept", read: q.messages.length, conclusion: CONCLUSIONS.find((c) => c === data.get("conclusion")), note: String(data.get("note") ?? "") });
  };
  return <form onSubmit={submit} className="register-form">
    <fieldset><legend>{t("conclude")}</legend>
      {CONCLUSIONS.map((c) => <label key={c} className="radio"><input type="radio" name="conclusion" value={c} required />{t(`conclusion.${c}`)}</label>)}</fieldset>
    <label htmlFor={`${id}-note`}>{t("concludeNote")}</label>
    <textarea id={`${id}-note`} name="note" required maxLength={4000} rows={3} aria-describedby={`${id}-note-help`} />
    <p id={`${id}-note-help`} className="text-sm text-muted">{t("concludeHelp")}</p>
    <div className="form-actions"><button type="submit" className="dashboard-button" disabled={turn.isPending}>{t("concludeSend")}</button></div>
  </form>;
}

/** The questions about one measure, beside its record; an auditor asks from here. Nothing is shown to
 *  the organization until there is a question. */
export function MeasureQuestions({ orgId, frameworkKey, code, role }: { orgId: string; frameworkKey: string; code: string; role: Role }) {
  const t = useTranslations("auditQuestions");
  const heading = useId();
  const query = useAuditQuestions(orgId);
  const [open, setOpen] = useState<string | null>(null);
  const questions = (query.data ?? []).filter((q) => q.framework_key === frameworkKey && q.requirement_code === code);
  const shown = questions.find((q) => q.id === open);
  if (questions.length === 0 && role !== "auditor") return null;
  return <section className="row-section measure-questions" aria-labelledby={heading}>
    <h3 id={heading} className="measure-sheet-section">{t("title")}</h3>
    {query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : null}
    {questions.length > 0 ? <QuestionList questions={questions} onOpen={setOpen} bare /> : null}
    {role === "auditor" ? <AskQuestion orgId={orgId} frameworkKey={frameworkKey} code={code} /> : null}
    {shown ? <QuestionPanel question={shown} orgId={orgId} role={role} onClose={() => setOpen(null)} inPlace /> : null}
  </section>;
}

/** The auditor's button on a measure or in the dossier; the form opens at the side. */
export function AskQuestion({ orgId, frameworkKey, code }: { orgId: string; frameworkKey: string; code: string }) {
  const t = useTranslations("auditQuestions");
  const id = useId();
  const ask = useAskQuestion(orgId);
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    ask.mutate({ framework_key: frameworkKey, requirement_code: code, body: String(new FormData(e.currentTarget).get("body") ?? "") },
      { onSuccess: () => { setSent(true); setOpen(false); } });
  };
  return <div className="ask-question">
    <button type="button" className="dashboard-button" aria-label={t("askAbout", { code })} onClick={() => { ask.reset(); setSent(false); setOpen(true); }}>{t("ask")}</button>
    <span role="status" className="text-sm">{sent ? t("sent") : ""}</span>
    {open ? <SidePanel title={t("askAbout", { code })} description={t("askHelp")} onClose={() => setOpen(false)}>
      <form onSubmit={submit} className="register-form">
        <label htmlFor={`${id}-body`}>{t("question")}</label>
        <textarea id={`${id}-body`} name="body" required maxLength={4000} rows={6} />
        {ask.isError ? <ErrorMessage error={ask.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={ask.isPending}>{t("send")}</button></div>
      </form>
    </SidePanel> : null}
  </div>;
}

/** Mi trabajo: the questions this person can answer now; nothing when there are none. */
export function QuestionsToAnswer({ org }: { org: Membership }) {
  const t = useTranslations("auditQuestions");
  const query = useAuditQuestions(org.organization_id);
  const [open, setOpen] = useState<string | null>(null);
  const waiting = waitingForMe(query.data, org.role);
  const shown = query.data?.find((q) => q.id === open);
  if (query.isPending) return null;
  if (query.isError) return <Panel title={t("title")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  return <>
    {waiting.length > 0 ? <Panel title={t("title")}><QuestionList questions={waiting} onOpen={setOpen} /></Panel> : null}
    {shown ? <QuestionPanel question={shown} orgId={org.organization_id} role={org.role} onClose={() => setOpen(null)} /> : null}
  </>;
}
