"use client";

import { useFormatter, useMessages, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useState } from "react";
import { ANSWERS, type AnswerValue, type PublicAssessment, useAssessmentLink, useSubmitAnswers } from "@/lib/api/supplier-assessments";
import { ASSESSMENT_KEY, DRAFT_KEY } from "@/lib/supplier-link";
import { ApiError, messageKey } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LinkProblem } from "./public-header";

type Answer = { value: AnswerValue | null; comment: string; document_url: string };
type Draft = { token: string; full_name: string; email: string; answers: Answer[] };

/** This tab's storage; without it (disabled, full) the page still works, it only forgets on reload. */
const tab = {
  read(key: string): string | null {
    try { return window.sessionStorage.getItem(key); } catch { return null; }
  },
  write(key: string, value: string | null) {
    try {
      if (value === null) window.sessionStorage.removeItem(key); else window.sessionStorage.setItem(key, value);
    } catch { /* see above */ }
  },
};

/** The token arrives in the fragment (never sent to a server), leaves the address bar at once and
 * stays only in this tab, like the training link. */
export function captureAssessmentToken(): string | null {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (!token) return tab.read(ASSESSMENT_KEY);
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  tab.write(ASSESSMENT_KEY, token);
  return token;
}

/** What this tab had typed for this same link and the same number of questions. */
function savedDraft(token: string, questions: number): Draft {
  try {
    const draft = JSON.parse(tab.read(DRAFT_KEY) ?? "null") as Draft | null;
    if (draft?.token === token && draft.answers.length === questions) return draft;
  } catch { /* not a draft */ }
  return { token, full_name: "", email: "", answers: Array.from({ length: questions }, () => ({ value: null, comment: "", document_url: "" })) };
}

/** The supplier's page (supplier-assessment spec): no account; one submission, never shown again. */
export function SupplierAnswers() {
  const t = useTranslations("supplierLink");
  const errors = useTranslations();
  const messages = useMessages();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [sent, setSent] = useState(false);
  // Browser-only state (the fragment), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureAssessmentToken()), []);
  const link = useAssessmentLink(token ?? null);
  if (token === null) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || link.isPending) return <p role="status">{t("loading")}</p>;
  if (link.isError) {
    // A refused link (4xx) is the link's problem, not a form error: a malformed token reads as invalid.
    const error = link.error;
    if (!(error instanceof ApiError) || error.status >= 500 || error.status === 429) return <ErrorMessage error={error} />;
    return <LinkProblem title={t("unavailable")}>{errors(messageKey(error.status === 422 ? "compliance.assessment_link_invalid" : error.code, messages))}</LinkProblem>;
  }
  if (sent) return <section className="flex flex-col gap-4"><h1 className="page-title">{t("sentTitle")}</h1>
    <p role="status" className="notice"><Icon name="done" />{t("sent", { organization: link.data.organization_name })}</p></section>;
  return <AnswerForm token={token} assessment={link.data} onSent={() => { tab.write(DRAFT_KEY, null); setSent(true); }} />;
}

/** What is optional, folded so that a long questionnaire stays short. It starts open when it holds
 * something, and opens when a field inside is refused: a browser cannot point at a hidden field. */
function Extra({ label, filled, children }: { label: ReactNode; filled: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(filled);
  return <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)} onInvalidCapture={(e) => { e.currentTarget.open = true; }}><summary>{label}</summary>{children}</details>;
}

function AnswerForm({ token, assessment: a, onSent }: { token: string; assessment: PublicAssessment; onSent: () => void }) {
  const t = useTranslations("supplierLink");
  const v = useTranslations("assessments.values");
  const format = useFormatter();
  const id = useId();
  const submitAnswers = useSubmitAnswers();
  const [draft, setDraft] = useState(() => savedDraft(token, a.questions.length));
  const change = (next: Draft) => { setDraft(next); tab.write(DRAFT_KEY, JSON.stringify(next)); };
  const answer = (i: number, patch: Partial<Answer>) => change({ ...draft, answers: draft.answers.map((x, n) => n === i ? { ...x, ...patch } : x) });
  const answered = draft.answers.filter((x, i) => a.questions[i]!.kind === "open" ? x.comment.trim() !== "" : x.value !== null).length;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    submitAnswers.mutate({ token, full_name: draft.full_name, email: draft.email,
      answers: draft.answers.map((x, i) => ({ question: i + 1, value: x.value, comment: x.comment, document_url: x.document_url || null })) }, { onSuccess: onSent });
  }
  return <section className="supplier-answers">
    <h1 className="page-title">{a.title}</h1>
    <p>{t("from", { organization: a.organization_name })} {t("until", { date: format.dateTime(new Date(`${a.answer_by}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) })}</p>
    {a.intro ? <p className="action-text">{a.intro}</p> : null}
    <p className="text-sm text-muted">{t("privacy", { organization: a.organization_name })}</p>
    <form onSubmit={submit} aria-label={t("form")}>
      <p className="answer-progress"><span>{t("progress", { count: answered, questions: a.questions.length })}</span><progress value={answered} max={a.questions.length} aria-hidden="true" /></p>
      <ol className="supplier-questions">{a.questions.map((q, i) => {
        const x = draft.answers[i]!;
        const f = `${id}-${i}`;
        const explain = q.kind === "open" || x.value === "partial" || x.value === "not_applicable";
        const text = <><span className="tabular-nums">{i + 1}.</span> {q.text}</>;
        const which = <span className="sr-only">{t("ofQuestion", { number: i + 1 })}</span>;
        const comment = <textarea id={`${f}-comment`} rows={q.kind === "open" ? 4 : 2} maxLength={2000} required={explain} value={x.comment} onChange={(e) => answer(i, { comment: e.target.value })}
          aria-describedby={q.kind === "open" && q.help ? `${f}-help` : undefined} />;
        return <li key={i}>
          {q.topic && q.topic !== a.questions[i - 1]?.topic ? <h2>{q.topic}</h2> : null}
          {q.kind === "control" ? <fieldset aria-describedby={q.help ? `${f}-help` : undefined}><legend>{text}</legend>
            {q.help ? <p id={`${f}-help`} className="text-sm text-muted">{q.help}</p> : null}
            <div className="answer-options">{ANSWERS.map((value) => <label key={value}><input type="radio" name={f} value={value} required checked={x.value === value} onChange={() => answer(i, { value })} />{v(value)}</label>)}</div>
          </fieldset> : <><label htmlFor={`${f}-comment`} className="supplier-question">{text}</label>{q.help ? <p id={`${f}-help`} className="text-sm text-muted">{q.help}</p> : null}</>}
          {explain ? <>{q.kind === "control" ? <label htmlFor={`${f}-comment`}>{t(x.value === "partial" ? "explainPartial" : "explainNotApplicable")}{" "}{which}</label> : null}{comment}</> : null}
          <Extra key={String(explain)} filled={x.document_url !== "" || (!explain && x.comment !== "")} label={<>{t(explain ? "addDocument" : "addExtra")}{" "}{which}</>}>
            {explain ? null : <><label htmlFor={`${f}-comment`}>{t("comment")}{" "}{which}</label>{comment}</>}
            <label htmlFor={`${f}-url`}>{t("document")}</label>
            <input id={`${f}-url`} type="url" pattern="https://.+" maxLength={2000} value={x.document_url} onChange={(e) => answer(i, { document_url: e.target.value })} />
          </Extra>
        </li>;
      })}</ol>
      <h2>{t("who")}</h2>
      <label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} required maxLength={200} autoComplete="name" value={draft.full_name} onChange={(e) => change({ ...draft, full_name: e.target.value })} />
      <label htmlFor={`${id}-email`}>{t("email")}</label><input id={`${id}-email`} type="email" required maxLength={320} autoComplete="email" value={draft.email} onChange={(e) => change({ ...draft, email: e.target.value })} />
      <p className="text-sm text-muted">{t("once")}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={submitAnswers.isPending}>{t("send")}</button></div>
      {submitAnswers.isError ? <ErrorMessage error={submitAnswers.error} /> : null}
    </form>
  </section>;
}
