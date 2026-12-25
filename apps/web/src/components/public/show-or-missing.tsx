"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

export type Answer = "shown" | "missing";
export type Answers = Partial<Record<string, Answer>>;

/** Questions a visitor answers with the rehearsal's own two answers (A9, A10): whoever renders it holds the
 *  answers, and nothing is stored or sent. */
export function ShowOrMissing({ name, items, answers, onAnswer }: {
  name: string; items: { code: string; text: ReactNode; detail?: ReactNode }[]; answers: Answers; onAnswer: (code: string, answer: Answer) => void;
}) {
  const r = useTranslations("rehearsals");
  return items.map(({ code, text, detail }) => <fieldset key={code} className="story-choice">
    <legend><span className="lv-code">{code}</span> {text}{detail ? <span className="choice-detail">{detail}</span> : null}</legend>
    <div>{(["shown", "missing"] as const).map((answer) => <label key={answer}>
      <input type="radio" name={`${name}-${code}`} value={answer} checked={answers[code] === answer} onChange={() => onAnswer(code, answer)} />{r(`answer.${answer}`)}</label>)}</div>
  </fieldset>);
}
