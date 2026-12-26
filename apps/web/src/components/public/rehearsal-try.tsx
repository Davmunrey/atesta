"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Icon } from "@atesta/ui/icons";
import { type Raised, useRaised } from "@/components/landing/rehearsal-story";
import fixture from "@/content/landing-fixture.json";
import { type Answers, ShowOrMissing } from "./show-or-missing";

const QUESTIONS = Object.entries(fixture.rehearsal.example.questions) as [string, Raised][];

/** A rehearsal anyone can answer (landing-legal amendments A9 and A10, issue 722): the sample company's four
 *  questions, in the console's own words. What is missing becomes a task, as in the product. The answers live
 *  in this component only: nothing is stored or sent, and there is no score. */
export function RehearsalTry() {
  const t = useTranslations("rehearsal.try");
  const { text, task } = useRaised();
  const [answers, setAnswers] = useState<Answers>({});
  const root = useRef<HTMLDivElement>(null);
  const missing = QUESTIONS.filter(([code]) => answers[code] === "missing");
  const answered = Object.keys(answers).length;
  /** The button leaves with the answers, so the keyboard goes back to the first question. */
  const restart = () => { setAnswers({}); root.current?.querySelector("input")?.focus(); };
  return <div ref={root} className="rehearsal-try">
    <ShowOrMissing name="rehearsal" items={QUESTIONS.map(([code, kind]) => ({ code, text: text(kind) }))} answers={answers} onAnswer={(code, answer) => setAnswers((before) => ({ ...before, [code]: answer }))} />
    <div className="rehearsal-result" role="status">
      <p><strong>{t("progress", { answered, total: QUESTIONS.length, missing: missing.length })}</strong></p>
      {missing.length > 0 ? <><p className="story-card-label">{t("plan")}</p>
        <ul>{missing.map(([code, kind]) => <li key={code}><Icon name="plan" size={18} />{task(kind, code)}</li>)}</ul></>
        : answered === QUESTIONS.length ? <p>{t("clear")}</p> : null}
    </div>
    {answered > 0 ? <button type="button" className="landing-signin" onClick={restart}>{t("again")}</button> : null}
  </div>;
}

/** The band that holds it, on /audit-rehearsal and on the page of the framework it rehearses. */
export function TrySection() {
  const t = useTranslations("rehearsal.try");
  const landing = useTranslations("landing");
  return <section id="try" className="page-band framework-split" aria-labelledby="try-title">
    <div className="page-band-copy">
      <h2 id="try-title" className="landing-h2">{t("title")}</h2>
      <p className="product-body">{t("body")}</p>
      <p className="lv-legend">{t("note")}</p>
      <p><span className="story-sample">{landing("sample")}</span></p>
    </div>
    <RehearsalTry />
  </section>;
}
