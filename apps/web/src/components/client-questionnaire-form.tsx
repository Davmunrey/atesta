"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { COLUMNS, type QuestionnaireNames, type ReadSheet, type SheetChoice, useCreateClientQuestionnaire, useReadClientFile } from "@/lib/api/client-questionnaires";
import { MAX_IMPORT_BYTES } from "@/lib/api/imports";
import type { OutgoingLanguage } from "./outgoing";
import { refusedSheet } from "@/lib/import-file";
import { goTo } from "@/lib/navigation";
import { orgClientQuestionnaire } from "@/lib/org";
import type { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { fileSize } from "@atesta/ui/format";
import { LOCALE } from "@atesta/ui/i18n/locale";
import { Loading } from "@atesta/ui/page-frame";

const text = (form: HTMLFormElement, name: string) => String(new FormData(form).get(name) ?? "").trim();

/** Who asks, how it is called, by when, and the language Grulla proposes the texts in. */
export function NamesFields({ id, names, spoken = "en" }: { id: string; names?: QuestionnaireNames; spoken?: OutgoingLanguage }) {
  const t = useTranslations("clientQuestionnaires");
  return <>
    <span><label htmlFor={`${id}-client`}>{t("client")}</label>
      <input id={`${id}-client`} name="client" required maxLength={200} autoComplete="off" defaultValue={names?.client} /></span>
    <span><label htmlFor={`${id}-title`}>{t("name")}</label>
      <input id={`${id}-title`} name="title" required maxLength={200} autoComplete="off" defaultValue={names?.title} /></span>
    <div className="form-row client-names">
      <span><label htmlFor={`${id}-due`}>{t("dueOptional")}</label><input id={`${id}-due`} name="due" type="date" defaultValue={names?.due_on ?? ""} /></span>
      <span><label htmlFor={`${id}-lang`}>{t("lang")}</label>
        <select id={`${id}-lang`} name="lang" defaultValue={names?.lang ?? spoken}>{(["en", "es"] as const).map((l) => <option key={l} value={l}>{t(`langs.${l}`)}</option>)}</select></span>
    </div>
  </>;
}

export const namesOf = (form: HTMLFormElement): QuestionnaireNames => ({
  client: text(form, "client"), title: text(form, "title"), due_on: text(form, "due") || null, lang: text(form, "lang") as QuestionnaireNames["lang"],
});

/** A client's questionnaire comes in as its file, read before anything is recorded, or pasted. */
export function NewClientQuestionnaire({ orgId, spoken }: { orgId: string; spoken?: OutgoingLanguage }) {
  const t = useTranslations("clientQuestionnaires");
  const id = useId();
  const [way, setWay] = useState<"file" | "paste">("file");
  const [file, setFile] = useState<File | null>(null);
  const [refused, setRefused] = useState<ApiError | null>(null);
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set()); // sheets a person leaves out
  const [edited, setEdited] = useState<ReadonlySet<string>>(new Set()); // columns changed and not read again
  const read = useReadClientFile(orgId);
  const create = useCreateClientQuestionnaire(orgId);
  const [seen, setSeen] = useState<ReadSheet[]>([]); // the last reading that worked: a wrong row takes nothing away
  const taken = seen.filter((s) => s.questions > 0 && !left.has(s.name));
  const count = way === "file" ? taken.reduce((n, s) => n + s.questions, 0) : null;
  const stale = way === "file" && taken.some((s) => edited.has(s.name));

  const choose = (chosen: File | null) => {
    const problem = chosen ? refusedSheet(chosen) : null;
    setFile(chosen && !problem ? chosen : null);
    setRefused(problem);
    setLeft(new Set());
    setEdited(new Set());
    setSeen([]);
    read.reset();
    create.reset();
    if (chosen && !problem) read.mutate({ file: chosen }, { onSuccess: (r) => setSeen(r.sheets) });
  };
  const again = (choice: SheetChoice) => {
    const others = seen.filter((s) => s.name !== choice.name && "question" in s.columns).map(choiceOf);
    read.mutate({ file: file!, sheets: [...others, choice] }, { onSuccess: (r) => { setSeen(r.sheets); setEdited(new Set([...edited].filter((n) => n !== choice.name))); } });
  };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const names = namesOf(form);
    create.mutate(way === "file" ? { ...names, file: file!, sheets: taken.map(choiceOf) } : { ...names, questions: text(form, "questions") },
      { onSuccess: (made) => goTo(orgClientQuestionnaire(orgId, made.id)) });
  };
  return <form onSubmit={submit} className="register-form client-form">
    <NamesFields id={id} spoken={spoken} />
    <fieldset><legend>{t("way")}</legend>
      {(["file", "paste"] as const).map((w) => <label key={w} className="radio"><input type="radio" name="way" value={w} checked={way === w} onChange={() => { setWay(w); create.reset(); }} />{t(`ways.${w}`)}</label>)}</fieldset>
    {way === "paste" ? <span><label htmlFor={`${id}-questions`}>{t("questions")}</label>
      <textarea id={`${id}-questions`} name="questions" rows={8} required aria-describedby={`${id}-questions-help`} />
      <span id={`${id}-questions-help`} className="text-sm text-muted">{t("questionsHelp")}</span></span>
      : <>
        <span><label htmlFor={`${id}-file`}>{t("file")}</label>
          <input id={`${id}-file`} type="file" accept=".xlsx,.csv" required={!file} aria-describedby={`${id}-file-help`} disabled={create.isPending} onChange={(e) => choose(e.target.files?.[0] ?? null)} />
          <span id={`${id}-file-help`} className="text-sm text-muted">{t("fileHelp", { size: fileSize(LOCALE, MAX_IMPORT_BYTES) })}</span></span>
        {refused ? <ErrorMessage error={refused} /> : null}
        {read.isPending ? <Loading label={t("reading")} /> : null}
        {read.isError ? <ErrorMessage error={read.error} /> : null}
        {seen.map((s) => <Sheet key={`${s.name}:${s.header_row}:${s.headings}:${JSON.stringify(s.columns)}`} sheet={s} taken={!left.has(s.name)} busy={read.isPending || create.isPending}
          onTake={(on) => { const next = new Set(left); if (on) next.delete(s.name); else next.add(s.name); setLeft(next); }}
          onEdit={() => setEdited(new Set([...edited, s.name]))} onRead={again} />)}
      </>}
    {create.isError ? <ErrorMessage error={create.error} /> : null}
    {stale ? <p className="text-sm" role="status">{t("stale")}</p> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending || stale || (way === "file" && !!file && (read.isPending || count === 0))}>
      {create.isPending ? t("creating") : t("create", { count: count ?? 0 })}</button></div>
  </form>;
}

const choiceOf = (s: ReadSheet): SheetChoice => ({ name: s.name, header_row: s.header_row, columns: s.columns, headings: s.headings });

/** What Grulla would read from one sheet, and how to correct it. */
function Sheet({ sheet: s, taken, busy, onTake, onEdit, onRead }: {
  sheet: ReadSheet; taken: boolean; busy: boolean; onTake: (on: boolean) => void; onEdit: () => void; onRead: (choice: SheetChoice) => void;
}) {
  const t = useTranslations("clientQuestionnaires");
  const id = useId();
  const [columns, setColumns] = useState(s.columns);
  const [header, setHeader] = useState(s.header_row === null ? "" : String(s.header_row));
  const choice: SheetChoice = { name: s.name, header_row: header ? Number(header) : null, columns, headings: s.headings };
  const change = (role: (typeof COLUMNS)[number], value: string) => {
    const next = { ...columns };
    if (value === "") delete next[role]; else next[role] = Number(value);
    setColumns(next);
    onEdit();
  };
  return <section className="client-sheet" aria-label={s.name}>
    {s.questions > 0 ? <label className="checkbox"><input type="checkbox" checked={taken} disabled={busy} onChange={(e) => onTake(e.target.checked)} />{t("include", { name: s.name })}</label>
      : <h3>{s.name}</h3>}
    <p className="text-sm text-muted">{s.questions > 0 ? [t("found", { count: s.questions }), s.answered > 0 ? t("foundAnswered", { count: s.answered }) : null].filter(Boolean).join(" · ") : t("noneFound")}</p>
    {s.shown.length > 0 && taken ? <ol className="client-first" aria-label={t("first")}>{s.shown.slice(0, 3).map((q, i) => <li key={i}>{q.text}</li>)}</ol> : null}
    {taken && s.ticks ? <p className="text-sm">{t(s.columns.comment !== undefined ? "ticksComment" : "ticks")}</p> : null}
    {taken && s.sections.length > 0 ? <details><summary>{t("sections", { count: s.sections.length })}</summary>
      <ul className="client-first">{s.sections.map((line, i) => <li key={i}>{line}</li>)}</ul>
      <label className="checkbox"><input type="checkbox" checked={!s.headings} disabled={busy || columns.question === undefined} onChange={(e) => onRead({ ...choice, headings: !e.target.checked })} />{t("sectionsAsk")}</label></details> : null}
    <details><summary>{t("adjust")}</summary>
      <fieldset disabled={busy}><legend className="sr-only">{t("adjust")}</legend>
        <div className="import-fields">
          {COLUMNS.map((role) => <span key={role}><label htmlFor={`${id}-${role}`}>{t(`columns.${role}`)}</label>
            <select id={`${id}-${role}`} value={columns[role] ?? ""} onChange={(e) => change(role, e.target.value)}>
              <option value="">{t("noColumn")}</option>{s.titles.map((h) => <option key={h.index} value={h.index} disabled={COLUMNS.some((other) => other !== role && columns[other] === h.index)}>{h.label}</option>)}</select></span>)}
          <span><label htmlFor={`${id}-header`}>{t("headerRow")}</label>
            <input id={`${id}-header`} type="number" min={1} value={header} aria-describedby={`${id}-header-help`} onChange={(e) => { setHeader(e.target.value); onEdit(); }} /></span>
        </div>
        <p id={`${id}-header-help`} className="text-sm text-muted">{t("noHeader")}</p>
        <button type="button" className="dashboard-button" disabled={columns.question === undefined} onClick={() => onRead(choice)}>{t("readAgain")}</button>
      </fieldset></details>
  </section>;
}
