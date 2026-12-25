"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import type { components } from "@/lib/api/schema";
import { type Start, useAnswerStart, useChooseFrameworks } from "@/lib/api/start-hooks";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Panel } from "@atesta/ui/page-frame";

type Framework = components["schemas"]["FrameworkSummary"];
type Question = Start["questions"][number];
const UNKNOWN = "unknown";

/**
 * The first thing a new organization sees (guided-start spec): a few plain questions, one at
 * a time, and then the frameworks that the answers propose, each with its reason and official
 * source. Every answer is saved as it is given; a person decides what to follow.
 */
export function GuidedStart({ orgId, start: initial, frameworks, underway, onLater, onDone }: {
  orgId: string; start: Start; frameworks: Framework[]; /** With a scope or an assessment. */ underway: string[]; onLater: () => void; onDone: () => void;
}) {
  const t = useTranslations("guidedStart");
  // The answer that opens a step carries it: the cached copy reaches this component a moment later.
  const [start, setStart] = useState(initial);
  const questions = start.questions;
  const firstOpen = questions.findIndex((q) => q.answer.length === 0);
  const [step, setStep] = useState(firstOpen === -1 ? questions.length : firstOpen);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);
  useEffect(() => { if (moved.current) heading.current?.focus(); }, [step]);
  const go = (to: number) => { moved.current = true; setStep(to); };
  const question = questions[step];
  return <Panel title={t("title")} description={question ? t("intro") : t("choiceIntro")} className="guided-start"
    actions={question ? <button type="button" className="dashboard-button" onClick={() => go(questions.length)}>{t("skip")}</button>
      : <button type="button" className="dashboard-button" onClick={onLater}>{t("later")}</button>}>
    {question
      ? <QuestionStep key={question.id} orgId={orgId} question={question} heading={heading} position={t("position", { step: step + 1, total: questions.length })}
          onBack={step > 0 ? () => go(step - 1) : undefined} onNext={(saved) => { setStart(saved); go(step + 1); }} />
      : <Choice orgId={orgId} start={start} frameworks={frameworks} today={[...new Set([...start.following, ...underway])]} heading={heading} onBack={() => go(questions.length - 1)} onDone={onDone} />}
  </Panel>;
}

function QuestionStep({ orgId, question: q, position, heading, onBack, onNext }: {
  orgId: string; question: Question; position: string; heading: React.RefObject<HTMLHeadingElement | null>; onBack?: () => void; onNext: (saved: Start) => void;
}) {
  const t = useTranslations("guidedStart");
  const english = useLocale() === "en";
  const save = useAnswerStart(orgId);
  const [chosen, setChosen] = useState<string[]>(q.answer);
  const id = useId();
  const alone = new Set([UNKNOWN, ...q.options.filter((o) => o.alone).map((o) => o.id)]);
  const options = [...q.options.map((o) => ({ id: o.id, label: english ? o.label_en : o.label_es })), { id: UNKNOWN, label: t("unknown") }];
  const toggle = (option: string) => setChosen((now) => !q.several || alone.has(option) ? (now.includes(option) && q.several ? [] : [option])
    : now.includes(option) ? now.filter((o) => o !== option) : [...now.filter((o) => !alone.has(o)), option]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (chosen.length > 0) save.mutate({ question: q.id, options: chosen }, { onSuccess: onNext });
  };
  return <form onSubmit={submit}>
    <p className="text-sm text-muted">{position}</p>
    <h3 ref={heading} tabIndex={-1} id={`${id}-q`}>{english ? q.title_en : q.title_es}</h3>
    <p id={`${id}-help`} className="text-muted">{english ? q.help_en : q.help_es}</p>
    <div role={q.several ? "group" : "radiogroup"} aria-labelledby={`${id}-q`} aria-describedby={`${id}-help`} className="start-options">
      {options.map((o) => <label key={o.id}><input type={q.several ? "checkbox" : "radio"} name={id} checked={chosen.includes(o.id)} onChange={() => toggle(o.id)} />{o.label}</label>)}
    </div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions">
      <button type="submit" className="button-primary" disabled={save.isPending || chosen.length === 0}>{t("next")}</button>
      {onBack ? <button type="button" className="dashboard-button" onClick={onBack}>{t("back")}</button> : null}
    </div>
  </form>;
}

function Choice({ orgId, start, frameworks, today, heading, onBack, onDone }: {
  orgId: string; start: Start; frameworks: Framework[]; today: string[]; heading: React.RefObject<HTMLHeadingElement | null>; onBack: () => void; onDone: () => void;
}) {
  const t = useTranslations("guidedStart");
  const english = useLocale() === "en";
  const save = useChooseFrameworks(orgId);
  const proposed = start.proposals;
  const rest = frameworks.filter((f) => f.requirements > 0 && !proposed.some((p) => p.framework_key === f.key));
  // What is followed today stays ticked and in sight: answering again must not drop it unnoticed.
  const kept = rest.filter((f) => today.includes(f.key));
  const others = rest.filter((f) => !today.includes(f.key));
  const [followed, setFollowed] = useState<string[]>([...proposed.map((p) => p.framework_key), ...kept.map((f) => f.key)]);
  const [date, setDate] = useState("");
  const [dated, setDated] = useState("");
  const id = useId();
  const labels = new Map(start.questions.flatMap((q) => q.options.map((o) => [`${q.id}:${o.id}`, english ? o.label_en : o.label_es])));
  const names = new Map([...proposed.map((p) => [p.framework_key, p.name] as const), ...rest.map((f) => [f.key, f.name] as const)]);
  const target = followed.includes(dated) ? dated : followed[0] ?? "";
  const toggle = (key: string) => setFollowed((now) => now.includes(key) ? now.filter((k) => k !== key) : [...now, key]);
  const box = (key: string, name: string, measures: number) => <label><input type="checkbox" checked={followed.includes(key)} onChange={() => toggle(key)} />
    <span>{name} <span className="text-sm text-muted">{t("measures", { count: measures })}</span></span></label>;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (followed.length > 0) save.mutate({ followed, audit_on: date || null, audit_framework: date ? target : null }, { onSuccess: onDone });
  };
  return <form onSubmit={submit}>
    <h3 ref={heading} tabIndex={-1}>{proposed.length > 0 ? t("proposed", { count: proposed.length }) : t("nothingProposed")}</h3>
    <p className="text-sm text-muted">{t("orientative")}</p>
    {proposed.length > 0 ? <ul className="start-proposals">{proposed.map((p) => <li key={p.framework_key}>
      {box(p.framework_key, p.name, p.measures)}
      <ul>{p.reasons.map((r) => <li key={`${r.question}:${r.option}`} className="text-sm">
        <span className="text-muted">{t("said", { answer: labels.get(`${r.question}:${r.option}`) ?? "" })}</span> {english ? r.reason_en : r.reason_es}{" "}
        <a href={r.source} target="_blank" rel="noopener" className="text-link underline">{english ? r.locator_en : r.locator_es}</a></li>)}</ul>
    </li>)}</ul> : null}
    {kept.length > 0 ? <><p className="font-medium">{t("kept", { count: kept.length })}</p>
      <ul className="framework-choice">{kept.map((f) => <li key={f.key}>{box(f.key, f.name, f.requirements)}</li>)}</ul></> : null}
    {start.to_find_out.length > 0 ? <div className="start-unknown"><p>{t("toFindOut")}</p>
      <ul className="dossier-list">{start.questions.filter((q) => start.to_find_out.includes(q.id)).map((q) => <li key={q.id}>{english ? q.title_en : q.title_es}</li>)}</ul></div> : null}
    {others.length > 0 ? <details className="row-section" open={proposed.length + kept.length === 0}><summary>{t("others", { count: others.length })}</summary>
      <ul className="framework-choice">{others.map((f) => <li key={f.key}>{box(f.key, f.name, f.requirements)}</li>)}</ul></details> : null}
    <div className="form-row register-form">
      <span><label htmlFor={`${id}-date`}>{t("date")}</label><input id={`${id}-date`} type="date" value={date} aria-describedby={`${id}-date-help`} onChange={(e) => setDate(e.target.value)} />
        <span id={`${id}-date-help`} className="text-sm text-muted">{t("dateHelp")}</span></span>
      {date && followed.length > 1 ? <span><label htmlFor={`${id}-for`}>{t("dateFor")}</label>
        <select id={`${id}-for`} value={target} onChange={(e) => setDated(e.target.value)}>{followed.map((k) => <option key={k} value={k}>{names.get(k)}</option>)}</select></span> : null}
    </div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <p className="text-sm text-muted">{t("changeLater")}</p>
    <div className="form-actions">
      <button type="submit" className="button-primary" disabled={save.isPending || followed.length === 0}>{t("follow", { count: followed.length })}</button>
      <button type="button" className="dashboard-button" onClick={onBack}>{t("back")}</button>
    </div>
  </form>;
}
