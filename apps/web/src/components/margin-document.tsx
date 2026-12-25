"use client";

import { useTranslations } from "next-intl";
import { Fragment, type ReactNode } from "react";
import type { DocumentMeasure, MarginNote, Sentence } from "@/lib/rehearsal-margin";
import { ControlEvidence, ControlResult } from "./control-record";
import { AssessmentState } from "./measure-sheet";

/** A measure's page of the dossier with the auditor's objections in its margin (queue spec, part 3).
 *  The page is cut into rows after each sentence objected to, so on a phone the objection follows it. */
export function MarginDocument({ measure: m, notes, note }: { measure: DocumentMeasure; notes: MarginNote[]; note: (n: MarginNote) => ReactNode }) {
  const t = useTranslations("dossier");
  const r = useTranslations("rehearsals");
  const mark = (is: (s: Sentence) => boolean, text: ReactNode) => {
    const found = notes.filter((n) => is(n.sentence));
    return found.length === 0 ? text : <><mark className="margin-mark">{text}</mark>{found.map((n) =>
      <span key={n.number} className="margin-number"><span className="sr-only">{r("objection")} </span>{n.number}</span>)}</>;
  };
  const row = (key: string, page: ReactNode, beside: MarginNote[]) => <div key={key} className="margin-row">
    <div className="margin-page">{page}</div>
    {beside.length > 0 ? <ul className="margin-notes">{beside.map(note)}</ul> : null}
  </div>;
  const control = (c: DocumentMeasure["controls"][number], i: number) => {
    const here = notes.filter((n) => n.sentence.at !== "declaration" && n.sentence.control === i);
    const onResult = here.filter((n) => n.sentence.at === "result");
    const ends = [...new Set(here.flatMap((n) => n.sentence.at === "evidence" ? [n.sentence.piece + 1] : []))].sort((a, b) => a - b);
    if (ends.length === 0 || ends.at(-1)! < c.evidence.length) ends.push(Math.max(c.evidence.length, 1));
    const result = <>{i === 0 ? <h3>{r("shownBy")}</h3> : null}<ControlResult c={c} mark={(text) => mark((s) => s.at === "result" && s.control === i, text)} /></>;
    return <Fragment key={c.key}>
      {onResult.length > 0 ? row("result", <div className="dossier-control">{result}</div>, onResult) : null}
      {ends.map((to, k) => row(`${to}`, <div className="dossier-control">
        {k === 0 && onResult.length === 0 ? result : null}
        <ControlEvidence c={c} from={ends[k - 1] ?? 0} to={to} mark={(piece, text) => mark((s) => s.at === "evidence" && s.control === i && s.piece === piece, text)} />
      </div>, here.filter((n) => n.sentence.at === "evidence" && n.sentence.piece === to - 1)))}
    </Fragment>;
  };
  return <div className="margin-document">
    {row("declaration", <>
      <h3>{r("declared")}</h3>
      <p>{mark((s) => s.at === "declaration", m.decision === "not_applicable" ? t("decisions.not_applicable")
        : <AssessmentState state={(m.implementation as "implemented" | null) ?? "pending"} />)}</p>
      {m.justification ? <p>{m.justification}</p> : null}
      {m.has_evidence && m.controls.every((c) => c.evidence.length === 0) ? <p className="text-sm text-muted">{t("citedOnly")}</p> : null}
    </>, notes.filter((n) => n.sentence.at === "declaration"))}
    {m.controls.map(control)}
  </div>;
}
