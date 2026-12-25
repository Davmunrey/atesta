"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { type AssetDetail, useAsset, useChangeAsset } from "@/lib/api/assets";
import { useRiskMethod } from "@/lib/api/risk";
import { type Membership, orgAssets, orgHome, orgRiskAnalysis } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { announce } from "@atesta/ui/announcer";
import { Badge } from "@atesta/ui/badge";
import { useFormFocus } from "@atesta/ui/focus";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AssetForm } from "./asset-form";
import { RecordFacts, useDay } from "./record-facts";
import { RecordLinkPanels } from "./record-links";
import { useTerm } from "./risk-forms";

/** One asset of the inventory (linked-records spec): what it is, where it is used and its history. */
export function AssetView({ org, assetId }: { org: Membership; assetId: string }) {
  const t = useTranslations("assets");
  const day = useDay();
  const orgId = org.organization_id;
  const query = useAsset(orgId, assetId);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgAssets(orgId) }];
  if (!query.data) return <><PageHeader crumbs={crumbs} title={t("title")} />{query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />}</>;
  const asset = query.data;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: asset.name }]} title={asset.name} description={asset.description || undefined}
      actions={asset.ended_on ? <Badge state="assetEnded">{t("ended", { date: day(asset.ended_on) })}</Badge> : asset.owner ? undefined : <Badge state="assetUnowned">{t("unowned")}</Badge>} />
    <Profile orgId={orgId} asset={asset} canEdit={isContributor(org.role)} />
    <RecordLinkPanels org={org} kind="asset" id={asset.id} />
    <Panel title={t("usedIn")} help={t("usedInHelp")}>
      {asset.used_in.length === 0 ? <p className="text-muted">{t("notUsed")}</p>
        : <ul className="policy-list">{asset.used_in.map((a) => <li key={a.id}><Link href={orgRiskAnalysis(orgId, a.id)} className="text-link underline">{a.title}</Link>
          <span className="block text-sm text-muted">{t(a.accepted ? "accepted" : "draft")}</span></li>)}</ul>}
    </Panel>
    <Panel title={t("history")}><History asset={asset} /></Panel>
  </div>;
}

function Profile({ orgId, asset, canEdit }: { orgId: string; asset: AssetDetail; canEdit: boolean }) {
  const t = useTranslations("assets");
  const term = useTerm();
  const types = useRiskMethod(orgId).data?.asset_types ?? [];
  const change = useChangeAsset(orgId, asset.id);
  const [editing, setEditing] = useState<AssetDetail | null>(null); // the version the form was opened on
  const scope = useFormFocus<HTMLDivElement>(editing !== null);
  const done = () => { change.reset(); setEditing(null); };
  return <div ref={scope}><Panel title={t("profile")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" data-opens-form onClick={() => setEditing(asset)}>{t("edit")}</button> : null}>
    {editing ? <AssetForm orgId={orgId} asset={editing} pending={change.isPending} error={change.error} submitLabel={t("save")}
      onSubmit={(body) => change.mutate({ ...body, version_id: editing.version_id }, { onSuccess: () => { done(); announce(t("saved")); } })}
      cancel={<button type="button" className="dashboard-button" onClick={done}>{t("cancel")}</button>} />
      : <RecordFacts facts={[[t("type"), term(types, asset.asset_type)], [t("owner"), asset.owner], [t("location"), asset.location], [t("criticality"), asset.criticality ? t(`criticalities.${asset.criticality}`) : null]]} />}
  </Panel></div>;
}

const FIELDS = { name: "name", asset_type: "type", description: "description", owner: "owner", location: "location", criticality: "criticality", ended_on: "endedOn" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ asset }: { asset: AssetDetail }) {
  const t = useTranslations("assets");
  const format = useFormatter();
  return <ol className="update-list">{asset.versions.map((v, i) => {
    const before = asset.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => v[k] !== before[k]).map((k) => t(FIELDS[k])) : [];
    return <li key={v.id}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("recorded")}</span>
    </li>;
  })}</ol>;
}
