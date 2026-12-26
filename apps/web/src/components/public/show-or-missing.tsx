"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useEffect } from "react";

export type Answer = "shown" | "missing";
export type Answers = Partial<Record<string, Answer>>;

/** Questions a visitor answers with the rehearsal's own two answers (A9, A10): whoever renders it holds the
 *  answers, and nothing is stored or sent. An answer given before the page finished loading counts: the browser
 *  holds it, and `onAnswer` hears it once. */
export function ShowOrMissing({ name, items, answers, onAnswer }: {
  name: string; items: { code: string; text: ReactNode; detail?: ReactNode }[]; answers: Answers; onAnswer: (code: string, answer: Answer) => void;
}) {
  const r = useTranslations("rehearsals");
  useEffect(() => {
    for (const { code } of items) {
      const early = document.querySelector<HTMLInputElement>(`input[name="${name}-${code}"]:checked`);
      if (early) onAnswer(code, early.value as Answer);
    }
    // Once, when React takes over the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return items.map(({ code, text, detail }) => <fieldset key={code} className="story-choice">
    <legend><span className="lv-code">{code}</span> {text}{detail ? <span className="choice-detail">{detail}</span> : null}</legend>
    <div>{(["shown", "missing"] as const).map((answer) => <label key={answer}>
      <input type="radio" name={`${name}-${code}`} value={answer} checked={answers[code] === answer} onChange={() => onAnswer(code, answer)} />{r(`answer.${answer}`)}</label>)}</div>
  </fieldset>);
}
