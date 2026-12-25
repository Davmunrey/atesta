"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Asset, type AssetInventory, useAssets, useBringInAssets, useCreateAsset, useReviewAssets } from "@/lib/api/assets";
import { useRiskMethod } from "@/lib/api/risk";
import { goTo } from "@/lib/navigation";
import { type Membership, orgAsset, orgHome } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { isoToday } from "@/lib/today";
import { announce } from "@atesta/ui/announcer";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FilterBar } from "@atesta/ui/lists";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AssetForm } from "./asset-form";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { useDay } from "./record-facts";
import { RecordSummary, useRecordStates } from "./record-summary";
import { useTerm } from "./risk-forms";

/** From this many on, the list can be searched. */
const SEARCHED = 12;

/** The asset inventory (linked-records spec): one list that every risk analysis draws on. */
export function AssetsView({ org }: { org: Membership }) {
  const t = useTranslations("assets");
  const orgId = org.organization_id;
  const query = useAssets(orgId);
  const create = useCreateAsset(orgId);
  const states = useRecordStates();
  const form = useCreatePanel();
  const reviewing = useCreatePanel();
  const edits = isContributor(org.role);
  const inventory = query.data;
  const inUse = inventory?.assets.filter((a) => !a.ended_on).length ?? 0;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={edits ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {edits ? <CreatePanel panel={form} title={t("create")} description={t("createHelp")}>
      <AssetForm orgId={orgId} pending={create.isPending} error={create.error} submitLabel={t("add")}
        onSubmit={(body) => create.mutate(body, { onSuccess: (a) => goTo(orgAsset(orgId, a.id)) })} />
    </CreatePanel> : null}
    {inventory && inUse > 0 ? <RecordSummary state={states.assets(inventory)} /> : null}
    {edits && inventory && inventory.missing > 0 ? <BringIn orgId={orgId} missing={inventory.missing} /> : null}
    <Panel>
      {!inventory ? query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />
        : inventory.assets.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <AssetTable orgId={orgId} assets={inventory.assets} />}
    </Panel>
    {inventory && inventory.assets.length > 0 ? <Panel title={t("reviews")} help={t("reviewsHelp")}
      actions={edits && inUse > 0 ? <CreateButton panel={reviewing} secondary>{t("addReview")}</CreateButton> : null}><Reviews reviews={inventory.reviews} /></Panel> : null}
    {edits && reviewing.open ? <AddReview orgId={orgId} panel={reviewing} /> : null}
  </div>;
}

function BringIn({ orgId, missing }: { orgId: string; missing: number }) {
  const t = useTranslations("assets");
  const bring = useBringInAssets(orgId);
  return <Panel title={t("missing", { count: missing })}>
    <p>{t("missingHelp")}</p>
    <div className="form-actions"><button type="button" className="dashboard-button" disabled={bring.isPending}
      onClick={() => bring.mutate(undefined, { onSuccess: () => announce(t("broughtIn")) })}>{t("bringIn")}</button></div>
    {bring.isError ? <ErrorMessage error={bring.error} /> : null}
  </Panel>;
}

const plain = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLocaleLowerCase();

function AssetTable({ orgId, assets }: { orgId: string; assets: Asset[] }) {
  const t = useTranslations("assets");
  const day = useDay();
  const term = useTerm();
  const types = useRiskMethod(orgId).data?.asset_types ?? [];
  const [search, setSearch] = useState("");
  const wanted = plain(search.trim());
  const shown = assets.filter((a) => !wanted || plain([a.name, a.owner, a.location, term(types, a.asset_type)].join(" ")).includes(wanted));
  const rows = [...shown.filter((a) => !a.ended_on), ...shown.filter((a) => a.ended_on)]; // those no longer in use, last
  return <>
    {assets.length > SEARCHED ? <FilterBar label={t("filter")}><label>{t("search")}<input type="search" className="field" value={search} onChange={(e) => setSearch(e.target.value)} /></label></FilterBar> : null}
    {rows.length === 0 ? <Empty>{t("noMatch")}</Empty> : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("asset")}</th><th scope="col">{t("owner")}</th><th scope="col">{t("location")}</th><th scope="col">{t("criticality")}</th><th scope="col">{t("analyses")}</th></tr></thead>
      <tbody>{rows.map((a) => <tr key={a.id}>
        <td data-label={t("asset")}><Link href={orgAsset(orgId, a.id)} className="text-link underline">{a.name}</Link><span className="block text-sm text-muted">{term(types, a.asset_type)}</span>
          {a.ended_on ? <Badge state="assetEnded">{t("ended", { date: day(a.ended_on) })}</Badge> : null}</td>
        <td data-label={t("owner")}>{a.owner || (a.ended_on ? "—" : <Badge state="assetUnowned">{t("unowned")}</Badge>)}</td>
        <td data-label={t("location")}>{a.location || "—"}</td>
        <td data-label={t("criticality")}>{a.criticality ? t(`criticalities.${a.criticality}`) : "—"}</td>
        <td data-label={t("analyses")} className="tabular-nums">{a.analyses}</td>
      </tr>)}</tbody>
    </table></div>}
  </>;
}

function Reviews({ reviews }: { reviews: AssetInventory["reviews"] }) {
  const t = useTranslations("assets");
  const day = useDay();
  if (reviews.length === 0) return <p className="text-muted">{t("noReviews")}</p>;
  return <ol className="update-list">{reviews.map((r) => <li key={r.id}>
    <span className="text-sm text-muted tabular-nums">{day(r.reviewed_on)}</span>
    <span>{t("reviewLine", { name: r.reviewer_name, count: r.in_use, unowned: r.unowned })}{r.note ? <span className="action-text block">{r.note}</span> : null}</span>
  </li>)}</ol>;
}

/** Mounted only while its panel is open, so a form that was closed starts empty the next time. */
function AddReview({ orgId, panel }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("assets");
  const review = useReviewAssets(orgId);
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = (name: string) => String(new FormData(e.currentTarget).get(name) ?? "");
    review.mutate({ reviewer_name: text("reviewer_name"), reviewed_on: text("reviewed_on"), note: text("note") }, { onSuccess: panel.close });
  }
  return <CreatePanel panel={panel} title={t("addReview")} description={t("addReviewHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-name`}>{t("reviewer")}</label><input id={`${id}-name`} name="reviewer_name" required maxLength={200} /></span>
      <span><label htmlFor={`${id}-on`}>{t("reviewedOn")}</label><input id={`${id}-on`} name="reviewed_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-note`}>{t("reviewNote")}</label><textarea id={`${id}-note`} name="note" rows={3} maxLength={2000} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={review.isPending}>{t("addReview")}</button></div>
      {review.isError ? <ErrorMessage error={review.error} /> : null}
    </form>
  </CreatePanel>;
}
