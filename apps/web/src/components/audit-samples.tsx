"use client";

import Link from "next/link";
import { useFormatter, useTimeZone, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type AuditQuestion, type AuditSample, useRequestSample } from "@/lib/api/audit-questions";
import { useReadiness, useRegister } from "@/lib/api/register-hooks";
import { type Membership, orgFrameworks } from "@/lib/org";
import { sampleDocument } from "@/lib/sample-document";
import { concludedOf, conclusionOf } from "@/lib/samples";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { DownloadDocument } from "./download-document";
import { LanguageSelect, type OutgoingLanguage } from "./outgoing";
import { QuestionBadge } from "./question-badge";

/** The auditor's samples, the latest first: how far each one is, and its measures (auditor-questions spec, issue 816). */
export function AuditSamples({ org, samples, questions, onOpen }: { org: Membership; samples: AuditSample[]; questions: AuditQuestion[]; onOpen: (id: string) => void }) {
  const byId = new Map(questions.map((q) => [q.id, q]));
  return samples.map((s) => <Sample key={s.id} org={org} sample={s} onOpen={onOpen}
    questions={s.question_ids.map((id) => byId.get(id)).filter((q) => q !== undefined)} />);
}

function Sample({ org, sample: s, questions, onOpen }: { org: Membership; sample: AuditSample; questions: AuditQuestion[]; onOpen: (id: string) => void }) {
  const t = useTranslations("auditQuestions.samples");
  const format = useFormatter();
  const timeZone = useTimeZone();
  const [language, setLanguage] = useState<OutgoingLanguage>("en");
  const { closed, insufficient } = concludedOf(questions);
  const measures = <ul className="action-list question-list">{questions.map((q) => {
    const conclusion = conclusionOf(q);
    return <li key={q.id}><button type="button" className="audit-question-row" onClick={() => onOpen(q.id)}>
      <span className="question-text"><span className="requirement-code">{q.requirement_code}</span> <span lang={q.title_en ? undefined : "es"}>{q.title_en ?? q.title_es}</span></span>
      <span className="question-meta"><QuestionBadge question={q} />{conclusion ? <span className="text-sm text-muted">{conclusion.body}</span> : null}</span>
    </button></li>;
  })}</ul>;
  const over = closed === questions.length;
  return <Panel title={s.title} description={`${s.framework_name} · ${format.dateTime(new Date(s.created_at), { dateStyle: "medium" })} · ${t(s.method === "drawn" ? "drawnFrom" : "chosenFrom", { count: questions.length, of: s.population.length })}`}>
    <p className="typed-lines">{s.reason}</p>
    <p role="status" className="question-meta my-3"><Badge state={over ? "questionResolved" : "questionAnswered"}>{t("progress", { closed, count: questions.length })}</Badge>
      {insufficient > 0 ? <Badge state="conclusionInsufficient">{t("insufficientCount", { count: insufficient })}</Badge> : null}</p>
    {over ? <details className="catalog-about"><summary>{t("measures", { count: questions.length })}</summary>{measures}</details> : measures}
    <details className="catalog-about"><summary>{t("paper")}</summary>
      <p className="text-sm text-muted">{t("paperHelp")}{s.seed ? ` ${t("seedHelp")}` : ""}</p>
      {s.seed ? <p className="text-sm">{t("seed")}: <code>{s.seed}</code></p> : null}
      <div className="form-actions"><LanguageSelect label={t("language")} value={language} onChange={setLanguage} />
        <DownloadDocument orgId={org.organization_id} describe={() => sampleDocument(s, questions, org.organization_name, language, timeZone)} /></div></details>
  </Panel>;
}

const SUGGESTED = 10;
const LARGEST = 100;

/** The auditor asks the same about several measures, chosen by them or drawn. */
export function RequestSample({ orgId, onDone }: { orgId: string; onDone: () => void }) {
  const t = useTranslations("auditQuestions.samples");
  const readiness = useReadiness(orgId);
  if (readiness.isPending) return <Loading />;
  if (readiness.isError) return <LoadError error={readiness.error} onRetry={() => void readiness.refetch()} />;
  const frameworks = readiness.data.filter((f) => f.followed);
  if (frameworks.length === 0) return <Empty>{t("noFramework")} <Link href={orgFrameworks(orgId)} className="text-link underline">{t("seeFrameworks")}</Link></Empty>;
  return <SampleForm orgId={orgId} frameworks={frameworks} onDone={onDone} />;
}

function SampleForm({ orgId, frameworks, onDone }: { orgId: string; frameworks: { key: string; name: string }[]; onDone: () => void }) {
  const t = useTranslations("auditQuestions.samples");
  const id = useId();
  const request = useRequestSample(orgId);
  const [key, setKey] = useState(frameworks[0]!.key);
  const [drawn, setDrawn] = useState(true);
  const [picked, setPicked] = useState<string[]>([]);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    request.mutate({ framework_key: key, title: text("title"), reason: text("reason"), body: text("body"),
      ...(drawn ? { size: Number(text("size")) } : { requirement_codes: picked }) }, { onSuccess: onDone });
  };
  return <form onSubmit={submit} className="register-form">
    <label htmlFor={`${id}-title`}>{t("name")}</label>
    <input id={`${id}-title`} name="title" required maxLength={200} />
    <label htmlFor={`${id}-framework`}>{t("framework")}</label>
    <select id={`${id}-framework`} value={key} onChange={(e) => { setKey(e.target.value); setPicked([]); }}>
      {frameworks.map((f) => <option key={f.key} value={f.key}>{f.name}</option>)}</select>
    <fieldset><legend>{t("how")}</legend>
      <label className="radio"><input type="radio" name="how" checked={drawn} onChange={() => setDrawn(true)} />{t("draw")}</label>
      <label className="radio"><input type="radio" name="how" checked={!drawn} onChange={() => setDrawn(false)} />{t("choose")}</label></fieldset>
    {drawn ? <><label htmlFor={`${id}-size`}>{t("size")}</label>
      <input id={`${id}-size`} name="size" type="number" inputMode="numeric" required min={1} max={LARGEST} defaultValue={SUGGESTED} aria-describedby={`${id}-size-help`} />
      <p id={`${id}-size-help`} className="text-sm text-muted">{t("sizeHelp")}</p></>
      : <Measures key={key} orgId={orgId} frameworkKey={key} picked={picked} onPick={setPicked} />}
    <label htmlFor={`${id}-reason`}>{t("reason")}</label>
    <textarea id={`${id}-reason`} name="reason" required maxLength={2000} rows={2} aria-describedby={`${id}-reason-help`} />
    <p id={`${id}-reason-help`} className="text-sm text-muted">{t("reasonHelp")}</p>
    <label htmlFor={`${id}-body`}>{t("requestText")}</label>
    <textarea id={`${id}-body`} name="body" required maxLength={4000} rows={4} aria-describedby={`${id}-body-help`} />
    <p id={`${id}-body-help`} className="text-sm text-muted">{t("requestHelp")}</p>
    {request.isError ? <ErrorMessage error={request.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={request.isPending || (!drawn && (picked.length === 0 || picked.length > LARGEST))}>{t("send")}</button></div>
  </form>;
}

/** Every measure of the framework, to tick; also those that the organization says do not apply. */
function Measures({ orgId, frameworkKey, picked, onPick }: { orgId: string; frameworkKey: string; picked: string[]; onPick: (codes: string[]) => void }) {
  const t = useTranslations("auditQuestions.samples");
  const id = useId();
  const register = useRegister(orgId, frameworkKey);
  const [search, setSearch] = useState("");
  if (register.isPending) return <Loading />;
  if (register.isError) return <LoadError error={register.error} onRetry={() => void register.refetch()} />;
  const words = search.trim().toLowerCase();
  const shown = register.data.items.filter((i) => `${i.code} ${i.title_en ?? ""} ${i.title_es}`.toLowerCase().includes(words));
  return <fieldset><legend>{t("which")}</legend>
    <label htmlFor={`${id}-search`} className="text-sm">{t("search")}</label>
    <input id={`${id}-search`} type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
    <div className="risk-choices sample-measures" role="group" aria-label={t("which")} tabIndex={0}>
      {shown.map((i) => <label key={i.code} className="checkbox-row"><input type="checkbox" checked={picked.includes(i.code)}
        onChange={() => onPick(picked.includes(i.code) ? picked.filter((c) => c !== i.code) : [...picked, i.code])} />
        <span><span className="requirement-code">{i.code}</span> <span lang={i.title_en ? undefined : "es"}>{i.title_en ?? i.title_es}</span>
          {i.assessment?.applicability === "not_applicable" ? <span className="text-muted"> · {t("notApplicable")}</span> : null}</span></label>)}
      {shown.length === 0 ? <p className="text-sm text-muted">{t("noMatch")}</p> : null}
    </div>
    <p role="status" className="text-sm">{t(picked.length > LARGEST ? "tooMany" : "picked", { count: picked.length, most: LARGEST })}</p>
  </fieldset>;
}
