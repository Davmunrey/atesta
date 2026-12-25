"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Icon } from "@atesta/ui/icons";
import { ASKED, type Asked, useQuestions } from "@/components/landing/rehearsal-story";

type Answer = "shown" | "missing";

/** A rehearsal anyone can answer (landing-legal amendment A9, issue 722): the sample company's four questions, in
 *  the console's own words. What is missing becomes a task, as in the product. The answers live in this
 *  component only: nothing is stored or sent, and there is no score. */
export function RehearsalTry() {
  const t = useTranslations("simulacro.try");
  const r = useTranslations("rehearsals");
  const { text, tasks } = useQuestions();
  const [answers, setAnswers] = useState<Partial<Record<Asked, Answer>>>({});
  const root = useRef<HTMLDivElement>(null);
  const missing = ASKED.filter((code) => answers[code] === "missing");
  const answered = ASKED.filter((code) => answers[code]).length;
  /** The button leaves with the answers, so the keyboard goes back to the first question. */
  const restart = () => { setAnswers({}); root.current?.querySelector("input")?.focus(); };
  return <div ref={root} className="rehearsal-try">
    {ASKED.map((code) => <fieldset key={code} className="story-choice">
      <legend><span className="lv-code">{code}</span> {text[code]}</legend>
      <div>{(["shown", "missing"] as const).map((answer) => <label key={answer}>
        <input type="radio" name={`rehearsal-${code}`} value={answer} checked={answers[code] === answer} onChange={() => setAnswers({ ...answers, [code]: answer })} />{r(`answer.${answer}`)}</label>)}</div>
    </fieldset>)}
    <div className="rehearsal-result" role="status">
      <p><strong>{t("progress", { answered, total: ASKED.length, missing: missing.length })}</strong></p>
      {missing.length > 0 ? <><p className="story-card-label">{t("plan")}</p>
        <ul>{missing.map((code) => <li key={code}><Icon name="plan" size={18} />{tasks[code]}</li>)}</ul></>
        : answered === ASKED.length ? <p>{t("clear")}</p> : null}
    </div>
    {answered > 0 ? <button type="button" className="landing-signin" onClick={restart}>{t("again")}</button> : null}
  </div>;
}
