"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import starter from "@/content/supplier-questionnaire-starter.json";
import { MAX_QUESTIONS, type Question, type Questionnaire, useQuestionnaire, useSaveQuestionnaire } from "@/lib/api/supplier-assessments";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgQuestionnaire, orgQuestionnaires, orgSuppliers } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";

type Draft = Question & { key: number };
const WEIGHTS = [1, 2, 3] as const;
const EMPTY: Question = { kind: "control", text: "", help: "", topic: "", weight: 1 };

/** Writes a new questionnaire or edits one; each save is a version (supplier-assessment spec). */
export function QuestionnaireView({ org, questionnaireId }: { org: Membership; questionnaireId: string | null }) {
  const t = useTranslations("questionnaires");
  const s = useTranslations("routines.suppliers");
  const orgId = org.organization_id;
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: s("title"), href: orgSuppliers(orgId) }, { label: t("title"), href: orgQuestionnaires(orgId) }];
  if (questionnaireId === null) {
    return <div className="panel-grid"><PageHeader crumbs={[...crumbs, { label: t("new") }]} title={t("new")} description={t("newHelp")} />
      {canReviewControls(org.role) ? <Editor orgId={orgId} saved={null} /> : <Panel><p>{t("adminsOnly")}</p></Panel>}</div>;
  }
  return <Saved org={org} id={questionnaireId} crumbs={crumbs} />;
}

function Saved({ org, id, crumbs }: { org: Membership; id: string; crumbs: { label: string; href?: string }[] }) {
  const t = useTranslations("questionnaires");
  const a = useTranslations("assessments");
  const query = useQuestionnaire(org.organization_id, id);
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const q = query.data;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: q.title }]} title={q.title} description={t(q.retired ? "retiredHelp" : "savedHelp")} />
    {canReviewControls(org.role) ? <Editor key={id} orgId={org.organization_id} saved={q} />
      : <Panel title={t("questions")}>{q.intro ? <p className="action-text">{q.intro}</p> : null}
        <ol className="answer-list">{q.questions.map((x, i) => <li key={i}><p className="answer-question"><span className="tabular-nums">{i + 1}.</span> {x.text} {x.kind === "control" && x.weight && x.weight > 1 ? <span className="tag">{a(`weights.${x.weight}`)}</span> : null}</p>
          {x.help ? <p className="text-sm text-muted">{x.help}</p> : null}</li>)}</ol></Panel>}
  </div>;
}

function Editor({ orgId, saved }: { orgId: string; saved: Questionnaire | null }) {
  const t = useTranslations("questionnaires");
  const a = useTranslations("assessments");
  const id = useId();
  const next = useRef(saved?.questions.length ?? 1);
  const keyed = (questions: Question[]): Draft[] => questions.map((q) => ({ ...q, key: next.current++ }));
  const [title, setTitle] = useState(saved?.title ?? "");
  const [intro, setIntro] = useState(saved?.intro ?? "");
  const [questions, setQuestions] = useState<Draft[]>(() => (saved ? saved.questions : [EMPTY]).map((q, key) => ({ ...EMPTY, ...q, key })));
  const [dirty, setDirty] = useState(false);
  const version = useRef(saved?.versions ?? 0); // what this text was typed over, whatever is read again later
  const list = useRef<HTMLOListElement>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(saved ? null : 0); // one question is edited at a time
  const [blank, setBlank] = useState<number | null>(null);
  const save = useSaveQuestionnaire(orgId, saved?.id ?? null);
  const noControl = questions.every((q) => q.kind === "open");
  const unsaved = useRef(false); // read at the moment of leaving: saving a new questionnaire navigates at once
  useEffect(() => { // closing the tab would lose what was typed
    const warn = (e: BeforeUnloadEvent) => { if (unsaved.current) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  useEffect(() => { // a question added or moved keeps the keyboard with it
    if (focus === null) return;
    const row = list.current?.querySelector(`[data-question="${focus}"]`);
    (row?.querySelector<HTMLElement>("textarea") ?? row?.querySelector<HTMLElement>("button"))?.focus();
  }, [focus, questions, open]);
  const change = (update: () => void) => { update(); unsaved.current = true; setDirty(true); setFocus(null); setBlank(null); if (!save.isIdle) save.reset(); };
  const edit = (key: number, patch: Partial<Question>) => change(() => setQuestions((all) => all.map((q) => q.key === key ? { ...q, ...patch } : q)));
  function move(index: number, by: -1 | 1) {
    change(() => setQuestions((all) => {
      const out = [...all];
      [out[index], out[index + by]] = [out[index + by]!, out[index]!];
      return out;
    }));
  }
  function add() {
    const [draft] = keyed([{ ...EMPTY, topic: questions.at(-1)?.topic ?? "" }]);
    change(() => setQuestions((all) => [...all, draft!]));
    setOpen(draft!.key);
    setFocus(draft!.key);
  }
  function remove(index: number) {
    const rest = questions.filter((_, i) => i !== index);
    change(() => setQuestions(rest));
    setOpen(null);
    setFocus(rest[Math.min(index, rest.length - 1)]!.key); // the keyboard goes to the question that takes its place
  }
  function start(locale: "es" | "en") {
    const s = starter[locale];
    change(() => { setTitle(s.title); setIntro(s.intro); setQuestions(keyed(s.questions.map((q) => ({ ...EMPTY, ...q }) as Question))); setOpen(null); });
  }
  function write(retired: boolean) {
    const body = { version: version.current, title, intro, retired,
      questions: questions.map(({ kind, text, help, topic, weight }) => ({ kind, text, help, topic, weight: kind === "open" ? 1 : weight })) };
    save.mutate(body, { onSuccess: (q) => { version.current = q.versions; unsaved.current = false; setDirty(false); if (!saved) goTo(orgQuestionnaire(orgId, q.id)); } });
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const empty = questions.find((q) => q.text.trim() === "");
    if (empty) { setOpen(empty.key); setFocus(empty.key); setBlank(empty.key); return; } // a closed question has no field for the browser to check
    if (!noControl) write(saved?.retired ?? false);
  }
  return <form onSubmit={submit} className="panel-grid" aria-label={t(saved ? "edit" : "new")}>
    {!saved && !dirty ? <Panel title={t("starter")} description={t("starterHelp")}>
      <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => start("es")}>{t("starterEs")}</button>
        <button type="button" className="dashboard-button" onClick={() => start("en")}>{t("starterEn")}</button></div>
    </Panel> : null}
    <Panel title={t("presentation")}>
      <div className="register-form">
        <label htmlFor={`${id}-title`}>{t("name")}</label><input id={`${id}-title`} required maxLength={200} value={title} onChange={(e) => change(() => setTitle(e.target.value))} />
        <label htmlFor={`${id}-intro`}>{t("introLabel")}</label><textarea id={`${id}-intro`} rows={3} maxLength={2000} value={intro} onChange={(e) => change(() => setIntro(e.target.value))} aria-describedby={`${id}-intro-help`} />
        <p id={`${id}-intro-help`} className="text-sm text-muted">{t("introHelp")}</p>
      </div>
    </Panel>
    <Panel title={t("questionsCount", { count: questions.length })} description={t("questionsHelp")}>
      <ol ref={list} className="question-list">{questions.map((q, i) => {
        const f = `${id}-${q.key}`;
        const shown = open === q.key;
        return <li key={q.key} data-question={q.key}>
          <button type="button" className="question-row" aria-expanded={shown} onClick={() => { setFocus(null); setOpen(shown ? null : q.key); }}>
            <span className="tabular-nums"><span className="sr-only">{t("question", { number: i + 1 })}{" "}</span><span aria-hidden="true">{i + 1}.</span></span>{" "}
            <span className="question-row-text">{q.text.trim() || t("noText")}</span>{" "}
            <span className="tag">{q.kind === "open" ? t("openTag") : a(`weights.${q.weight ?? 1}`)}</span></button>
          {shown ? <fieldset className="routine-form" aria-label={t("question", { number: i + 1 })}>
          <span className="routine-form-wide"><label htmlFor={`${f}-text`}>{t("text")}</label><textarea id={`${f}-text`} rows={2} required maxLength={500} value={q.text} aria-describedby={blank === q.key ? `${f}-blank` : undefined} onChange={(e) => edit(q.key, { text: e.target.value })} />
            {blank === q.key ? <span id={`${f}-blank`} role="alert" className="text-sm">{t("blank", { number: i + 1 })}</span> : null}</span>
          <span><label htmlFor={`${f}-kind`}>{t("kind")}</label><select id={`${f}-kind`} value={q.kind} onChange={(e) => edit(q.key, { kind: e.target.value as Question["kind"] })}>
            {(["control", "open"] as const).map((k) => <option key={k} value={k}>{t(`kinds.${k}`)}</option>)}</select></span>
          {q.kind === "control" ? <span><label htmlFor={`${f}-weight`}>{t("weight")}</label><select id={`${f}-weight`} value={q.weight} onChange={(e) => edit(q.key, { weight: Number(e.target.value) as Question["weight"] })}>
            {WEIGHTS.map((w) => <option key={w} value={w}>{a(`weights.${w}`)}</option>)}</select></span> : null}
          <span><label htmlFor={`${f}-topic`}>{t("topic")}</label><input id={`${f}-topic`} maxLength={100} value={q.topic} onChange={(e) => edit(q.key, { topic: e.target.value })} /></span>
          <span className="routine-form-wide"><label htmlFor={`${f}-help`}>{t("help")}</label><input id={`${f}-help`} maxLength={1000} value={q.help} onChange={(e) => edit(q.key, { help: e.target.value })} /></span>
          <div className="form-actions">
            <button type="button" className="dashboard-button" disabled={i === 0} aria-label={t("upWhich", { number: i + 1 })} onClick={() => move(i, -1)}>{t("up")}</button>
            <button type="button" className="dashboard-button" disabled={i === questions.length - 1} aria-label={t("downWhich", { number: i + 1 })} onClick={() => move(i, 1)}>{t("down")}</button>
            <button type="button" className="dashboard-button" disabled={questions.length === 1} aria-label={t("removeWhich", { number: i + 1 })} onClick={() => remove(i)}>{t("remove")}</button>
          </div>
        </fieldset> : null}</li>;
      })}</ol>
      <div className="form-actions"><button type="button" className="dashboard-button" disabled={questions.length >= MAX_QUESTIONS} onClick={add}>{t("addQuestion")}</button></div>
    </Panel>
    <Panel title={t("saveTitle")} description={t("saveHelp")}>
      {noControl ? <p role="alert" className="text-sm">{t("needsControl")}</p> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending || noControl}>{t("save")}</button>
        {saved ? <button type="button" className="dashboard-button" disabled={save.isPending || dirty} onClick={() => write(!saved.retired)}>{t(saved.retired ? "restore" : "retire")}</button> : null}</div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <p role="status" className="text-sm">{save.isSuccess ? t("saved") : null}</p>
    </Panel>
  </form>;
}
