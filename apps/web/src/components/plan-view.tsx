"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";
import { useMembers } from "@/lib/api/hooks";
import { usePlan } from "@/lib/api/plan";
import { type Membership, orgHome, orgPlan } from "@/lib/org";
import { usePageShown } from "@/lib/late-answers";
import { ONLY, type Group, type Milestone, type Only, type PlanItem, type PlanLine, type Span, at, byMonth, byPerson, fits, isFor, isLate, markOf, spanOf, titleOf } from "@/lib/plan";
import { Badge } from "@atesta/ui/badge";
import { FilterBar } from "@atesta/ui/lists";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { useMe } from "./auth-gate";
import { AddAction } from "./corrective-actions";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { type Opened, PlanPanel } from "./plan-panel";
import { useDay, usePerson } from "./risks-view";
import { TaskProposals } from "./task-proposals";

const RANGES = [3, 6, 12] as const;
/** Lines of a group in view; the rest are one click away. */
const SHOWN = 12;

/** Plan (work-plan spec): every open piece of work, who has it and by when, on one time scale. */
export function PlanView({ org, task }: { org: Membership; task: string | null }) {
  const t = useTranslations("plan");
  const id = org.organization_id;
  const query = usePlan(id);
  const create = useCreatePanel();
  const [opened, setOpened] = useState<Opened | null>(task ? { task } : null);
  // From one task of the queue to the next, the page is the same and only its address changes.
  const [asked, setAsked] = useState(task);
  if (asked !== task) { setAsked(task); setOpened(task ? { task } : null); }
  const close = () => {
    setOpened(null); // and out of the address, so that the same link opens it again
    if (task) window.history.replaceState(null, "", orgPlan(id));
  };
  const pageShown = usePageShown();
  const auditor = org.role === "auditor";
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(id) }, { label: t("title") }]} title={t("title")} help={t("help")}
      actions={auditor ? undefined : <CreateButton panel={create}>{t("add")}</CreateButton>} />
    {auditor ? null : <TaskProposals orgId={id} />}
    {!query.data ? query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />
      : query.data.items.length === 0 ? <Panel>
        <Empty><strong className="empty-title">{t("emptyTitle")}</strong> {t("empty")}</Empty></Panel>
      : <Schedule orgId={id} items={query.data.items} milestones={query.data.milestones} today={query.data.today} onOpen={(line) => setOpened({ line })} />}
    <CreatePanel panel={create} title={t("add")}>
      <AddAction orgId={id} parent={{ task: true }} label={t("add")} whatLabel={t("what")} close={create.close} /></CreatePanel>
    {opened && pageShown ? <PlanPanel key={"task" in opened ? opened.task : opened.line.key} org={org} opened={opened} close={close} /> : null}
  </div>;
}

type Schedule = { items: PlanItem[]; milestones: Milestone[]; today: string };

function Schedule({ orgId, items, milestones, today, onOpen }: Schedule & { orgId: string; onOpen: (line: PlanLine) => void }) {
  const t = useTranslations("plan");
  const format = useFormatter();
  const me = useMe().id;
  const members = useMembers(orgId);
  const nameOf = usePerson(orgId);
  const day = useDay();
  const [chosen, setPerson] = useState("all");
  const [only, setOnly] = useState<Only | null>(null);
  const [by, setBy] = useState<"person" | "month">("person");
  const [range, setRange] = useState<number>(6);
  // Whoever was chosen may have nothing left once their work changes hands: then it is everyone again.
  const others = (members.data ?? []).filter((m) => m.user_id !== me && items.some((i) => i.owner_user_id === m.user_id));
  const person = ["all", "given", "none", me].includes(chosen) || others.some((m) => m.user_id === chosen) ? chosen : "all";
  const theirs = items.filter((i) => isFor(i, person, me));
  const shown = only ? theirs.filter((i) => fits(i, only, today)) : theirs;
  const span = spanOf(shown, today, range);
  const groups = by === "person" ? byPerson(shown, me, nameOf) : byMonth(shown, today);
  const month = (first: string) => format.dateTime(new Date(`${first}T00:00:00Z`), { month: "long", year: "numeric", timeZone: "UTC" });
  const heading = (g: Group) => by === "month" ? (g.key === "late" || g.key === "undated" ? t(`groups.${g.key}`) : month(g.key))
    : g.key === "none" ? t("groups.none") : g.key === me ? t("groups.me") : nameOf(g.key);
  return <Panel title={t("work")}><div className="plan">
    <FilterBar label={t("filters")}>
      <label>{t("person")}<select className="field" value={person} onChange={(e) => setPerson(e.target.value)}>
        <option value="all">{t("everyone")}</option><option value={me}>{t("me")}</option><option value="given">{t("given")}</option><option value="none">{t("groups.none")}</option>
        {others.map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}</select></label>
      <label>{t("by")}<select className="field" value={by} onChange={(e) => setBy(e.target.value as "person" | "month")}>
        <option value="person">{t("byPerson")}</option><option value="month">{t("byMonth")}</option></select></label>
      <label className="plan-range">{t("range")}<select className="field" value={range} onChange={(e) => setRange(Number(e.target.value))}>
        {RANGES.map((n) => <option key={n} value={n}>{t("months", { count: n })}</option>)}</select></label>
      <div role="group" aria-label={t("attention")} className="plan-counts">
        {ONLY.map((o) => ({ o, count: theirs.filter((i) => fits(i, o, today)).length })).filter(({ o, count }) => count > 0 || only === o)
          .map(({ o, count }) => <button key={o} type="button" className="dashboard-button" aria-pressed={only === o} onClick={() => setOnly(only === o ? null : o)}>{t(`only.${o}`, { count })}</button>)}
      </div>
    </FilterBar>
    {milestones.length > 0 ? <p className="plan-audits">{t("audits")} {format.list(milestones.map((m) => t("audit", { framework: m.framework_name, date: day(m.audit_on) })))}</p> : null}
    <p className="sr-only" role="status">{t("shown", { count: shown.length })}</p>
    {shown.length === 0 ? <Empty>{t("noMatch")} <button type="button" className="text-link underline" onClick={() => { setPerson("all"); setOnly(null); }}>{t("clear")}</button></Empty>
      : <div className="plan-body">
        <Scale span={span} today={today} milestones={milestones} />
        {groups.map((g) => <section key={g.key} className="plan-group" aria-label={heading(g)}>
          <h3>{heading(g)} <span className="plan-count">{t("count", { count: g.count })}</span></h3>
          <Lines lines={g.lines.slice(0, SHOWN)} {...{ orgId, span, today, onOpen }} withPerson={by === "month"} />
          {g.lines.length > SHOWN ? <details className="plan-more"><summary>{t("more", { count: g.lines.length - SHOWN })}</summary>
            <Lines lines={g.lines.slice(SHOWN)} {...{ orgId, span, today, onOpen }} withPerson={by === "month"} /></details> : null}
        </section>)}
      </div>}
  </div></Panel>;
}

/** The months, today and the audits behind the lines. Only a picture: every date is written in its line. */
function Scale({ span, today, milestones }: { span: Span; today: string; milestones: Milestone[] }) {
  const t = useTranslations("plan");
  const format = useFormatter();
  const name = (first: string) => format.dateTime(new Date(`${first}T00:00:00Z`), { month: "short", timeZone: "UTC" });
  return <div className="plan-scale" aria-hidden="true">
    {span.months.map((m) => <span key={m} className="plan-month" style={{ left: `${at(m, span)}%` }}>
      {name(m)}{m.endsWith("-01-01") ? ` ${m.slice(0, 4)}` : null}</span>)}
    {milestones.filter((m) => m.audit_on >= span.start && m.audit_on < span.end).map((m) => <span key={m.framework_key} className="plan-audit" style={{ left: `${at(m.audit_on, span)}%` }}>
      {at(m.audit_on, span) > 15 ? <span>{t("kinds.audit")}</span> : null}</span>)}
    <span className="plan-today" style={{ left: `${at(today, span)}%` }}><span>{t("today")}</span></span>
  </div>;
}

function Lines({ lines, orgId, span, today, withPerson, onOpen }: { lines: PlanLine[]; orgId: string; span: Span; today: string; withPerson: boolean; onOpen: (line: PlanLine) => void }) {
  return <ul className="plan-lines">{lines.map((line) => <Line key={line.key} {...{ line, orgId, span, today, withPerson, onOpen }} />)}</ul>;
}

function Line({ line, orgId, span, today, withPerson, onOpen }: { line: PlanLine; orgId: string; span: Span; today: string; withPerson: boolean; onOpen: (line: PlanLine) => void }) {
  const t = useTranslations("plan");
  const nameOf = usePerson(orgId);
  const dates = useDates();
  const { title, kind } = useLineText()(line);
  const [first] = line.items;
  const item = first!;
  const late = isLate(item, today);
  const mark = markOf(item, span);
  return <li data-late={late || undefined}>
    <button type="button" className="plan-line" aria-haspopup="dialog" onClick={() => onOpen(line)}>
      <span className="plan-what">
        <span className="plan-title">{title}</span>
        <span className="plan-meta">{late ? <Badge state="actionOverdue">{t("late")}</Badge> : null}
          <span>{[kind, withPerson ? nameOf(item.owner_user_id) : null, dates(item)].filter(Boolean).join(" · ")}</span></span>
      </span>
      <span className="plan-track" aria-hidden="true">{mark ? <span className={mark.width > 0 ? "plan-bar" : "plan-mark"} data-beyond={mark.beyond || undefined}
        style={mark.width > 0 ? { left: `${mark.left}%`, width: `${mark.width}%` } : { left: `${mark.left}%` }} /> : null}</span>
    </button>
  </li>;
}

/** When, in words: the whole stretch if someone planned the start, otherwise the date it is due. */
export function useDates() {
  const t = useTranslations("plan");
  const format = useFormatter();
  const day = useDay();
  const at = (iso: string) => new Date(`${iso}T00:00:00Z`);
  return (i: PlanItem) => {
    if (i.due_at) return t("until", { date: format.dateTime(new Date(i.due_at), { dateStyle: "medium", timeStyle: "short" }) });
    if (i.starts_on && i.due_on) return format.dateTimeRange(at(i.starts_on), at(i.due_on), { dateStyle: "medium", timeZone: "UTC" });
    if (i.due_on) return t("until", { date: day(i.due_on) });
    return i.starts_on ? t("from", { date: day(i.starts_on) }) : t("undated");
  };
}

/** What a line is called and what sort of work it is. */
export function useLineText() {
  const t = useTranslations("plan");
  return ({ items }: PlanLine): { title: ReactNode; kind: string } => {
    const [first] = items;
    const i = first!;
    if (items.length > 1) return { title: t("measures", { count: items.length, framework: i.framework_name ?? "" }), kind: t("kinds.measure") };
    const { text, lang } = titleOf(i);
    const kind = [i.clock ? `${i.clock.en} (${i.clock.framework})` : t.has(`kinds.${i.kind}`) ? t(`kinds.${i.kind}` as "kinds.task") : null, i.framework_name ?? i.risk_title].filter(Boolean).join(" · ");
    if (!text) return { title: kind, kind: "" }; // the record of processing is one of a kind: it has no title
    return { title: <>{i.kind === "measure" ? <><span className="requirement-code">{i.code}</span>{" "}</> : null}<span lang={lang}>{text}</span></>, kind };
  };
}

