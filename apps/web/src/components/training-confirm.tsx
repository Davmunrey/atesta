"use client";

import { useFormatter, useMessages, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, type RefObject, useEffect, useId, useRef, useState } from "react";
import { ApiError, messageKey } from "@atesta/ui/api-error";
import { type Acknowledged, type TrainingLink, useAcknowledge, useTrainingLink } from "@/lib/api/routines";
import { TRAINING_DRAFT_KEY, TRAINING_KEY } from "@/lib/employee-link";
import { captureLinkToken, tab } from "@/lib/tab-link";
import { ErrorMessage } from "@atesta/ui/error-message";
import { InLanguage } from "./outgoing";
import { PolicyDocument } from "./policy-document";
import { LinkProblem } from "./public-header";
import { Icon } from "@atesta/ui/icons";

/** The public training page (recorded-routines and employee-training specs). No account and no cookie. */
export const captureTrainingToken = (): string | null => captureLinkToken(TRAINING_KEY);

export function TrainingConfirm() {
  const t = useTranslations("trainingLink");
  const errors = useTranslations();
  const messages = useMessages();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  // Browser-only state (the fragment), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureTrainingToken()), []);
  const link = useTrainingLink(token ?? null);
  if (token === null) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || link.isPending) return <p role="status">{t("loading")}</p>;
  if (link.isError) {
    // A refused link (4xx) is the link's problem, not a form error: a malformed token reads as invalid.
    const error = link.error;
    if (!(error instanceof ApiError) || error.status >= 500 || error.status === 429) return <ErrorMessage error={error} />;
    return <LinkProblem title={t("unavailable")}>{errors(messageKey(error.status === 422 ? "compliance.training_link_invalid" : error.code, messages))}</LinkProblem>;
  }
  const language = link.data.lang;
  return <InLanguage language={language}><div lang={language}><Training token={token} campaign={link.data} /></div></InLanguage>;
}

type Guide = TrainingLink["guides"][number];
type Policy = TrainingLink["policies"][number];
type Part = { kind: "guide"; guide: Guide } | { kind: "policy"; policy: Policy } | { kind: "material"; url: string };
type Answers = Record<string, (number | null)[]>;

const partsOf = (c: TrainingLink): Part[] => [
  ...c.guides.map((guide) => ({ kind: "guide" as const, guide })),
  ...c.policies.map((policy) => ({ kind: "policy" as const, policy })),
  ...(c.material_url ? [{ kind: "material" as const, url: c.material_url }] : []),
];

/** Where this tab was in this same training, so a reload loses no answer. */
function savedDraft(token: string, c: TrainingLink, last: number): { at: number; answers: Answers } {
  const answers: Answers = Object.fromEntries(c.guides.map((g) => [g.key, g.questions.map(() => null)]));
  try {
    const draft = JSON.parse(tab.read(TRAINING_DRAFT_KEY) ?? "null") as { token: string; at: number; answers: Answers } | null;
    if (draft?.token === token && draft.at >= 0 && draft.at <= last && c.guides.every((g) => draft.answers[g.key]?.length === g.questions.length)) return { at: draft.at, answers: draft.answers };
  } catch { /* not a draft */ }
  return { at: 0, answers };
}

/** What the employee reads, in the language their organization chose for it (english-only spec): one part at a time,
 *  each guide with its questions, and at the end what they send. */
function Training({ token, campaign: c }: { token: string; campaign: TrainingLink }) {
  const t = useTranslations("trainingLink");
  const format = useFormatter();
  const acknowledge = useAcknowledge();
  const parts = partsOf(c);
  const onlyMaterial = parts.length === 1 && parts[0]!.kind === "material";
  const last = onlyMaterial ? 0 : parts.length; // the material alone needs no steps: its link and the form are one page
  const [draft] = useState(() => savedDraft(token, c, last));
  const [at, setAt] = useState(draft.at);
  const [answers, setAnswers] = useState(draft.answers);
  const finished = c.completed || acknowledge.data?.passed === true;
  useEffect(() => tab.write(TRAINING_DRAFT_KEY, finished ? null : JSON.stringify({ token, at, answers })), [token, at, answers, finished]);
  const heading = useRef<HTMLHeadingElement>(null);
  const [moved, setMoved] = useState(false);
  // A new part starts at its heading, for the eye and for a screen reader; not when the page opens.
  useEffect(() => { if (moved) { heading.current?.focus(); heading.current?.scrollIntoView({ block: "start" }); } }, [at, moved]);
  const go = (to: number) => { setMoved(true); setAt(to); };
  const day = format.dateTime(new Date(`${c.closes_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" });
  const report = c.report_token ? <p className="text-sm">{t.rich("report", { link: (text) => <a className="text-link underline" href={`/report#token=${c.report_token}`}>{text}</a> })}</p> : null;
  const top = <h1 className="page-title">{c.title}</h1>;

  if (c.completed) return <section className="training-page">{top}<Done>{t("completed")}</Done>{report}</section>;
  const result = acknowledge.data;
  if (result?.passed) return <section className="training-page">{top}
    <Done>{!result.recorded ? t("already") : result.total > 0 ? t("passed", { correct: result.correct, questions: result.total }) : t("done")}</Done>
    {result.recorded && result.total > 0 ? <Review result={result} guides={c.guides} answers={answers} /> : null}{report}</section>;
  if (result) return <section className="training-page">{top}
    <h2 className="training-part" tabIndex={-1} ref={focused}>{t("failedTitle", { correct: result.correct, questions: result.total })}</h2>
    <p>{t("failed")}</p><Review result={result} guides={c.guides} answers={answers} />
    <div className="form-actions"><button type="button" className="button-primary" onClick={() => {
      // What was right stays; what was wrong is asked again.
      const wrong = new Set(result.review.filter((r) => !r.right).map((r) => `${r.guide}:${r.question}`));
      setAnswers((now) => Object.fromEntries(Object.entries(now).map(([key, list]) => [key, list.map((a, i) => wrong.has(`${key}:${i}`) ? null : a)])));
      acknowledge.reset(); go(0);
    }}>{t("retry")}</button></div></section>;

  const send = (full_name: string | null, email: string | null) => acknowledge.mutate({ token, full_name, email, answers: answers as Record<string, number[]> });
  const part = parts[at];
  return <section className="training-page">
    {top}
    {at === 0 ? <div className="training-lead">
      <p>{t("from", { organization: c.organization })} {c.minutes > 0 ? <>{t("minutes", { count: c.minutes })} </> : null}{t("until", { date: day })}</p>
      {c.person ? <p className="text-sm text-muted">{t("forPerson", { name: c.person.full_name })}</p> : null}
    </div> : null}
    {last > 0 ? <p className="answer-progress"><span>{at === last ? t("lastPart") : t("part", { number: at + 1, parts: last })}</span><progress value={at} max={last} aria-hidden="true" /></p> : null}
    {at < last && part?.kind === "guide" ? <GuidePart key={part.guide.key} guide={part.guide} heading={heading} answers={answers[part.guide.key]!}
      onAnswer={(q, a) => setAnswers((now) => ({ ...now, [part.guide.key]: now[part.guide.key]!.map((x, i) => i === q ? a : x) }))}
      onBack={at > 0 ? () => go(at - 1) : null} onNext={() => go(at + 1)} /> : null}
    {at < last && part?.kind === "policy" ? <Step key={at} onBack={at > 0 ? () => go(at - 1) : null} onNext={() => go(at + 1)}>
      <h2 className="training-part" tabIndex={-1} ref={heading}>{part.policy.title}</h2>
      <p className="text-sm text-muted">{t("policyVersion", { version: part.policy.version })}</p>
      <PolicyDocument body={part.policy.body} /><MustCheck label={t("readPolicy")} />
    </Step> : null}
    {at < last && part?.kind === "material" ? <Step key={at} onBack={at > 0 ? () => go(at - 1) : null} onNext={() => go(at + 1)}>
      <h2 className="training-part" tabIndex={-1} ref={heading}><a href={part.url} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("material")}</a></h2>
      <MustCheck label={t("read")} />
    </Step> : null}
    {at === last ? <Finish campaign={c} heading={onlyMaterial ? null : heading} pending={acknowledge.isPending} error={acknowledge.isError ? acknowledge.error : null}
      onBack={onlyMaterial ? null : () => go(at - 1)} onSend={send} /> : null}
    {at === last ? report : null}
  </section>;
}

/** One function for every render: an inline one would take the focus back each time. */
const focused = (node: HTMLElement | null) => node?.focus();

function Done({ children }: { children: ReactNode }) {
  return <p role="status" className="notice" tabIndex={-1} ref={focused}><Icon name="done" />{children}</p>;
}

function MustCheck({ label }: { label: string }) {
  const id = useId();
  return <span className="checkbox-row"><input id={id} type="checkbox" required /><label htmlFor={id}>{label}</label></span>;
}

function Step({ onBack, onNext, children }: { onBack: (() => void) | null; onNext: () => void; children: ReactNode }) {
  const t = useTranslations("trainingLink");
  return <form className="training-step" onSubmit={(e) => { e.preventDefault(); onNext(); }}>{children}
    <div className="form-actions"><button type="submit" className="button-primary">{t("next")}</button>
      {onBack ? <button type="button" className="dashboard-button" onClick={onBack}>{t("back")}</button> : null}</div>
  </form>;
}

function GuidePart({ guide: g, heading, answers, onAnswer, onBack, onNext }: {
  guide: Guide; heading: RefObject<HTMLHeadingElement | null>; answers: (number | null)[];
  onAnswer: (question: number, answer: number) => void; onBack: (() => void) | null; onNext: () => void;
}) {
  const t = useTranslations("trainingLink");
  const id = useId();
  return <Step onBack={onBack} onNext={onNext}>
    <h2 className="training-part" tabIndex={-1} ref={heading}>{g.title}</h2>
    <p>{g.summary}</p>
    <ul className="training-points">{g.points.map((p) => <li key={p}>{p}</li>)}</ul>
    <section className="training-example" aria-labelledby={`${id}-example`}>
      <h3 id={`${id}-example`}>{t("example")}: {g.example.title}</h3>
      <p>{g.example.story}</p><p><strong>{g.example.lesson}</strong></p>
    </section>
    <h3>{t("questions")}</h3>
    <ol className="training-questions">{g.questions.map((q, i) => <li key={q.text}><fieldset><legend>{i + 1}. {q.text}</legend>
      <div className="training-options">{q.options.map((o, n) => <label key={o}><input type="radio" name={`${id}-${i}`} value={n} required checked={answers[i] === n} onChange={() => onAnswer(i, n)} /><span>{o}</span></label>)}</div>
    </fieldset></li>)}</ol>
  </Step>;
}

/** Who confirms, unless their own link already says it, and sending it. */
function Finish({ campaign: c, heading, pending, error, onBack, onSend }: {
  campaign: TrainingLink; heading: RefObject<HTMLHeadingElement | null> | null; pending: boolean; error: Error | null;
  onBack: (() => void) | null; onSend: (name: string | null, email: string | null) => void;
}) {
  const t = useTranslations("trainingLink");
  const ids = { name: useId(), email: useId(), title: useId() };
  const alone = heading === null;
  const questions = c.guides.length > 0;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    onSend(c.person ? null : String(data.get("full_name") ?? ""), c.person ? null : String(data.get("email") ?? ""));
  }
  return <>
    {alone ? <p><a href={c.material_url ?? undefined} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("material")}</a></p>
      : <h2 id={ids.title} className="training-part" tabIndex={-1} ref={heading}>{t("lastPart")}</h2>}
    {alone && c.person === null ? <p className="text-muted">{t("intro")}</p> : null}
    {alone ? null : <p>{t(questions ? "finishIntro" : "finishRead")}</p>}
    <form onSubmit={submit} className="routine-form" aria-label={t("heading")}>
      {c.person ? null : <>
        <span><label htmlFor={ids.name}>{t("name")}</label><input id={ids.name} name="full_name" required maxLength={200} autoComplete="name" /></span>
        <span><label htmlFor={ids.email}>{t("email")}</label><input id={ids.email} name="email" type="email" required maxLength={320} autoComplete="email" /></span>
      </>}
      {alone ? <span className="routine-form-wide"><MustCheck label={t("read")} /></span> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{t(questions ? "send" : "confirm")}</button>
        {onBack ? <button type="button" className="dashboard-button" onClick={onBack}>{t("back")}</button> : null}</div>
      {error ? <ErrorMessage error={error} /> : null}
    </form>
  </>;
}

/** Each question with what they answered and why; the wrong ones first, which are what they came to read. */
function Review({ result, guides, answers }: { result: Acknowledged; guides: Guide[]; answers: Answers }) {
  const t = useTranslations("trainingLink");
  const rows = result.review.flatMap((r) => {
    const question = guides.find((g) => g.key === r.guide)?.questions[r.question];
    const chosen = answers[r.guide]?.[r.question];
    return question ? [{ ...r, text: question.text, chosen: chosen === null || chosen === undefined ? "" : question.options[chosen] }] : [];
  });
  return <section className="training-review" aria-label={t("review")}><h3>{t("review")}</h3>
    <ul>{[...rows].sort((a, b) => Number(a.right) - Number(b.right)).map((r) => <li key={`${r.guide}:${r.question}`}>
      <p className="training-verdict" data-right={r.right}><Icon name={r.right ? "done" : "missing"} size={18} />{t(r.right ? "right" : "wrong")}</p>
      <p><strong>{r.text}</strong></p><p className="text-muted">{r.chosen}</p><p>{r.why}</p>
    </li>)}</ul>
  </section>;
}
