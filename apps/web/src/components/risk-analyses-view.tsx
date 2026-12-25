"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { type RiskAnalysisSummary, useCreateRiskAnalysis, useRiskAnalyses } from "@/lib/api/risk";
import { goTo } from "@/lib/navigation";
import { type Membership, orgHome, orgRiskAnalysis, orgRisks } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FormField } from "@atesta/ui/form";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { isoToday } from "./supplier-form";
import { RecordSummary, useRecordStates } from "./record-summary";

/** Risk analyses (risk-analysis spec): each one's size, and whether its residual risk is accepted. */
export function RiskAnalysesView({ org }: { org: Membership }) {
  const t = useTranslations("risk");
  const list = useRiskAnalyses(org.organization_id);
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("register"), href: orgRisks(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={isContributor(org.role) && list.data ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {isContributor(org.role) && list.data ? <CreateAnalysis orgId={org.organization_id} existing={list.data} panel={form} /> : null}
    {list.data?.length ? <RecordSummary state={states.risks(list.data)} /> : null}
    <Panel title={t("list")}>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="group" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("analysis")}</th><th scope="col">{t("size")}</th><th scope="col">{t("state")}</th></tr></thead>
          <tbody>{list.data.map((a) => <tr key={a.id}>
            <td data-label={t("analysis")}><Link href={orgRiskAnalysis(org.organization_id, a.id)} className="text-link underline">{a.title}</Link>
              {a.scope ? <span className="block text-sm text-muted">{a.scope}</span> : null}</td>
            <td data-label={t("size")} className="tabular-nums">{t("counts", { assets: a.assets, threats: a.threats })}</td>
            <td data-label={t("state")}><RiskState analysis={a} /></td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

/** Open, accepted until its next review, overdue for review, or replaced by a later copy. */
export function RiskState({ analysis }: { analysis: Pick<RiskAnalysisSummary, "acceptance" | "superseded"> }) {
  const t = useTranslations("risk.states");
  const format = useFormatter();
  if (!analysis.acceptance) return <Badge state="riskOpen">{t("open")}</Badge>;
  if (analysis.superseded) return <Badge state="riskReplaced">{t("replaced")}</Badge>;
  const { review_on } = analysis.acceptance;
  const date = format.dateTime(new Date(`${review_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  return review_on < isoToday()
    ? <Badge state="riskReviewOverdue">{t("overdue", { date })}</Badge>
    : <Badge state="riskAccepted">{t("accepted", { date })}</Badge>;
}

function CreateAnalysis({ orgId, existing, panel }: { orgId: string; existing: RiskAnalysisSummary[]; panel: CreateState }) {
  const t = useTranslations("risk");
  const create = useCreateRiskAnalysis(orgId);
  const ids = { title: useId(), scope: useId(), copy: useId() };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({ title: String(data.get("title") ?? ""), scope: String(data.get("scope") ?? ""), copy_from: String(data.get("copy_from") ?? "") || null }, { onSuccess: (a) => goTo(orgRiskAnalysis(orgId, a.id)) });
  }
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <form onSubmit={submit} className="form-grid">
      <FormField id={ids.title} label={t("analysisTitle")}><input id={ids.title} name="title" className="field" required maxLength={200} /></FormField>
      {existing.length > 0 ? <FormField id={ids.copy} label={t("copyFrom")} hint={t("copyHelp")}>
        <select id={ids.copy} name="copy_from" className="field" aria-describedby={`${ids.copy}-hint`}><option value="">{t("copyNone")}</option>
          {existing.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}</select></FormField> : null}
      <FormField id={ids.scope} label={t("scope")} hint={t("scopeHelp")} wide><textarea id={ids.scope} name="scope" className="field" maxLength={2000} aria-describedby={`${ids.scope}-hint`} /></FormField>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("start")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
  </CreatePanel>;
}
