"use client";

import { useFormatter, useTranslations } from "next-intl";
import Link from "next/link";
import { Fragment, useState } from "react";
import { useAssets } from "@/lib/api/assets";
import { type RiskAnalysis, type RiskAsset, type RiskMethod, type RiskThreat, riskCsvUrl, useRemoveAsset, useRemoveThreat, useRiskAnalysis, useRiskMethod, useTakeAssets } from "@/lib/api/risk";
import { type Membership, orgAssets, orgHome, orgImport, orgRiskAnalyses, orgRisks } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { AcceptanceForm, AssetForm, ThreatForm, useTerm } from "./risk-forms";
import { RiskState } from "./risk-analyses-view";

type Section = { orgId: string; analysis: RiskAnalysis; method: RiskMethod; canEdit: boolean };

/** One risk analysis: assets, threats with the risk the method's tables give, and the acceptance
 *  of what remains (risk-analysis spec). */
export function RiskAnalysisView({ org, analysisId }: { org: Membership; analysisId: string }) {
  const t = useTranslations("risk");
  const id = org.organization_id;
  const query = useRiskAnalysis(id, analysisId);
  const methodQuery = useRiskMethod(id);
  const crumbs = [{ label: org.organization_name, href: orgHome(id) }, { label: t("register"), href: orgRisks(id) }, { label: t("title"), href: orgRiskAnalyses(id) }];
  const failed = query.isError ? query : methodQuery.isError ? methodQuery : null;
  if (failed) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={failed.error} onRetry={() => void failed.refetch()} /></>;
  if (!query.data || !methodQuery.data) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  const analysis = query.data;
  const method = methodQuery.data;
  const section = { orgId: id, analysis, method, canEdit: !analysis.acceptance && isContributor(org.role) };
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: analysis.title }]} title={analysis.title} description={analysis.scope || undefined}
      actions={<><RiskState analysis={analysis} />{analysis.threats > 0 ? <a className="dashboard-button" href={riskCsvUrl(id, analysis.id)} download>{t("csv")}</a> : null}</>} />
    <Acceptance section={section} admin={canReviewControls(org.role)} />
    <Assets {...section} />
    <Threats {...section} />
    <p className="text-sm text-muted">{t("source", { method: method.name })} {method.reviewed_by ? null : t("candidate")}{" "}
      {method.sources.map((s, i) => <Fragment key={s.url}>{i > 0 ? " · " : null}<a className="text-link underline" lang="es" href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a></Fragment>)}</p>
  </div>;
}

function Acceptance({ section: { orgId, analysis, method }, admin }: { section: Section; admin: boolean }) {
  const t = useTranslations("risk.acceptance");
  const format = useFormatter();
  const term = useTerm();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" });
  const levels = method.risks.toReversed().filter((r) => analysis.residual[r.key]);
  const accepted = analysis.acceptance;
  return <Panel title={t("title")} description={accepted ? undefined : t("help")}>
    <Facts>
      <Fact label={t("residual")}>{levels.length === 0 ? t("none") : levels.map((r) => t("level", { level: term(method.risks, r.key), threats: analysis.residual[r.key]! })).join(" · ")}</Fact>
      {accepted ? <>
        <Fact label={t("approver")}>{accepted.approver_name}</Fact>
        <Fact label={t("acceptedOn")}>{day(accepted.accepted_on)}</Fact>
        <Fact label={t("reviewOn")}>{day(accepted.review_on)}</Fact>
      </> : null}
    </Facts>
    {accepted ? <p className="mt-3 text-sm text-muted">{t("locked")}</p> : <div className="mt-4">{admin ? <AcceptanceForm orgId={orgId} analysis={analysis} /> : <p className="text-sm text-muted">{t("adminOnly")}</p>}</div>}
  </Panel>;
}

/** An action that removes a row asks first, in place. */
function RemoveButton({ label, question, pending, onConfirm }: { label: string; question: string; pending: boolean; onConfirm: () => void }) {
  const t = useTranslations("risk");
  const [asking, setAsking] = useState(false);
  if (!asking) return <button type="button" className="dashboard-button" aria-label={label} onClick={() => setAsking(true)}>{t("remove")}</button>;
  return <span className="confirm-row"><span>{question}</span>
    <button type="button" className="button-danger" disabled={pending} onClick={onConfirm}>{t("removeConfirm")}</button>
    <button type="button" className="dashboard-button" onClick={() => setAsking(false)}>{t("cancel")}</button></span>;
}

function Assets(section: Section) {
  const { orgId, analysis, method, canEdit } = section;
  const t = useTranslations("risk.asset");
  const term = useTerm();
  const remove = useRemoveAsset(orgId, analysis.id);
  const taking = useCreatePanel();
  const [open, setOpen] = useState<string | null>(null); // an asset id, "new", or nothing
  const names = new Map(analysis.asset_rows.map((a) => [a.asset_id, a.name]));
  const values = (a: RiskAsset) => method.dimensions.filter((d) => a.accumulated[d.key]);
  return <Panel title={t("title")} description={t("help")}>
    {analysis.asset_rows.length === 0 ? <Empty>{t("empty")}</Empty> : <div className="table-region" role="region" aria-label={t("table")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("name")}</th><th scope="col">{t("value")}</th><th scope="col">{t("dependsOn")}</th>{canEdit ? <th scope="col">{t("actions")}</th> : null}</tr></thead>
      <tbody>{analysis.asset_rows.map((a) => <Fragment key={a.asset_id}>
        <tr>
          <td data-label={t("name")}>{a.name}<span className="block text-sm text-muted">{term(method.asset_types, a.asset_type)}{a.owner ? ` · ${a.owner}` : null}</span></td>
          <td data-label={t("value")}>{values(a).length === 0 ? <span className="text-muted">{t("noValue")}</span> : <ul>{values(a).map((d) => <li key={d.key}>
            {term(method.dimensions, d.key)}: {term(method.levels, a.accumulated[d.key])}{a.accumulated[d.key] !== a.values[d.key] ? <span className="text-sm text-muted"> {t("inherited")}</span> : null}</li>)}</ul>}</td>
          <td data-label={t("dependsOn")}>{a.depends_on.length === 0 ? "—" : a.depends_on.map((d) => names.get(d)).join(", ")}</td>
          {canEdit ? <td data-label={t("actions")}><div className="confirm-row">
            <button type="button" className="dashboard-button" aria-expanded={open === a.asset_id} aria-label={t("editNamed", { name: a.name })} onClick={() => setOpen(open === a.asset_id ? null : a.asset_id)}>{t("edit")}</button>
            <RemoveButton label={t("removeNamed", { name: a.name })} question={t("removeQuestion")} pending={remove.isPending} onConfirm={() => remove.mutate(a.asset_id)} /></div></td> : null}
        </tr>
        {canEdit && open === a.asset_id ? <tr className="row-detail"><td colSpan={4} data-label={t("edit")}><AssetForm {...section} asset={a} onDone={() => setOpen(null)} /></td></tr> : null}
      </Fragment>)}</tbody>
    </table></div>}
    {remove.isError ? <ErrorMessage error={remove.error} /> : null}
    {canEdit ? open === "new" ? <AssetForm {...section} onDone={() => setOpen(null)} />
      : <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => setOpen("new")}>{t("add")}</button>
        <CreateButton panel={taking} secondary>{t("take")}</CreateButton>
        <Link className="dashboard-button" href={orgImport(orgId, { analysis: analysis.id })}>{t("import")}</Link></div> : null}
    {canEdit ? <CreatePanel panel={taking} title={t("take")} description={t("takeHelp")}><TakeAssets {...section} close={taking.close} /></CreatePanel> : null}
  </Panel>;
}

/** Assets of the inventory that this draft does not have (linked-records spec). */
function TakeAssets({ orgId, analysis, method, close }: Section & { close: () => void }) {
  const t = useTranslations("risk.asset");
  const term = useTerm();
  const query = useAssets(orgId);
  const take = useTakeAssets(orgId, analysis.id);
  const [chosen, setChosen] = useState<string[]>([]);
  if (!query.data) return query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading />;
  const here = new Set(analysis.asset_rows.flatMap((a) => [a.asset_id, a.name.toLocaleLowerCase()]));
  const others = query.data.assets.filter((a) => !a.ended_on && !here.has(a.id) && !here.has(a.name.toLocaleLowerCase()));
  if (others.length === 0) return <p>{t("takeNone")} <Link href={orgAssets(orgId)} className="text-link underline">{t("takeOpen")}</Link></p>;
  const all = chosen.length === others.length;
  return <form className="register-form" aria-label={t("take")} onSubmit={(e) => { e.preventDefault(); take.mutate(chosen, { onSuccess: close }); }}>
    <button type="button" className="dashboard-button justify-self-start" onClick={() => setChosen(all ? [] : others.map((a) => a.id))}>{t(all ? "takeClear" : "takeAll", { count: others.length })}</button>
    <fieldset><legend className="sr-only">{t("title")}</legend><div className="risk-choices">{others.map((a) => <label key={a.id} className="checkbox-row"><input type="checkbox" checked={chosen.includes(a.id)}
      onChange={(e) => setChosen(e.target.checked ? [...chosen, a.id] : chosen.filter((c) => c !== a.id))} /><span>{a.name}<span className="block text-muted">{term(method.asset_types, a.asset_type)}</span></span></label>)}</div></fieldset>
    {take.isError ? <ErrorMessage error={take.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={take.isPending || chosen.length === 0}>{t("takeChosen", { count: chosen.length })}</button></div>
  </form>;
}

function Threats(section: Section) {
  const { orgId, analysis, method, canEdit } = section;
  const t = useTranslations("risk.threat");
  const term = useTerm();
  const remove = useRemoveThreat(orgId, analysis.id);
  const [open, setOpen] = useState<string | null>(null);
  const names = new Map(analysis.asset_rows.map((a) => [a.asset_id, a.name]));
  const titles = new Map(method.threats.map((m) => [m.code, m.title_es]));
  const key = (r: RiskThreat) => `${r.asset_id}:${r.threat}`;
  const risk = (r: RiskThreat["potential"]) => r.risk ? term(method.risks, r.risk) : <span className="text-muted">{t("noRisk")}</span>;
  return <Panel title={t("title")} description={t("help")}>
    {analysis.threat_rows.length === 0 ? <Empty>{t(analysis.assets === 0 ? "needsAssets" : "empty")}</Empty> : <div className="table-region" role="region" aria-label={t("table")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("threat")}</th><th scope="col">{t("potential")}</th><th scope="col">{t("residual")}</th><th scope="col">{t("treatment")}</th>{canEdit ? <th scope="col">{t("actions")}</th> : null}</tr></thead>
      <tbody>{analysis.threat_rows.map((r) => <Fragment key={key(r)}>
        <tr>
          <td data-label={t("threat")}><span className="requirement-code">{r.threat}</span> <span lang="es">{titles.get(r.threat)}</span><span className="block text-sm text-muted">{names.get(r.asset_id)}</span></td>
          <td data-label={t("potential")}>{risk(r.potential)}</td>
          <td data-label={t("residual")}>{r.residual ? risk(r.residual) : <Badge state="riskUnfinished">{t("unfinished")}</Badge>}</td>
          <td data-label={t("treatment")}>{r.treatment ? t(`treatments.${r.treatment}`) : <Badge state="riskUnfinished">{t("undecided")}</Badge>}{r.action ? <span className="block text-sm text-muted">{r.action}{r.responsible ? ` · ${r.responsible}` : null}</span> : null}</td>
          {canEdit ? <td data-label={t("actions")}><div className="confirm-row">
            <button type="button" className="dashboard-button" aria-expanded={open === key(r)} aria-label={t("editNamed", { code: r.threat })} onClick={() => setOpen(open === key(r) ? null : key(r))}>{t("edit")}</button>
            <RemoveButton label={t("removeNamed", { code: r.threat })} question={t("removeQuestion")} pending={remove.isPending} onConfirm={() => remove.mutate({ asset_id: r.asset_id, threat: r.threat })} /></div></td> : null}
        </tr>
        {canEdit && open === key(r) ? <tr className="row-detail"><td colSpan={5} data-label={t("edit")}><ThreatForm {...section} threat={r} onDone={() => setOpen(null)} /></td></tr> : null}
      </Fragment>)}</tbody>
    </table></div>}
    {remove.isError ? <ErrorMessage error={remove.error} /> : null}
    {canEdit && analysis.assets > 0 ? open === "new" ? <ThreatForm {...section} onDone={() => setOpen(null)} />
      : <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => setOpen("new")}>{t("add")}</button></div> : null}
  </Panel>;
}
