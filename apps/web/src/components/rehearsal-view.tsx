"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type RaisedQuestion, type Rehearsal, type RehearsalQuestion, useAnswerQuestion, useOpenQuestionAction, useRehearsal, useRehearsalDocument, useStartRehearsal } from "@/lib/api/rehearsals";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgMeasure, orgPlan, orgRehearsal, orgRehearsals } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { recordPage } from "@/lib/plan";
import { type DocumentMeasure, readMargin } from "@/lib/rehearsal-margin";
import { isoToday } from "@/lib/today";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { SidePanel } from "@atesta/ui/overlay";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { PlanFields, planOf } from "./corrective-actions";
import { useGuideReference } from "./expected-evidence";
import { MarginDocument } from "./margin-document";
import { MeasureRow } from "./measure-sheet";
import { useRehearsalDate } from "./rehearsals-view";

/** What each question says, and the task it would become. */
function useQuestionText() {
  const t = useTranslations("rehearsals");
  const format = useFormatter();
  const cite = useGuideReference();
  return (q: RaisedQuestion) => {
    const { item, title, count, on } = q.detail;
    const code = q.requirement_code ?? "";
    if (q.kind === "expected") {
      const text = item?.en ?? "";
      return { text, source: item ? cite(item.ref) : null, task: `${text.replace(/\.$/, "")} (${code})` };
    }
    const date = on ? format.dateTime(new Date(`${on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : "";
    const values = { code, title: title ?? "", count: count ?? 0, date, dated: on ? "yes" : "no" };
    return { text: t(`raised.${q.kind}`, values), source: null, task: t(`task.${q.kind}`, values) };
  };
}

type Left = "unanswered" | "missing" | "tasks";
const LEFT: Record<Left, (q: RehearsalQuestion) => boolean> = {
  unanswered: (q) => !q.action && !q.answer,
  missing: (q) => !q.action && q.answer === "missing",
  tasks: (q) => q.action?.status === "open",
};

/** One rehearsal (audit-rehearsal spec): measure by measure, what an auditor would object to and ask for,
 *  read on the document (queue spec, part 3). */
export function RehearsalView({ org, rehearsalId }: { org: Membership; rehearsalId: string }) {
  const t = useTranslations("rehearsals");
  const orgId = org.organization_id;
  const query = useRehearsal(orgId, rehearsalId);
  const document = useRehearsalDocument(orgId, rehearsalId);
  const dateOf = useRehearsalDate();
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgRehearsals(orgId) }];
  // Both together: the questions do not jump to the margin once the document arrives.
  if (query.isPending || (document.isPending && !query.isError)) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const r = query.data;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: dateOf(r.started_at) }]} title={t("of", { date: dateOf(r.started_at) })} help={t("readHelp")}
      description={<>{r.framework_name} · {t("counts", { measures: r.measures, raised: r.raised, requests: r.requests })}</>}
      actions={<Repeat orgId={orgId} rehearsal={r} />} />
    {r.repeats_id ? <NoLongerRaised orgId={orgId} rehearsal={r} /> : null}
    {document.isError ? <LoadError error={document.error} onRetry={() => void document.refetch()} /> : null}
    <Questions key={r.id} org={org} rehearsal={r} document={document.data?.requirements ?? []} />
  </div>;
}

function Repeat({ orgId, rehearsal }: { orgId: string; rehearsal: Rehearsal }) {
  const t = useTranslations("rehearsals");
  const start = useStartRehearsal(orgId);
  return <><button type="button" className="dashboard-button" disabled={start.isPending}
    onClick={() => start.mutate({ repeats_id: rehearsal.id, size: 10 }, { onSuccess: (r) => goTo(orgRehearsal(orgId, r.id)) })}>{t("repeat")}</button>
    {start.isError ? <ErrorMessage error={start.error} /> : null}</>;
}

function NoLongerRaised({ orgId, rehearsal: r }: { orgId: string; rehearsal: Rehearsal }) {
  const t = useTranslations("rehearsals");
  const textOf = useQuestionText();
  const gone = r.no_longer_raised;
  return <Panel title={t("gone")} help={t("goneHelp")} actions={<Link href={orgRehearsal(orgId, r.repeats_id!)} className="text-link underline">{t("previous")}</Link>}>
    {gone.length === 0 ? <Empty>{t("goneNone")}</Empty>
      : <ul className="rehearsal-gone">{gone.map((q, i) => <li key={i}><Icon name="done" size={18} />
        <span>{q.requirement_code ? <span className="requirement-code">{q.requirement_code} </span> : null}<s>{textOf(q).text}</s></span></li>)}</ul>}
    {r.not_checked_again > 0 ? <p className="mt-4 text-sm text-muted">{t("notChecked", { count: r.not_checked_again })}</p> : null}
  </Panel>;
}

function Questions({ org, rehearsal: r, document }: { org: Membership; rehearsal: Rehearsal; document: DocumentMeasure[] }) {
  const t = useTranslations("rehearsals");
  // The questions a filter found when it was pressed: one answered since stays where it was, ready for its task.
  const [left, setLeft] = useState<{ key: Left; ids: Set<string> } | null>(null);
  const counts = (Object.keys(LEFT) as Left[]).map((key) => ({ key, count: r.questions.filter(LEFT[key]).length }));
  const shown = left ? r.questions.filter((q) => left.ids.has(q.id)) : r.questions;
  const whole = shown.filter((q) => q.requirement_code === null);
  const visible = new Set(shown.map((q) => q.id));
  const measures = r.sample.map((m) => ({ ...m, all: r.questions.filter((q) => q.requirement_code === m.code), questions: shown.filter((q) => q.requirement_code === m.code) })).filter((m) => !left || m.questions.length > 0);
  const [first] = useState(() => Math.max(0, r.sample.findIndex((m) => r.questions.some((q) => q.requirement_code === m.code && q.kind !== "expected"))));
  return <Panel title={t("sample")}>
    <div role="group" aria-label={t("left")} className="requirement-filters rehearsal-left">
      {counts.filter(({ key, count }) => count > 0 || left?.key === key).map(({ key, count }) =>
        <button key={key} type="button" className="dashboard-button" aria-pressed={left?.key === key}
          onClick={() => setLeft(left?.key === key ? null : { key, ids: new Set(r.questions.filter(LEFT[key]).map((q) => q.id)) })}>{t(`only.${key}`, { count })}</button>)}
    </div>
    <p className="sr-only" role="status">{t("shown", { count: shown.length })}</p>
    {whole.length > 0 ? <ul className="policy-list">{whole.map((q) => <Question key={q.id} org={org} rehearsal={r} question={q} />)}</ul> : null}
    {/* A filter opens what it finds; without one, only the first measure objected to, so the page can be read at a glance. */}
    {measures.map((m, i) => <Measure key={`${left?.key}:${m.code}`} org={org} rehearsal={r} measure={m} visible={visible} page={document.find((p) => p.code === m.code)} open={left !== null || i === first} />)}
  </Panel>;
}

function Measure({ org, rehearsal, measure: m, visible, page, open: initially }: {
  org: Membership; rehearsal: Rehearsal; measure: Rehearsal["sample"][number] & { all: RehearsalQuestion[]; questions: RehearsalQuestion[] }; visible: Set<string>; page: DocumentMeasure | undefined; open: boolean;
}) {
  const t = useTranslations("rehearsals");
  const [open, setOpen] = useState(initially);
  // Numbered over every objection of the measure, so a filter hides some and renames none.
  const raised = m.all.filter((q) => q.kind !== "expected");
  const margin = page ? readMargin(raised, page) : { notes: [], rest: raised };
  const notes = margin.notes.filter((n) => visible.has(n.question.id));
  const rest = margin.rest.filter((q) => visible.has(q.id));
  const requests = m.questions.filter((q) => q.kind === "expected");
  const waiting = m.questions.filter(LEFT.unanswered).length;
  return <MeasureRow code={m.code} title={m.title_en ?? m.title_es ?? m.code} titleLang={!m.title_en ? "es" : undefined} open={open} onToggle={setOpen}
    state={<span className="requirement-state">{waiting > 0 ? t("waiting", { count: waiting }) : m.questions.length > 0 ? <><Icon name="done" size={16} />{t("allAnswered")}</> : t("nothingToAsk")}</span>}>
      <p className="text-sm text-muted">{t(`reason.${m.reason}`)} <Link href={orgMeasure(org.organization_id, rehearsal.framework_key, m.code)} className="text-link underline">{t("openMeasure")}</Link></p>
      {page ? <MarginDocument measure={page} notes={notes} note={(n) => <Question key={n.question.id} org={org} rehearsal={rehearsal} question={n.question} number={n.number} />} /> : null}
      {rest.length > 0 ? <><h3>{t(page ? "otherRecords" : "objections")}</h3>
        <ul className="policy-list">{rest.map((q) => <Question key={q.id} org={org} rehearsal={rehearsal} question={q} />)}</ul></> : null}
      {requests.length > 0 ? <><h3>{t("requests")}</h3>
        <ul className="policy-list">{requests.map((q) => <Question key={q.id} org={org} rehearsal={rehearsal} question={q} />)}</ul></> : null}
  </MeasureRow>;
}

/** With `number`, it stands in the margin of the document beside the sentence that carries the same number. */
function Question({ org, rehearsal, question: q, number }: { org: Membership; rehearsal: Rehearsal; question: RehearsalQuestion; number?: number }) {
  const t = useTranslations("rehearsals");
  const c = useTranslations("correctiveActions");
  const orgId = org.organization_id;
  const id = useId();
  const { text, source } = useQuestionText()(q);
  const answer = useAnswerQuestion(orgId, rehearsal.id, q.id);
  const [planning, setPlanning] = useState(false);
  const { record_kind: kind, record_id: record } = q.detail;
  const x = q.action;
  const late = x?.status === "open" && x.due_on !== null && x.due_on < isoToday();
  return <li>
    {number ? <span className="margin-number"><span className="sr-only">{t("objection")} </span>{number}</span> : null}
    <div className={number ? "margin-note" : "policy-row rehearsal-question"}>
      <div className="min-w-0 wrap-anywhere"><p id={id}>{text}</p>
        {source ? <p className="text-sm text-muted">{source}</p> : null}
        {kind && record ? <p className="text-sm"><Link href={recordPage(orgId, kind, record)} className="text-link underline" aria-describedby={id}>{t("openRecord")}</Link></p> : null}
        {/* Closed or open, the task keeps its own page: here only where it stands. */}
        {x ? <p className="text-sm"><Link href={orgPlan(orgId, x.id)} className="text-link underline" aria-describedby={id}>{t("theTask")}</Link>{" "}
          <Badge state={late ? "actionOverdue" : x.status === "open" ? "actionOpen" : x.status === "done" ? "actionDone" : "actionDropped"}>{c(`status.${late ? "overdue" : x.status}`)}</Badge></p> : null}
      </div>
      {x ? null : <div role="group" aria-labelledby={id} className="decision-group">
        {(["shown", "missing"] as const).map((a) => <button key={a} type="button" className="dashboard-button" aria-pressed={q.answer === a} disabled={answer.isPending}
          onClick={() => answer.mutate(a)}>{t(`answer.${a}`)}</button>)}
        {q.answer === "missing" && canReviewControls(org.role) ? <button type="button" className="button-primary" aria-haspopup="dialog" onClick={() => setPlanning(true)}>{t("createTask")}</button> : null}
      </div>}
    </div>
    {answer.isError ? <ErrorMessage error={answer.error} /> : null}
    {planning && !x ? <CreateTask orgId={orgId} rehearsal={rehearsal} question={q} close={() => setPlanning(false)} /> : null}
  </li>;
}

const TITLE = 200; // what the API takes

function CreateTask({ orgId, rehearsal, question, close }: { orgId: string; rehearsal: Rehearsal; question: RehearsalQuestion; close: () => void }) {
  const t = useTranslations("rehearsals");
  const c = useTranslations("correctiveActions");
  const id = useId();
  const { text, source, task } = useQuestionText()(question);
  const create = useOpenQuestionAction(orgId, rehearsal.id, question.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    create.mutate({ title: String(data.get("title") ?? ""), detail: String(data.get("detail") ?? ""), requirement_code: question.requirement_code, ...planOf(form) }, { onSuccess: close });
  };
  return <SidePanel title={t("createTask")} description={t("taskHelp", { framework: rehearsal.framework_name })} onClose={close}>
    <form onSubmit={submit} className="register-form">
      <label htmlFor={`${id}-title`}>{c("what")}</label>
      <input id={`${id}-title`} name="title" required maxLength={TITLE} defaultValue={task.length > TITLE ? `${task.slice(0, TITLE - 1)}…` : task} />
      <label htmlFor={`${id}-detail`}>{c("detail")}</label>
      <textarea id={`${id}-detail`} name="detail" rows={4} maxLength={2000} defaultValue={source ? `${text}\n${source}` : text} />
      <PlanFields orgId={orgId} id={id} owner="" start="" due="" />
      {create.isError ? <ErrorMessage error={create.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("createTask")}</button>
        <button type="button" className="dashboard-button" onClick={close}>{c("cancel")}</button></div>
    </form>
  </SidePanel>;
}
