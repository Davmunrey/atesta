"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type RiskMethod, useRiskMethod } from "@/lib/api/risk";
import { type RiskDetail, type RiskEvaluation, useCloseRisk, useReopenRisk, useRisk, useUpdateRisk } from "@/lib/api/risk-register";
import { type Membership, orgHome, orgRisks, orgSupplier } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { FormField } from "@atesta/ui/form";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { usePageShown } from "@/lib/late-answers";
import { useMe } from "./auth-gate";
import { ActionList } from "./corrective-actions";
import { RecordLinkPanels } from "./record-links";
import { useTerm } from "./risk-forms";
import { EvaluationForm, RiskForm } from "./risk-register-forms";
import { RiskStatus, useDay, usePerson } from "./risks-view";

type Section = { orgId: string; risk: RiskDetail; method: RiskMethod };

/** One risk (risk-register spec): what it is worth now, its tasks, its record and its history. */
export function RiskView({ org, riskId }: { org: Membership; riskId: string }) {
  const t = useTranslations("risks");
  const id = org.organization_id;
  const query = useRisk(id, riskId);
  const methodQuery = useRiskMethod(id);
  const crumbs = [{ label: org.organization_name, href: orgHome(id) }, { label: t("title"), href: orgRisks(id) }];
  const failed = query.isError ? query : methodQuery.isError ? methodQuery : null;
  if (failed) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={failed.error} onRetry={() => void failed.refetch()} /></>;
  if (!query.data || !methodQuery.data) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  const section = { orgId: id, risk: query.data, method: methodQuery.data };
  const open = query.data.status === "open";
  const admin = canReviewControls(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: query.data.title }]} title={query.data.title} description={query.data.description || undefined} actions={<RiskStatus risk={query.data} />} />
    <Evaluation {...section} canEdit={open && isContributor(org.role)} admin={admin} />
    <Tasks {...section} canEdit={open && admin} org={org} />
    <Profile {...section} canEdit={open && isContributor(org.role)} />
    <RecordLinkPanels org={org} kind="risk" id={riskId} />
    <History {...section} />
    {admin ? <Closing {...section} /> : null}
  </div>;
}

function Evaluation({ orgId, risk, method, canEdit, admin }: Section & { canEdit: boolean; admin: boolean }) {
  const t = useTranslations("risks.evaluation");
  const term = useTerm();
  const day = useDay();
  const [editing, setEditing] = useState(false);
  const e = risk.evaluation;
  const level = (risks: string, impact: string, likelihood: string) => <>{term(method.risks, risks)}
    <span className="block text-sm text-muted">{t("from", { impact: term(method.levels, impact), likelihood: term(method.likelihoods, likelihood) })}</span></>;
  return <Panel title={t("title")} description={e ? undefined : t("none")}
    actions={canEdit && !editing ? <button type="button" className={e ? "dashboard-button" : "button-primary"} onClick={() => setEditing(true)}>{t(e ? "again" : "start")}</button> : null}>
    {e ? <Facts>
      <Fact label={t("residualLevel")}>{level(e.residual_level, e.residual_impact, e.residual_likelihood)}</Fact>
      <Fact label={t("inherentLevel")}>{level(e.level, e.impact, e.likelihood)}</Fact>
      <Fact label={t("limit")}>{risk.limit ? term(method.risks, risk.limit) : <span className="text-muted">{t("noLimit")}</span>}</Fact>
      <Fact label={t("treatment")}>{t(`treatments.${e.treatment}`)}</Fact>
      {e.accepted_by ? <Fact label={t("acceptedBy")}>{e.accepted_by}</Fact> : null}
      {e.rationale ? <Fact label={t("why")}><span className="whitespace-pre-line">{e.rationale}</span></Fact> : null}
      <Fact label={t("evaluatedOn")}>{day(e.evaluated_on)}</Fact>
      <Fact label={t("reviewOn")}>{day(e.review_on)}</Fact>
    </Facts> : null}
    {editing ? <EvaluationForm orgId={orgId} risk={risk} method={method} limit={risk.limit} admin={admin} onDone={() => setEditing(false)} /> : null}
    {risk.evaluations.length > 1 ? <details className="action-history"><summary>{t("history", { count: risk.evaluations.length - 1 })}</summary>
      <ol className="update-list">{risk.evaluations.slice(1).map((x: RiskEvaluation) => <li key={x.recorded_at}>
        <span className="text-sm text-muted tabular-nums">{day(x.evaluated_on)}</span>
        <span className="text-sm">{t("line", { before: term(method.risks, x.level), after: term(method.risks, x.residual_level), treatment: t(`treatments.${x.treatment}`) })}
          {x.accepted_by ? <span className="block">{t("acceptedLine", { name: x.accepted_by })}</span> : null}{x.rationale ? <span className="action-text block">{x.rationale}</span> : null}</span>
      </li>)}</ol></details> : null}
  </Panel>;
}

function Tasks({ orgId, risk, canEdit, org }: Section & { canEdit: boolean; org: Membership }) {
  const t = useTranslations("risks.tasks");
  const { id } = useMe();
  const top = useRef<HTMLDivElement>(null);
  const shown = usePageShown();
  useEffect(() => { // a link from Mi trabajo lands here once the panels above have their height
    if (shown && window.location.hash === "#tasks") top.current?.scrollIntoView({ block: "start" });
  }, [shown]);
  return <Panel title={t("title")} help={t("help")}>
    <div ref={top} id="tasks" className="risk-tasks"><ActionList actions={risk.actions} empty={t("empty")} addLabel={t("add")} whatLabel={t("what")} orgId={orgId} parent={{ risk: risk.id }} canEdit={canEdit} role={org.role} userId={id} /></div>
  </Panel>;
}

function Profile({ orgId, risk, method, canEdit }: Section & { canEdit: boolean }) {
  const t = useTranslations("risks");
  const person = usePerson(orgId);
  const update = useUpdateRisk(orgId, risk.id);
  const [editing, setEditing] = useState<string | null>(null); // the version the form was opened on
  const controls = method.controls.filter((c) => risk.control_keys.includes(c.key)).map((c) => c.title_en);
  return <Panel title={t("profile")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(risk.version_id)}>{t("edit")}</button> : null}>
    {editing ? <RiskForm orgId={orgId} method={method} risk={risk} pending={update.isPending} error={update.error} submitLabel={t("save")}
      onSubmit={(body) => update.mutate({ ...body, version_id: editing }, { onSuccess: () => setEditing(null) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { update.reset(); setEditing(null); }}>{t("cancel")}</button>} />
      : <Facts>
        <Fact label={t("category")}>{t(`categories.${risk.category}`)}</Fact>
        <Fact label={t("owner")}>{person(risk.owner_user_id)}</Fact>
        {risk.supplier_id ? <Fact label={t("supplier")}><Link href={orgSupplier(orgId, risk.supplier_id)} className="text-link underline">{risk.supplier_name}</Link></Fact> : null}
        <Fact label={t("controls")}>{controls.length > 0 ? <ul>{controls.map((c) => <li key={c}>{c}</li>)}</ul> : <span className="text-muted">{t("noControls")}</span>}</Fact>
      </Facts>}
  </Panel>;
}

const FIELDS = { title: "name", description: "description", category: "category", owner_user_id: "owner", control_keys: "controls" } as const;

/** Each version against the one before it: what changed, or why it was closed or reopened. */
function History({ orgId, risk }: Section) {
  const t = useTranslations("risks");
  const format = useFormatter();
  const person = usePerson(orgId);
  return <Panel title={t("history")}><ol className="update-list">{risk.versions.map((v, i) => {
    const before = risk.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => String(v[k]) !== String(before[k])).map((k) => t(FIELDS[k])) : [];
    const what = !before ? t("recorded") : v.status !== before.status ? t(v.status === "closed" ? "closedLine" : "reopenedLine")
      : changed.length > 0 ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("unchanged");
    return <li key={v.recorded_at}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{what} · {person(v.recorded_by)}{v.note ? <span className="action-text block">{v.note}</span> : null}</span>
    </li>;
  })}</ol></Panel>;
}

function Closing({ orgId, risk }: Section) {
  const t = useTranslations("risks.closing");
  const cancel = useTranslations("risks")("cancel");
  const close = useCloseRisk(orgId, risk.id);
  const reopen = useReopenRisk(orgId, risk.id);
  const id = useId();
  const [asking, setAsking] = useState(false);
  const kind = risk.status === "open" ? "close" : "reopen";
  const change = kind === "close" ? close : reopen;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    change.mutate(String(new FormData(e.currentTarget).get("note") ?? ""), { onSuccess: () => setAsking(false) });
  }
  if (kind === "close" && risk.open_actions > 0) return <Panel title={t("close")}><p className="text-sm text-muted">{t("tasksFirst", { count: risk.open_actions })}</p></Panel>;
  return <Panel title={t(kind)} description={t(`${kind}Help`)}>
    {!asking ? <button type="button" className="dashboard-button" onClick={() => setAsking(true)}>{t(kind)}</button>
      : <form onSubmit={submit} className="form-grid" aria-label={t(kind)}>
        <FormField id={id} label={t(`${kind}Note`)} wide><textarea id={id} name="note" className="field" required maxLength={2000} /></FormField>
        <div className="form-actions"><button type="submit" className="button-primary" disabled={change.isPending}>{t(kind)}</button>
          <button type="button" className="dashboard-button" onClick={() => setAsking(false)}>{cancel}</button></div>
        {change.isError ? <ErrorMessage error={change.error} /> : null}
      </form>}
  </Panel>;
}
