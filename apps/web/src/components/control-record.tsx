"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import type { Dossier } from "@/lib/api/dossier";
import { useDossierText } from "@/lib/dossier-document";

type Control = Dossier["requirements"][number]["controls"][number];

/** One control as the dossier prints it: its result, then its evidence. */
export function ControlRecord({ c, period }: { c: Control; period: Dossier["period"] }) {
  return <div className="dossier-control"><ControlResult c={c} period={period} /><ControlEvidence c={c} /></div>;
}

type Mark<A extends unknown[]> = (...about: [...A, ReactNode]) => ReactNode;

/** Apart from the evidence, because an audit rehearsal reads the same words with an objection
 *  between them (queue spec, part 3). `mark` wraps the sentence that it objects to. */
export function ControlResult({ c, period = null, mark = (text) => text }: { c: Control; period?: Dossier["period"]; mark?: Mark<[]> }) {
  const text = useDossierText();
  const lines = [text.readings(c, period), text.reviewer(c), text.rationale(c), text.citation(c)].filter((x) => x !== null);
  return <>
    <p><strong>{text.title(c)}</strong> · {mark(text.control(c))}</p>
    {lines.map((x) => <p key={x} className="text-sm">{x}</p>)}
  </>;
}

/** The pieces from one to another, all of them unless told otherwise. */
export function ControlEvidence({ c, from = 0, to = Infinity, mark = (_, text) => text }: { c: Control; from?: number; to?: number; mark?: Mark<[number]> }) {
  const t = useTranslations("dossier");
  const text = useDossierText();
  const more = to >= c.evidence.length ? text.more(c) : null;
  return <>
    {c.evidence.length === 0 ? <p className="text-sm text-muted">{mark(0, t("noEvidence"))}</p>
      : <ul className="dossier-list">{c.evidence.map((e, i) => i < from || i >= to ? null : <li key={i}>
        <span className="text-sm text-muted">{text.day(e.collected_at)} · {t(`sources.${e.source_type}`)}{e.recorded_by ? ` · ${text.who(e.recorded_by)}` : ""}</span>
        <span className="block">{mark(i, <strong>{e.title}</strong>)}. {e.statement ?? text.file(e)}</span>
        {e.reference_url ? <a href={e.reference_url} className="text-link underline text-sm" rel="noopener noreferrer" target="_blank">{e.reference_url}</a> : null}
      </li>)}</ul>}
    {more ? <p className="text-sm text-muted">{more}</p> : null}
  </>;
}
