"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useDraftClientAnswer } from "@/lib/api/ai";
import { type AnswerValue, type ClientQuestion as Question, type ClientQuestionnaire, type TopicRecords, useAnswerClientQuestion, useChooseTopic, VALUES } from "@/lib/api/client-questionnaires";
import { type Membership, orgClientQuestionnaire, orgMeasure, orgPolicy } from "@/lib/org";
import { announce } from "@atesta/ui/announcer";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { AiDraftResult } from "./ai-draft";
import { MeasureRow } from "./measure-sheet";
import { useDay } from "./record-facts";

const ONLY_TEXT = "text";
export type Draft = { value: string | null; text: string };
type Props = {
  org: Membership; questionnaire: ClientQuestionnaire; question: Question; number: number; records: Map<string, TopicRecords>;
  editable: boolean; /** Whether a draft by AI can be asked for. */ ai: boolean; open: boolean; drafts: Map<string, Draft>; onToggle: (open: boolean) => void; onAnswered: () => void;
};

/** One question of a client: closed, where it stands; open, the answer and where Grulla takes it from. */
export function ClientQuestion(props: Props) {
  const { question: q, number, open, onToggle } = props;
  const t = useTranslations("clientQuestionnaires");
  const said = q.answer ?? q.proposal;
  const row = useRef<HTMLDetailsElement>(null);
  const before = useRef(open);
  // Opened by the one before it: the person goes on from here.
  useEffect(() => {
    const own = row.current?.contains(document.activeElement);
    if (open && !before.current && !own) row.current?.querySelector("summary")?.focus();
    before.current = open;
  }, [open]);
  const words = (value: AnswerValue | null) => t(`values.${value ?? ONLY_TEXT}`);
  return <MeasureRow ref={row} className="client-question" code={q.reference || String(number)} title={q.text} open={open} onToggle={onToggle}
    state={said?.contradicted ? <span className="requirement-state"><Badge state="clientAnswerContradicted">{t("row.contradicted")}</Badge></span>
      : <span className="requirement-state">{q.answer ? <><Icon name="done" size={16} />{words(q.answer.value)}</>
        : q.proposal ? q.proposal.value ? t("row.proposed", { value: words(q.proposal.value) }) : t("row.draft") : t("row.blank")}</span>}>
    {open ? <Body {...props} /> : null}
  </MeasureRow>;
}

function Body({ org, questionnaire, question: q, records, editable, ai, drafts, onAnswered }: Props) {
  const t = useTranslations("clientQuestionnaires");
  const day = useDay();
  const format = useFormatter();
  const on = (at: string) => format.dateTime(new Date(at), { dateStyle: "medium" });
  const orgId = org.organization_id;
  const topics = q.topics.map((key) => records.get(key)).filter((r) => r !== undefined);
  const said = q.answer ?? q.proposal;
  return <div className="client-body">
    {editable ? <Answer key={JSON.stringify([q.answer?.answered_at, q.topics, q.topic_chosen, q.proposal?.source, q.proposal?.value, q.proposal?.text])} orgId={orgId} questionnaire={questionnaire} question={q} ai={ai} drafts={drafts} onAnswered={onAnswered} />
      : q.answer ? <div><p><strong>{t(`values.${q.answer.value ?? ONLY_TEXT}`)}</strong></p>{q.answer.text ? <p className="typed-lines">{q.answer.text}</p> : null}</div>
        : <p className="text-muted">{t("savedNothing")}</p>}
    <div className="client-why">
      {q.answer ? <p className="text-sm text-muted">{t("savedBy", { who: q.answer.answered_by ?? t("someoneGone"), date: on(q.answer.answered_at) })}</p> : null}
      {!q.answer && q.proposal ? <Source orgId={orgId} question={q} on={on} /> : null}
      {editable && !q.answer && !q.proposal ? <p className="text-sm">{t("nothing")}</p> : null}
      {said?.contradicted ? <p className="client-against"><Icon name="missing" size={18} />{t(q.answer ? "against" : "againstProposal")}</p> : null}
      {editable && !q.answer && q.reasons.length > 0 && !q.proposal?.value ? <div className="text-sm"><p>{t("noValue")}</p>
        <ul className="client-reasons">{q.reasons.map((r) => <li key={r}>{t(`reasons.${r}`, { details: format.list(q.details, { type: "conjunction" }) })}</li>)}</ul></div> : null}
      <Records orgId={orgId} topics={topics} day={day} open={said?.contradicted === true} />
      {editable ? <Topic orgId={orgId} questionnaire={questionnaire} question={q} /> : null}
    </div>
  </div>;
}

function Source({ orgId, question: q, on }: { orgId: string; question: Question; on: (at: string) => string }) {
  const t = useTranslations("clientQuestionnaires");
  const p = q.proposal!;
  return <p className="text-sm wrap-anywhere">{t(`source.${p.source}`, { client: p.before?.client ?? "", date: p.before ? on(p.before.answered_at) : "", question: p.before?.question ?? "" })}
    {p.cut ? <>{" "}{t("cut")}</> : null}{p.before ? <>{" "}<Link href={orgClientQuestionnaire(orgId, p.before.questionnaire_id)} className="text-link underline">{t("openBefore")}</Link></> : null}</p>;
}

function Answer({ orgId, questionnaire, question: q, ai, drafts, onAnswered }: { orgId: string; questionnaire: ClientQuestionnaire; question: Question; ai: boolean; drafts: Map<string, Draft>; onAnswered: () => void }) {
  const t = useTranslations("clientQuestionnaires");
  const id = useId();
  const save = useAnswerClientQuestion(orgId, questionnaire.id, q.id);
  const ask = useDraftClientAnswer(orgId, questionnaire.id, q.id);
  const box = useRef<HTMLTextAreaElement>(null);
  const said = q.answer ?? q.proposal;
  // An explanation needs no yes or no; any other question without a value waits for the person to choose one.
  const starts: Draft = { value: said?.value ?? (q.answer || q.reasons.includes("open_question") ? ONLY_TEXT : null), text: said?.text ?? "" };
  const [draft, setDraft] = useState(drafts.get(q.id) ?? starts);
  const change = (next: Draft) => { setDraft(next); drafts.set(q.id, next); };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const sent = drafts.get(q.id);
    save.mutate({ value: draft.value === ONLY_TEXT ? null : draft.value as AnswerValue, text: draft.text }, {
      onSuccess: () => {
        announce(t("saved"));
        if (drafts.get(q.id) !== sent) return; // typed while it was being saved: kept, and still here
        drafts.delete(q.id);
        if (!q.answer) onAnswered();
      },
    });
  };
  return <form onSubmit={submit} className="register-form client-answer">
    <fieldset><legend>{t("answer")}</legend>
      {[...VALUES, ONLY_TEXT].map((v) => <label key={v} className="radio"><input type="radio" name={`${id}-value`} value={v} required checked={draft.value === v} onChange={() => change({ ...draft, value: v })} />{t(`values.${v as AnswerValue}`)}</label>)}</fieldset>
    <label htmlFor={`${id}-text`}>{t("text")}</label>
    <textarea id={`${id}-text`} ref={box} rows={5} maxLength={4000} lang={questionnaire.lang} required={draft.value === ONLY_TEXT} value={draft.text} onChange={(e) => change({ ...draft, text: e.target.value })} />
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t(q.answer ? "saveOnly" : "saveNext")}</button>
      {ai ? <button type="button" className="dashboard-button" disabled={ask.isPending} onClick={() => ask.mutate()}>{t("aiAsk")}</button> : null}</div>
    {ai ? <AiDraftResult asked={ask} lang={questionnaire.lang}>{(made) => <button type="button" className="dashboard-button"
      onClick={() => { change({ ...draft, text: made.parts.map((p) => p.text).join("\n\n") }); ask.reset(); box.current?.focus(); }}>{t(draft.text ? "aiReplace" : "aiUse")}</button>}</AiDraftResult> : null}
  </form>;
}

/** What each topic has on record. Folded, unless it says otherwise than the answer. */
function Records({ orgId, topics, day, open }: { orgId: string; topics: TopicRecords[]; day: (iso: string) => string; open: boolean }) {
  const t = useTranslations("clientQuestionnaires");
  const unproved = topics.flatMap((r) => r.measures).filter((m) => m.implementation === "implemented" && m.doubts.length > 0).length;
  if (topics.length === 0) return null;
  return <>
    {unproved > 0 ? <p className="text-sm">{t("mayAsk", { count: unproved })}</p> : null}
    <details className="client-records" open={open}><summary>{t("records")}</summary>
      {topics.map((r) => <section key={r.key}><h4>{r.title_en}</h4>
        {r.measures.length + r.policies.length === 0 ? <p className="text-sm text-muted">{t("noRecords")}</p> : null}
        <ul>
          {r.measures.map((m) => <li key={`${m.framework_key}:${m.code}`}>
            <Link href={orgMeasure(orgId, m.framework_key, m.code)} className="text-link underline"><span className="requirement-code">{m.code}</span> <span lang={!m.title_en ? "es" : undefined}>{m.title_en ?? m.title_es}</span></Link>
            <span className="text-sm text-muted">{[m.framework_name, t(`states_measure.${m.implementation ?? "none"}`), ...[...m.against, ...m.doubts].map((f) => t(`flags.${f}`))].join(" · ")}</span></li>)}
          {r.policies.map((p) => <li key={p.id}><Link href={orgPolicy(orgId, p.id)} className="text-link underline">{t("policy", { title: p.title, version: p.version, date: day(p.approved_on) })}</Link></li>)}
        </ul>
        {r.reviewed_on ? <p className="text-sm text-muted">{t("reviewedOn", { date: day(r.reviewed_on) })}</p> : null}
        {r.checked_on ? <p className="text-sm text-muted">{t("checkedOn", { date: day(r.checked_on) })}</p> : null}
      </section>)}</details>
  </>;
}

const AUTO = "auto";
const NONE = "none";

function Topic({ orgId, questionnaire, question: q }: { orgId: string; questionnaire: ClientQuestionnaire; question: Question }) {
  const t = useTranslations("clientQuestionnaires");
  const id = useId();
  const choose = useChooseTopic(orgId, questionnaire.id, q.id);
  const nameOf = (x: ClientQuestionnaire["topics"][number]) => x.title_en;
  const found = questionnaire.topics.filter((x) => q.topics.includes(x.key)).map(nameOf).join(", ");
  return <div className="client-topic"><label htmlFor={id}>{t("topic")}</label>
    <select id={id} className="field" disabled={choose.isPending} value={!q.topic_chosen ? AUTO : q.topics[0] ?? NONE} aria-describedby={`${id}-help`}
      onChange={(e) => choose.mutate(e.target.value === AUTO ? null : e.target.value === NONE ? "" : e.target.value)}>
      <option value={AUTO}>{q.topic_chosen ? t("topicAuto") : t("topicFound", { topics: found || t("topicNoneFound") })}</option><option value={NONE}>{t("topicNone")}</option>
      {questionnaire.topics.map((x) => <option key={x.key} value={x.key}>{nameOf(x)}</option>)}</select>
    <span id={`${id}-help`} className="text-sm text-muted">{t("topicHelp")}</span>
    {choose.isError ? <ErrorMessage error={choose.error} /> : null}</div>;
}
