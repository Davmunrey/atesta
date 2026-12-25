"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { type LinkedKind, type LinkedRecord, type RecordLinks, type StoppedService, useRecordLinks, useSetRecordLink } from "@/lib/api/record-links";
import { type Membership, orgAsset, orgAssets, orgContinuity, orgContinuityService, orgIncident, orgRisk, orgRisks, orgSupplier, orgSuppliers } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { announce } from "@atesta/ui/announcer";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { useSpan } from "./duration";

const PAGE: Record<LinkedKind, (orgId: string, id: string) => string> = { supplier: orgSupplier, asset: orgAsset, continuity: orgContinuityService, incident: orgIncident, risk: orgRisk };
type Named = Exclude<LinkedKind, "incident">;
const LIST: Record<Named, (orgId: string) => string> = { supplier: orgSuppliers, asset: orgAssets, continuity: orgContinuity, risk: orgRisks };
/** What each record can name, as the API allows it. */
const NAMES: Record<LinkedKind, readonly Named[]> = { supplier: [], risk: [], continuity: ["supplier", "asset"], asset: ["supplier", "asset"], incident: ["supplier", "continuity", "asset", "risk"] };
const STOPPING = ["supplier", "asset", "incident"] as const satisfies readonly LinkedKind[];
const stopping = (kind: LinkedKind): kind is (typeof STOPPING)[number] => STOPPING.some((k) => k === kind);

/** What a record names, what names it and which services would stop if it fails (linked-records spec). */
export function RecordLinkPanels({ org, kind, id }: { org: Membership; kind: LinkedKind; id: string }) {
  const t = useTranslations("recordLinks");
  const orgId = org.organization_id;
  const query = useRecordLinks(orgId, kind, id);
  const adding = useCreatePanel();
  const names = NAMES[kind].length > 0;
  const edits = names && isContributor(org.role);
  const found = query.data;
  // A risk says nothing until an incident names it, so neither does its panel while it loads.
  if (!found && kind === "risk" && !query.isError) return null;
  if (!found) return <Panel title={t(stopping(kind) ? `stops.${kind}` : `title.${kind}`)}>{query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />}</Panel>;
  return <>
    {stopping(kind) ? <Panel title={t(`stops.${kind}`)} help={t("stopsHelp")}><Stops orgId={orgId} kind={kind} found={found} /></Panel> : null}
    {names || found.linked_from.length > 0 ? <Panel title={t(`title.${kind}`)} help={names ? t(`help.${kind as "continuity" | "asset" | "incident"}`) : undefined}
      actions={edits ? <CreateButton panel={adding} secondary>{t("add")}</CreateButton> : null}>
      {names ? <Links orgId={orgId} kind={kind} id={id} links={found.links} edits={edits} /> : null}
      {found.linked_from.length > 0 ? <>
        {names ? <h3 className="panel-subtitle">{t("linkedFrom")}</h3> : null}
        <ul className="policy-list">{found.linked_from.map((r) => <li key={`${r.kind}:${r.id}`}><Record orgId={orgId} record={r} /></li>)}</ul>
      </> : null}
    </Panel> : null}
    {edits && adding.open ? <AddLink orgId={orgId} kind={kind} id={id} choices={found.choices} panel={adding} /> : null}
  </>;
}

function Record({ orgId, record: r }: { orgId: string; record: LinkedRecord }) {
  const t = useTranslations("recordLinks");
  return <span className="min-w-0 wrap-anywhere"><Link href={PAGE[r.kind](orgId, r.id)} className="text-link underline">{r.name}</Link>
    <span className="block text-sm text-muted">{t(`kinds.${r.kind}`)}{r.ended ? <> · {t(r.kind === "incident" || r.kind === "risk" ? "closed" : "ended")}</> : null}</span></span>;
}

function Links({ orgId, kind, id, links, edits }: { orgId: string; kind: LinkedKind; id: string; links: LinkedRecord[]; edits: boolean }) {
  const t = useTranslations("recordLinks");
  const change = useSetRecordLink(orgId, kind, id);
  if (links.length === 0) return <p className="text-muted">{t("none")}</p>;
  return <>
    <ul className="policy-list">{links.map((r) => <li key={`${r.kind}:${r.id}`}><div className="policy-row"><Record orgId={orgId} record={r} />
      {edits ? <button type="button" className="dashboard-button" disabled={change.isPending} aria-label={t("removeNamed", { name: r.name })}
        onClick={() => change.mutate({ to: r, linked: false }, { onSuccess: () => announce(t("removed")) })}>{t("remove")}</button> : null}</div></li>)}</ul>
    {change.isError ? <ErrorMessage error={change.error} /> : null}
  </>;
}

/** Mounted only while its panel is open, so a choice left behind is not there the next time. */
function AddLink({ orgId, kind, id, choices, panel }: { orgId: string; kind: LinkedKind; id: string; choices: LinkedRecord[]; panel: CreateState }) {
  const t = useTranslations("recordLinks");
  const format = useFormatter();
  const add = useSetRecordLink(orgId, kind, id);
  const field = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const chosen = choices.find((r) => `${r.kind}:${r.id}` === new FormData(e.currentTarget).get("record"));
    if (chosen) add.mutate({ to: chosen, linked: true }, { onSuccess: () => { panel.close(); announce(t("added")); } });
  }
  return <CreatePanel panel={panel} title={t("add")} description={t("addHelp")}>
    {choices.length === 0 ? <><p>{t("nothing", { kinds: format.list(NAMES[kind].map((k) => t(`plural.${k}`)), { type: "disjunction" }) })}</p>
      <ul className="policy-list">{NAMES[kind].map((k) => <li key={k}><Link href={LIST[k](orgId)} className="text-link underline">{t(`group.${k}`)}</Link></li>)}</ul></>
      : <form onSubmit={submit} className="routine-form">
        <span className="routine-form-wide"><label htmlFor={field}>{t("record")}</label><select id={field} name="record" required defaultValue="">
          <option value="" disabled>{t("choose")}</option>
          {NAMES[kind].map((k) => { const group = choices.filter((r) => r.kind === k); return group.length > 0 ? <optgroup key={k} label={t(`group.${k}`)}>{group.map((r) => <option key={r.id} value={`${r.kind}:${r.id}`}>{r.name}</option>)}</optgroup> : null; })}
        </select></span>
        <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("link")}</button></div>
        {add.isError ? <ErrorMessage error={add.error} /> : null}
      </form>}
  </CreatePanel>;
}

function Stops({ orgId, kind, found }: { orgId: string; kind: (typeof STOPPING)[number]; found: RecordLinks }) {
  const t = useTranslations("recordLinks");
  const format = useFormatter();
  const span = useSpan();
  if (found.stops.length === 0) return <p className="text-muted">{t(`noStops.${kind}`)}{kind === "incident" ? null : <> <Link href={orgContinuity(orgId)} className="text-link underline">{t("openContinuity")}</Link></>}</p>;
  return <ul className="policy-list">{found.stops.map((s) => <li key={s.id}><div className="policy-row">
    <div className="min-w-0 wrap-anywhere">
      <Link href={orgContinuityService(orgId, s.id)} className="text-link underline">{s.name}</Link>
      <p className="text-sm">{t("times", { tolerated: span(s.tolerated_minutes), rto: span(s.rto_minutes) })}</p>
      {s.through.length > 0 ? <p className="text-sm text-muted">{t("through", { names: format.list(s.through, { type: "conjunction" }) })}</p> : null}
    </div>
    <PlanState service={s} /></div></li>)}</ul>;
}

/** Whether the plan can be relied on: the first thing it lacks, or that its last test worked. */
function PlanState({ service: s }: { service: StoppedService }) {
  const t = useTranslations("recordLinks.plan");
  if (!s.approved) return <Badge state="continuityUnapproved">{t("unapproved")}</Badge>;
  if (s.last_test === null) return <Badge state="continuityUntested">{t("untested")}</Badge>;
  return <Badge state={({ worked: "testWorked", with_problems: "testProblems", failed: "testFailed" } as const)[s.last_test]}>{t(s.last_test)}</Badge>;
}
