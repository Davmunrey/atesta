"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useMemo, useRef, useState } from "react";
import { MeasureLink } from "@/components/dossier-view";
import { InLanguage, type OutgoingLanguage, outgoing } from "@/components/outgoing";
import type { Dossier } from "@/lib/api/dossier";
import { saveDocument } from "@/lib/document";
import { hasRow, supportOf, useDossierText } from "@/lib/dossier-document";
import { draw, newSeed } from "@/lib/draw";
import { isoToday } from "@/lib/today";

const SUGGESTED = 10;
type Requirement = Dossier["requirements"][number];
type Drawn = { seed: string; measures: Requirement[] };

/** Whoever checks a copy draws their own measures from it (verifiable-dossier spec, issue 824). It happens here and after the
 *  signature was checked: whoever issued the copy could not know what would be asked. */
export function OwnSample({ dossier, organization, language }: { dossier: Dossier; organization: string; language: OutgoingLanguage }) {
  const t = useTranslations("verify.sample");
  const id = useId();
  const applies = useMemo(() => dossier.requirements.filter((r) => r.decision === "applies"), [dossier]);
  const [drawn, setDrawn] = useState<Drawn | null>(null);
  const latest = useRef(0);
  if (applies.length === 0) return null;
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const seed = String(data.get("seed") ?? "").trim() || newSeed();
    const turn = ++latest.current;
    const picked = new Set(await draw(applies.map((r) => r.code), Number(data.get("size")), seed));
    if (turn === latest.current) setDrawn({ seed, measures: applies.filter((r) => picked.has(r.code)) });
  };
  return <section className="verify-documents screen-only" aria-labelledby={`${id}-title`}>
    <h2 id={`${id}-title`}>{t("title")}</h2>
    <p>{t("help")}</p>
    <form onSubmit={(e) => void submit(e)} className="verify-draw">
      <span><label htmlFor={`${id}-size`}>{t("size")}</label>
        <input id={`${id}-size`} name="size" className="field" type="number" inputMode="numeric" required min={1} max={applies.length} defaultValue={Math.min(SUGGESTED, applies.length)} /></span>
      <span><label htmlFor={`${id}-seed`}>{t("seedField")}</label>
        <input id={`${id}-seed`} name="seed" className="field" maxLength={64} autoComplete="off" spellCheck={false} aria-describedby={`${id}-seed-help`} /></span>
      <button type="submit" className="button-primary">{t("draw")}</button>
      <p id={`${id}-seed-help`} className="text-sm text-muted">{t("seedHelp")}</p>
    </form>
    <div role="status">{drawn ? <p>{t("drawn", { count: drawn.measures.length, of: applies.length })} {t("seed")}: <code>{drawn.seed}</code></p> : null}</div>
    {drawn ? <>
      <InLanguage language={language}><ul className="dossier-list" lang={language}>{drawn.measures.map((r) => <Measure key={r.code} r={r} />)}</ul></InLanguage>
      <p><button type="button" className="dashboard-button" onClick={() => saveDocument(sampleFile(drawn, applies.length, dossier, organization, language), "docx")}>{t("save")}</button></p>
    </> : null}
  </section>;
}

function Measure({ r }: { r: Requirement }) {
  const t = useTranslations("readerSample");
  const text = useDossierText();
  return <li>{hasRow(r) ? <MeasureLink code={r.code} /> : r.code} <span lang={text.title(r) === r.title_en ? "en" : "es"}>{text.title(r)}</span>
    <span className="block text-sm text-muted">{t(`support.${supportOf(r)}`)} · {text.pieces(r)}</span></li>;
}

/** The list to work on, with room for what its reader checks. Made here, as everything on this page. */
function sampleFile({ seed, measures }: Drawn, of: number, d: Dossier, organization: string, language: OutgoingLanguage) {
  const t = outgoing(language);
  const title = (r: Requirement) => (language === "en" && r.title_en) || r.title_es;
  const table = { name: t("readerSample.sheet"), columns: [t("dossier.code"), t("dossier.measure"), t("readerSample.supportColumn"), t("readerSample.checked"), t("readerSample.enough")],
    rows: measures.map((r) => [r.code, title(r), t(`readerSample.support.${supportOf(r)}`), "", ""]) };
  return { name: `${t("readerSample.sheet")} ${organization}`, stamp: isoToday(), title: t("readerSample.sheet"), subtitle: `${organization} · ${d.framework_name}`, lang: language,
    notice: t("readerSample.how", { count: measures.length, of, seed }), notes: [], blocks: [{ kind: "table" as const, table }], sheets: [table], flat: table };
}
