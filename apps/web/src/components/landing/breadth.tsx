"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type KeyboardEvent, type ReactNode, useId, useRef, useState } from "react";
import { Badge } from "@atesta/ui/badge";
import fixture from "@/content/landing-fixture.json";
import { useSpan } from "../duration";
import { SampleLabelled, ViewFrame } from "./view-frame";

/** The registers (landing-legal amendments A7 and A8, issues 685 and 706): each view uses the
 *  console's own column names, states and sentences, over sample rows. */

type Row = { key: string; name: string; detail: string; cells: ReactNode[]; state: ReactNode };

function Register({ title, head, rows }: { title: string; head: string[]; rows: Row[] }) {
  return <div className="table-region public-table" role="region" tabIndex={0} aria-label={title}>
    <table>
      <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{rows.map((row) => <tr key={row.key}>
        <th scope="row">{row.name}<span className="breadth-detail">{row.detail}</span></th>
        {[...row.cells, row.state].map((cell, i) => <td key={i} data-label={head[i + 1]}>{cell}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

function useDay() {
  const format = useFormatter();
  return (day: string) => format.dateTime(new Date(`${day}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** The plan of tasks (work-plan spec): the same action the rehearsal opened, and two more. */
function Plan() {
  const t = useTranslations("plan");
  const c = useTranslations("correctiveActions");
  const s = useTranslations("landing.view.breadth.plan");
  const day = useDay();
  const { plan } = fixture.breadth;
  const row = (key: keyof typeof plan, owner: "systems" | "buying" | "direction", kind: "corrective_action" | "supplier_unreviewed" | "continuity_test", late = false): Row => ({
    key, name: s(key), detail: t(`kinds.${kind}`), cells: [s(owner), day(plan[key])],
    state: <Badge state={late ? "actionOverdue" : "actionOpen"}>{late ? t("late") : c("status.open")}</Badge>,
  });
  return <Register title={t("title")} head={[t("what"), t("person"), c("due"), s("state")]}
    rows={[row("supplier", "buying", "supplier_unreviewed", true), row("accounts", "systems", "corrective_action"), row("restore", "direction", "continuity_test")]} />;
}

function Policies() {
  const t = useTranslations("routines.policies");
  const s = useTranslations("landing.view.breadth.policies");
  const day = useDay();
  const { security } = fixture.breadth.policies;
  return <Register title={t("title")} head={[t("policyTitle"), t("version"), s("state")]} rows={[
    { key: "security", name: s("security"), detail: t("whereAtesta"), cells: [t("latest", { version: security.version, approver: s("approver"), date: day(security.approved) })], state: <Badge state="policyCurrent">{t("reviewBy", { date: day(security.review) })}</Badge> },
    { key: "remote", name: s("remote"), detail: t("whereLink"), cells: [t("never")], state: <Badge state="policyUnapproved">{t("unapproved")}</Badge> },
  ]} />;
}

function Privacy() {
  const t = useTranslations("privacy");
  const s = useTranslations("landing.view.breadth.privacy");
  const { payroll } = fixture.breadth.privacy;
  return <Register title={t("activities")} head={[t("activityColumn"), t("roleColumn"), t("impactColumn"), t("state")]} rows={[
    { key: "payroll", name: s("payroll"), detail: s("payrollWhy"), cells: [t("roles.controller"), t("impactStates.not_screened")], state: <Badge state="activityIncomplete">{t("missingCount", { count: payroll })}</Badge> },
    { key: "cameras", name: s("cameras"), detail: s("camerasWhy"), cells: [t("roles.controller"), t("impactStates.not_needed")], state: <Badge state="activityComplete">{t("nothingMissing")}</Badge> },
  ]} />;
}

function Risks() {
  const t = useTranslations("risks");
  const s = useTranslations("landing.view.breadth.risks");
  const row = (key: "ransomware" | "client" | "law", treatment: "mitigate" | "share" | "accept", above = false): Row => ({
    key, name: s(`${key}.name`), detail: t(`categories.${({ ransomware: "technology", client: "financial", law: "legal" } as const)[key]}`),
    cells: [s(`${key}.level`), t(`evaluation.treatments.${treatment}`)],
    state: above ? <Badge state="riskAboveLimit">{t("states.above")}</Badge> : <Badge state="riskWithinLimit">{t("states.within")}</Badge>,
  });
  return <Register title={t("list")} head={[t("risk"), t("residual"), t("treatment"), t("state")]}
    rows={[row("ransomware", "mitigate", true), row("client", "share"), row("law", "accept")]} />;
}

function Suppliers() {
  const t = useTranslations("routines.suppliers");
  const s = useTranslations("landing.view.breadth.suppliers");
  const day = useDay();
  const { cloud, payroll } = fixture.breadth.suppliers;
  return <Register title={s("table")} head={[t("supplier"), t("criticality"), t("documents"), t("review")]} rows={[
    { key: "cloud", name: s("cloud.name"), detail: s("cloud.service"), cells: [t("criticalities.critical"), t("inForce", cloud)], state: <Badge state="supplierCurrent">{t("reviewBy", { date: day(cloud.review) })}</Badge> },
    { key: "payroll", name: s("payroll.name"), detail: s("payroll.service"), cells: [t("criticalities.important"), t("inForce", payroll)], state: <Badge state="supplierUnreviewed">{t("unreviewed")}</Badge> },
  ]} />;
}

function Audits() {
  const t = useTranslations("routines.audits");
  const s = useTranslations("landing.view.breadth.audits");
  const day = useDay();
  const { access, backups } = fixture.breadth.audits;
  return <Register title={s("table")} head={[t("audit"), t("auditor"), t("findings"), t("status")]} rows={[
    { key: "access", name: s("access.name"), detail: s("access.scope"), cells: [s("access.auditor"), t("findingCounts", access)], state: <Badge state="auditConcluded">{t("concludedOn", { date: day(access.on) })}</Badge> },
    { key: "backups", name: s("backups.name"), detail: s("backups.scope"), cells: [t("undecided"), t("findingCounts", backups)], state: <Badge state="auditPlanned">{t("plannedFor", { date: day(backups.on) })}</Badge> },
  ]} />;
}

function Continuity() {
  const t = useTranslations("routines.continuity");
  const s = useTranslations("landing.view.breadth.continuity");
  const day = useDay();
  const span = useSpan();
  const { erp, mail } = fixture.breadth.continuity;
  return <Register title={s("table")} head={[t("service"), t("rto"), t("rpo"), t("lastTest"), t("status")]} rows={[
    { key: "erp", name: s("erp.name"), detail: s("erp.purpose"), cells: [span(erp.rto), span(erp.rpo), <>{day(erp.tested)}<span className="breadth-detail">{t("outcomes.with_problems")}</span></>], state: <Badge state="testProblems">{t("lastProblems")}</Badge> },
    { key: "mail", name: s("mail.name"), detail: s("mail.purpose"), cells: [span(mail.rto), span(mail.rpo), t("never")], state: <Badge state="continuityUnapproved">{t("unapproved")}</Badge> },
  ]} />;
}

function Governance() {
  const t = useTranslations("governance.objectives");
  const s = useTranslations("landing.view.breadth.governance");
  const format = useFormatter();
  const day = useDay();
  const { incidents, training } = fixture.breadth.governance;
  const hours = (value: number) => format.number(value, { style: "unit", unit: "hour", unitDisplay: "long" });
  const people = (value: number) => s("training.value", { value });
  return <Register title={t("title")} head={[t("objective"), t("last"), t("target"), t("dueOn"), t("status")]} rows={[
    { key: "incidents", name: s("incidents.name"), detail: s("incidents.indicator"), cells: [hours(incidents.last), t("targets.at_most", { value: hours(incidents.target) }), day(incidents.due)], state: <Badge state="objectiveOffTarget">{t("offTarget")}</Badge> },
    { key: "training", name: s("training.name"), detail: s("training.indicator"), cells: [people(training.last), t("targets.at_least", { value: people(training.target) }), day(training.due)], state: <Badge state="objectiveOnTarget">{t("onTarget")}</Badge> },
  ]} />;
}

/** The three statements a director reads first. The figures agree with the other views. */
function MonthlyReport() {
  const t = useTranslations("report");
  const link = (chunks: ReactNode) => <strong>{chunks}</strong>;
  const { report } = fixture.breadth;
  return <dl className="breadth-report">
    <div><dt>{t("where")}</dt><dd>{t.rich("whereText", { framework: fixture.framework, done: fixture.counts.implemented, total: fixture.counts.total, change: t("more", { value: report.more }), bare: report.bare, link })}</dd></div>
    <div><dt>{t("worse")}</dt><dd>{t.rich("worseIncidents", { ...report.incidents, link })}</dd></div>
    <div><dt>{t("decide")}</dt><dd>{t.rich("decideText", { list: () => <Decisions link={link} /> })}</dd></div>
  </dl>;
}

function Decisions({ link }: { link: (chunks: ReactNode) => ReactNode }) {
  const t = useTranslations("report");
  const format = useFormatter();
  return <>{format.list([<span key="plans">{t.rich("decidePlans", { value: 1, link })}</span>, <span key="above">{t.rich("decideAbove", { value: 1, link })}</span>], { type: "conjunction" })}</>;
}

export const VIEWS = { plan: Plan, risks: Risks, suppliers: Suppliers, policies: Policies, audits: Audits, continuity: Continuity, governance: Governance, privacy: Privacy, report: MonthlyReport } as const;
export const REGISTERS = Object.keys(VIEWS) as (keyof typeof VIEWS)[];

export function Breadth() {
  const t = useTranslations("landing.breadth");
  const landing = useTranslations("landing");
  const id = useId();
  const [selected, setSelected] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const select = (index: number) => {
    setSelected(index);
    tabs.current[index]?.focus();
    tabs.current[index]?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  };
  // Selection follows focus (tabs guide). `focusgroup` is not Baseline, so the arrows are handled here.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return; // Alt+Left is the browser's "back"
    const last = REGISTERS.length - 1;
    const to = { ArrowDown: selected === last ? 0 : selected + 1, ArrowRight: selected === last ? 0 : selected + 1,
      ArrowUp: selected === 0 ? last : selected - 1, ArrowLeft: selected === 0 ? last : selected - 1, Home: 0, End: last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    select(to);
  };
  return <section className="landing-band landing-breadth" aria-labelledby="breadth-title">
    <div className="landing-band-copy wide-head">
      <h2 id="breadth-title" className="landing-h2">{t("title")}</h2>
      <div>
        <p className="landing-statement">{t("body")}</p>
        <p className="breadth-sample"><span className="story-sample">{landing("sample")}</span></p>
      </div>
    </div>
    <div className="breadth">
      <div role="tablist" aria-labelledby="breadth-title" className="breadth-tabs" onKeyDown={onKeyDown}>{REGISTERS.map((key, i) => (
        <button key={key} type="button" role="tab" id={`${id}-${key}`} ref={(el) => { tabs.current[i] = el; }} aria-selected={i === selected} tabIndex={i === selected ? 0 : -1} onClick={() => select(i)}>{t(`${key}.title`)}</button>
      ))}</div>
      <SampleLabelled.Provider value>{REGISTERS.map((key, i) => {
        const View = VIEWS[key];
        return <div key={key} role="tabpanel" aria-labelledby={`${id}-${key}`} hidden={i !== selected}>
          <p className="breadth-line">{t(`${key}.line`)}</p>
          <ViewFrame label={t(`${key}.title`)} context={fixture.organization}><div className="lv-body"><View /></div></ViewFrame>
        </div>;
      })}</SampleLabelled.Provider>
    </div>
    <p className="breadth-also">{t("also")}</p>
  </section>;
}
