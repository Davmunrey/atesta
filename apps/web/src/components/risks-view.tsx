"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { useMembers } from "@/lib/api/hooks";
import { type RiskMethod, useRiskMethod } from "@/lib/api/risk";
import { CATEGORIES, type RiskRegister, type RiskSummary, type SupplierCandidate, risksCsvUrl, useCreateRisk, useRiskRegister } from "@/lib/api/risk-register";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgRisk, orgRiskAnalyses, orgRiskAnalysis, orgSupplierAssessment } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Fact, Facts } from "@atesta/ui/facts";
import { FilterBar } from "@atesta/ui/lists";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";
import { useTerm } from "./risk-forms";
import { AppetiteForm, RiskForm, riskLevel } from "./risk-register-forms";
import { RiskBadge } from "./supplier-risk";

export function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** A member's name. Auditors never see the member list, so for them an owner is only "assigned". */
export function usePerson(orgId: string) {
  const t = useTranslations("risks");
  const members = useMembers(orgId);
  return (id: string | null) => {
    if (!id) return t("noOwner");
    const found = members.data?.find((m) => m.user_id === id);
    return found ? found.display_name ?? found.email : t(members.isSuccess ? "formerMember" : "assigned");
  };
}

/** Risk register (risk-register spec): every risk of the organization by residual level, what the
 *  system analyses add, and the limit management accepts. */
export function RisksView({ org }: { org: Membership }) {
  const t = useTranslations("risks");
  const locale = useLocale();
  const id = org.organization_id;
  const query = useRiskRegister(id);
  const method = useRiskMethod(id);
  const states = useRecordStates();
  const failed = query.isError ? query : method.isError ? method : null;
  const writes = isContributor(org.role);
  const [chosen, setChosen] = useState<SupplierCandidate | null>(null);
  const opened = useCreatePanel();
  // the header button starts from nothing; a supplier's row starts from that supplier
  const form = { ...opened, close: () => { opened.close(); setChosen(null); } };
  const from = (supplier: SupplierCandidate) => { setChosen(supplier); opened.show(); };
  // a new register is its empty list and nothing else; the rest shows once it has something to say
  const some = Boolean(query.data && query.data.risks.length + query.data.analyses.length > 0);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={<>{query.data?.risks.length ? <a className="dashboard-button" href={risksCsvUrl(id, locale)} download>{t("csv")}</a> : null}
        {writes && method.data ? <CreateButton panel={form}>{t("create")}</CreateButton> : null}</>} />
    {writes && method.data ? <CreateRisk orgId={id} method={method.data} supplier={chosen} panel={form} /> : null}
    {query.data && some ? <RecordSummary state={states.register(query.data)} /> : null}
    {failed ? <LoadError error={failed.error} onRetry={() => void failed.refetch()} /> : !query.data || !method.data ? <Loading label={t("loading")} /> : <>
      <RiskList orgId={id} register={query.data} method={method.data} />
      {some ? <Analyses orgId={id} register={query.data} method={method.data} /> : null}
      {query.data.supplier_candidates.length > 0 ? <Candidates orgId={id} found={query.data.supplier_candidates} choose={writes ? from : null} /> : null}
      {some || query.data.appetite ? <Appetite orgId={id} register={query.data} method={method.data} admin={canReviewControls(org.role)} /> : null}
    </>}
  </div>;
}

type Section = { orgId: string; register: RiskRegister; method: RiskMethod };
type Cell = { impact: string; likelihood: string };

function RiskList({ orgId, register, method }: Section) {
  const t = useTranslations("risks");
  const term = useTerm();
  const person = usePerson(orgId);
  const day = useDay();
  const ids = { category: useId(), status: useId() };
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("open");
  const [cell, setCell] = useState<Cell | null>(null);
  const listed = register.risks.filter((r) => (!category || r.category === category) && (!status || r.status === status));
  const shown = listed.filter((r) => !cell || (r.evaluation?.residual_impact === cell.impact && r.evaluation.residual_likelihood === cell.likelihood));
  const clear = () => { setCategory(""); setStatus("open"); setCell(null); };
  if (register.risks.length === 0) return <Panel title={t("list")}
    actions={register.analyses.length === 0 ? <Link href={orgRiskAnalyses(orgId)} className="text-link text-sm action-link">{t("analyses.all")}</Link> : null}>
    <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty></Panel>;
  return <Panel title={t("list")}>
    <FilterBar label={t("filters")}>
      <label htmlFor={ids.category}>{t("category")}<select id={ids.category} className="field" value={category} onChange={(e) => { setCategory(e.target.value); setCell(null); }}>
        <option value="">{t("allCategories")}</option>{CATEGORIES.map((c) => <option key={c} value={c}>{t(`categories.${c}`)}</option>)}</select></label>
      <label htmlFor={ids.status}>{t("status")}<select id={ids.status} className="field" value={status} onChange={(e) => { setStatus(e.target.value); setCell(null); }}>
        <option value="open">{t("statuses.open")}</option><option value="closed">{t("statuses.closed")}</option><option value="">{t("statuses.all")}</option></select></label>
    </FilterBar>
    <RiskMatrix risks={listed} method={method} cell={cell} onCell={setCell} />
    {shown.length === 0 ? <Empty>{t("noMatch")} <button type="button" className="text-link underline" onClick={clear}>{t("clearFilters")}</button></Empty>
      : <div className="table-region" role="region" aria-label={t("table")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("risk")}</th><th scope="col">{t("residual")}</th><th scope="col">{t("treatment")}</th><th scope="col">{t("state")}</th></tr></thead>
        <tbody>{shown.map((r) => <tr key={r.id}>
          <td data-label={t("risk")}><Link href={orgRisk(orgId, r.id)} className="text-link underline">{r.title}</Link>
            <span className="block text-sm text-muted">{[t(`categories.${r.category}`), person(r.owner_user_id), r.supplier_name].filter(Boolean).join(" · ")}</span></td>
          <td data-label={t("residual")}>{r.evaluation ? term(method.risks, r.evaluation.residual_level) : "—"}</td>
          <td data-label={t("treatment")}>{r.evaluation ? t(`evaluation.treatments.${r.evaluation.treatment}`) : "—"}
            {r.open_actions > 0 ? <span className="block text-sm text-muted">{t("openTasks", { count: r.open_actions })}</span> : null}</td>
          <td data-label={t("state")}><RiskStatus risk={r} />
            {r.evaluation && r.status === "open" && !r.review_overdue ? <span className="block text-sm text-muted">{t("reviewBy", { date: day(r.evaluation.review_on) })}</span> : null}</td>
        </tr>)}</tbody>
      </table></div>}
  </Panel>;
}

/** What a risk needs, most urgent first: a value, a decision above the limit, its review; or nothing. */
export function RiskStatus({ risk }: { risk: RiskSummary }) {
  const t = useTranslations("risks.states");
  const day = useDay();
  if (risk.status === "closed") return <Badge state="riskClosed">{t("closed")}</Badge>;
  if (!risk.evaluation) return <Badge state="riskUnevaluated">{t("unevaluated")}</Badge>;
  if (risk.review_overdue) return <Badge state="riskReviewOverdue">{t("reviewOverdue", { date: day(risk.evaluation.review_on) })}</Badge>;
  if (risk.above_appetite) return risk.needs_decision ? <Badge state="riskAboveLimit">{t("above")}</Badge> : <Badge state="riskAcceptedAbove">{t("acceptedAbove")}</Badge>;
  return risk.above_appetite === null ? <Badge state="riskNoLimit">{t("noLimit")}</Badge> : <Badge state="riskWithinLimit">{t("within")}</Badge>;
}

/** Residual impact by likelihood. Each cell says its level in words, and pressing it filters the list. */
function RiskMatrix({ risks, method, cell, onCell }: { risks: RiskSummary[]; method: RiskMethod; cell: Cell | null; onCell: (cell: Cell | null) => void }) {
  const t = useTranslations("risks.matrix");
  const term = useTerm();
  const count = (impact: string, likelihood: string) => risks.filter((r) => r.evaluation?.residual_impact === impact && r.evaluation.residual_likelihood === likelihood).length;
  if (!risks.some((r) => r.evaluation)) return null;
  return <div className="table-region risk-matrix-region" role="region" aria-label={t("title")} tabIndex={0}><table className="risk-matrix">
    <caption>{t("title")}<span className="block text-sm text-muted">{t("help")}</span></caption>
    <thead><tr><th scope="col">{t("corner")}</th>{method.likelihoods.map((l) => <th key={l.key} scope="col">{term(method.likelihoods, l.key)}</th>)}</tr></thead>
    <tbody>{method.levels.toReversed().map((i) => {
      const counts = method.likelihoods.map((l) => count(i.key, l.key));
      return <tr key={i.key} data-empty={counts.every((n) => n === 0) || undefined}><th scope="row">{term(method.levels, i.key)}</th>{method.likelihoods.map((l, n) => {
        const level = riskLevel(method, i.key, l.key);
        const pressed = cell?.impact === i.key && cell.likelihood === l.key;
        return <td key={l.key} data-label={term(method.likelihoods, l.key)} data-empty={counts[n] === 0 || undefined} data-tone={tone(method, level)}>
          <span className="risk-level">{term(method.risks, level)}</span>
          {counts[n]! > 0 ? <button type="button" className="dashboard-button" aria-pressed={pressed} onClick={() => onCell(pressed ? null : { impact: i.key, likelihood: l.key })}>{t("count", { count: counts[n]! })}</button> : null}</td>;
      })}</tr>;
    })}</tbody>
  </table></div>;
}

/** The top level and the next one stand out; the words carry the level, never the tint alone. */
function tone(method: RiskMethod, level: string | null): "high" | "raised" | undefined {
  const fromTop = method.risks.length - 1 - method.risks.findIndex((r) => r.key === level);
  return fromTop === 0 ? "high" : fromTop === 1 ? "raised" : undefined;
}

/** Accepted system analyses, read live: they feed the register and nobody copies a risk by hand. */
function Analyses({ orgId, register, method }: Section) {
  const t = useTranslations("risks.analyses");
  const states = useTranslations("risks.states");
  const term = useTerm();
  const day = useDay();
  return <Panel title={t("title")} help={t("help")} actions={<Link href={orgRiskAnalyses(orgId)} className="text-link text-sm action-link">{t("all")}</Link>}>
    {register.analyses.length === 0 ? <Empty>{t("empty")}</Empty> : <div className="table-region" role="region" aria-label={t("table")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("analysis")}</th><th scope="col">{t("residual")}</th><th scope="col">{t("threats")}</th><th scope="col">{t("state")}</th></tr></thead>
      <tbody>{register.analyses.map((a) => {
        const date = day(a.review_on);
        return <tr key={a.id}>
          <td data-label={t("analysis")}><Link href={orgRiskAnalysis(orgId, a.id)} className="text-link underline">{a.title}</Link><span className="block text-sm text-muted">{a.method_name}</span></td>
          <td data-label={t("residual")}>{a.residual_level ? term(method.risks, a.residual_level) : t("noRisk")}</td>
          <td data-label={t("threats")}>{method.risks.toReversed().filter((r) => a.residual[r.key]).map((r) => t("level", { level: term(method.risks, r.key), count: a.residual[r.key]! })).join(" · ") || "—"}
            {a.above_appetite ? <span className="block text-sm text-muted">{t("above", { count: a.above_appetite })}</span> : null}</td>
          <td data-label={t("state")}>{a.review_overdue ? <Badge state="riskReviewOverdue">{states("reviewOverdue", { date })}</Badge>
            : a.needs_decision ? <Badge state="riskAboveLimit">{states("above")}</Badge>
            : a.above_appetite ? <Badge state="riskAcceptedAbove">{states("acceptedAbove")}</Badge> : <Badge state="riskAccepted">{t("accepted", { date })}</Badge>}</td>
        </tr>;
      })}</tbody>
    </table></div>}
  </Panel>;
}

function Appetite({ orgId, register: { appetite }, method, admin }: Section & { admin: boolean }) {
  const t = useTranslations("risks.appetite");
  const r = useTranslations("risks");
  const term = useTerm();
  const day = useDay();
  const [editing, setEditing] = useState(false);
  return <Panel title={t("title")} help={t("help")}
    actions={admin && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(true)}>{t(appetite ? "change" : "set")}</button> : null}>
    {appetite ? <Facts>
      {CATEGORIES.map((c) => { const limit = appetite.limits[c]; return <Fact key={c} label={r(`categories.${c}`)}>{limit ? t("upTo", { level: term(method.risks, limit) }) : <span className="text-muted">{t("none")}</span>}</Fact>; })}
      {appetite.statement ? <Fact label={t("statement")}><span className="whitespace-pre-line">{appetite.statement}</span></Fact> : null}
      <Fact label={t("approval")}>{t("approved", { name: appetite.approver_name, date: day(appetite.approved_on) })}</Fact>
    </Facts> : editing ? null : <Empty>{t(admin ? "empty" : "emptyReader")}</Empty>}
    {editing ? <AppetiteForm orgId={orgId} method={method} current={appetite} onDone={() => setEditing(false)} /> : null}
  </Panel>;
}

/** Suppliers a person evaluated as high risk and no risk answers to. Choosing one only fills in the form. */
function Candidates({ orgId, found, choose }: { orgId: string; found: SupplierCandidate[]; choose: ((supplier: SupplierCandidate) => void) | null }) {
  const t = useTranslations("risks.candidates");
  return <Panel title={t("title")} help={t("help")}>
    <div className="table-region" role="region" aria-label={t("table")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("supplier")}</th><th scope="col">{t("level")}</th>{choose ? <th scope="col"><span className="sr-only">{t("action")}</span></th> : null}</tr></thead>
      <tbody>{found.map((s) => <tr key={s.supplier_id}>
        <td data-label={t("supplier")}><Link href={orgSupplierAssessment(orgId, s.assessment_id)} className="text-link underline">{s.name}</Link><span className="block text-sm text-muted">{s.service}</span></td>
        <td data-label={t("level")}><RiskBadge level={s.level} /></td>
        {choose ? <td data-label={t("action")}><button type="button" className="dashboard-button" onClick={() => choose(s)}>{t("record")}{" "}<span className="sr-only">{t("of", { name: s.name })}</span></button></td> : null}
      </tr>)}</tbody>
    </table></div>
  </Panel>;
}

function CreateRisk({ orgId, method, supplier, panel }: { orgId: string; method: RiskMethod; supplier: SupplierCandidate | null; panel: CreateState }) {
  const t = useTranslations("risks");
  const create = useCreateRisk(orgId);
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <RiskForm orgId={orgId} method={method} pending={create.isPending} error={create.error} submitLabel={t("add")}
      initial={supplier ? { title: t("candidates.riskTitle", { name: supplier.name }).slice(0, 200), supplier_id: supplier.supplier_id } : undefined}
      onSubmit={(body) => create.mutate(body, { onSuccess: (r) => goTo(orgRisk(orgId, r.id)) })} />
  </CreatePanel>;
}
