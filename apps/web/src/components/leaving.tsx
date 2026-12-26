"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { legalEntity } from "@/content/legal-entity";
import { useConnections } from "@/lib/api/connections";
import { useCancelClosure, useEndPause, usePause, useRequestClosure } from "@/lib/api/hooks";
import { useReadiness } from "@/lib/api/register-hooks";
import { type Membership, orgConnections, orgDossier } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { SidePanel } from "@atesta/ui/overlay";
import { Panel } from "@atesta/ui/page-frame";

const PROVIDERS = [["m365", "microsoft"], ["google_workspace", "google"]] as const;

/** What an owner takes with them (customer-experience spec): what people read first, then the raw copies, and last
 *  how to take Grulla out of the customer's own cloud. A suspended organization keeps the two exports only. */
export function TakeAway({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const path = `/api/v1/orgs/${encodeURIComponent(org.organization_id)}/export`;
  return <Panel title={t("exportTitle")} help={t("exportHelp")} className="panel-flow">
    <ul className="take-list">
      {org.suspended ? null : <Dossiers orgId={org.organization_id} />}
      <li><span><strong>{t("take.files")}</strong><span>{t("take.filesWhat")}</span></span>
        <a className="dashboard-button action-link" href={`${path}/files`} download aria-label={t("exportFiles")}>{t("take.download")}</a></li>
      <li><span><strong>{t("take.all")}</strong><span>{t("take.allWhat")}</span></span>
        <a className="dashboard-button action-link" href={path} download aria-label={t("exportAction")}>{t("take.download")}</a></li>
      {org.suspended ? null : <RemoveAccess orgId={org.organization_id} />}
    </ul>
  </Panel>;
}

function Dossiers({ orgId }: { orgId: string }) {
  const t = useTranslations("settings");
  const followed = (useReadiness(orgId).data ?? []).filter((r) => r.followed !== false && r.assessed > 0);
  return followed.map((r) => <li key={r.key}><span><strong>{t("take.dossier", { framework: r.name })}</strong><span>{t("take.dossierWhat")}</span></span>
    <Link className="dashboard-button action-link" href={orgDossier(orgId, r.key)} aria-label={t("take.openDossier", { framework: r.name })}>{t("take.open")}</Link></li>);
}

/** Read-only as it is, Grulla's access is the customer's to remove, in their own console. */
function RemoveAccess({ orgId }: { orgId: string }) {
  const t = useTranslations("settings");
  const connections = useConnections(orgId).data ?? [];
  return PROVIDERS.filter(([provider]) => connections.some((c) => c.provider === provider)).map(([provider, name]) => <li key={provider} className="take-steps">
    <details>
      <summary><strong>{t(`take.${name}`)}</strong></summary>
      <ol>{(["one", "two", "three"] as const).map((step) => <li key={step}>{t(`take.${name}Steps.${step}`)}</li>)}</ol>
      <p className="text-muted">{t("take.disconnectToo")} <Link href={orgConnections(orgId)} className="text-link underline">{t("take.connections")}</Link></p>
    </details>
  </li>);
}

/** The two ways out: a pause that keeps everything, and the closure that erases it 30 days later. */
export function LeaveAtesta({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const format = useFormatter();
  const id = useId();
  const request = useRequestClosure(org.organization_id);
  const cancel = useCancelClosure(org.organization_id);
  const pause = usePause(org.organization_id);
  const [typed, setTyped] = useState("");
  const [asking, setAsking] = useState<"pause" | "close" | null>(null);
  const closing = org.closure_erase_after;
  const day = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "long" });
  return <Panel title={t("leaveTitle")} className="danger-zone panel-flow">
    {org.suspended ? null : <div className="leave-choice">
      <h3>{t("pauseTitle")}</h3>
      {org.paused_at ? <><p role="status">{t("pausedSince", { date: day(org.paused_at) })}</p><p><Resume org={org} /></p></> : <>
        <p className="text-muted">{t("pauseWhat")}</p>
        <p><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setAsking("pause")}>{t("pauseAction")}</button></p></>}
    </div>}
    <div className="leave-choice">
      <h3>{t("closeTitle")}</h3>
      {closing ? <>
        <p role="status">{t("closing", { date: day(closing) })}</p>
        {org.closure_origin === "operator" ? <p className="text-muted">{t("closingByAtesta", { email: legalEntity.email })}</p> : <>
          {cancel.isError ? <ErrorMessage error={cancel.error} /> : null}
          <p><button type="button" className="dashboard-button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{t("cancelAction")}</button></p>
        </>}
      </> : <>
        <p className="text-muted">{t("closeWhat")}</p>
        <p><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setAsking("close")}>{t("closeAction")}</button></p></>}
    </div>
    {asking === "pause" && !org.paused_at ? <SidePanel title={t("pauseTitle")} onClose={() => setAsking(null)}><div className="grid gap-4">
      <ul className="grid list-disc gap-2 ps-5">{(["readOnly", "quiet", "dates"] as const).map((k) => <li key={k}>{t(`pauseHelp.${k}`)}</li>)}</ul>
      <p><button type="button" className="button-primary" disabled={pause.isPending} onClick={() => pause.mutate(undefined, { onSuccess: () => setAsking(null) })}>{t("pauseAction")}</button></p>
      {pause.isError ? <ErrorMessage error={pause.error} /> : null}
    </div></SidePanel> : null}
    {asking === "close" && !closing ? <SidePanel title={t("closeTitle")} onClose={() => setAsking(null)}><div className="grid gap-4">
      <p>{t("closeHelp")}</p>
      <p>{t("closeCopies")}</p>
      <p>{t("closeMail")}</p>
      <form className="grid justify-items-start gap-3" onSubmit={(e) => { e.preventDefault(); request.mutate(typed, { onSuccess: () => { setAsking(null); setTyped(""); } }); }}>
        <span className="flex flex-col gap-1">
          <label htmlFor={`${id}-name`}>{t("confirmLabel", { org: org.organization_name })}</label>
          <input id={`${id}-name`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="rounded-md border border-border bg-bg px-3 py-2" />
        </span>
        <button type="submit" disabled={typed !== org.organization_name || request.isPending} className="rounded-md bg-danger px-4 py-2 font-medium text-danger-fg">{t("closeAction")}</button>
      </form>
      {request.isError ? <ErrorMessage error={request.error} /> : null}
    </div></SidePanel> : null}
  </Panel>;
}

/** One press ends the pause, in the settings and in the notice above every page. */
export function Resume({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const end = useEndPause(org.organization_id);
  return <>
    <button type="button" className="dashboard-button" disabled={end.isPending} onClick={() => end.mutate()}>{t("resumeAction")}</button>
    {end.isError ? <ErrorMessage error={end.error} /> : null}
  </>;
}

/** Above every page while paused: everyone reads why nothing can be changed; an owner can end it here. */
export function PausedNotice({ org }: { org: Membership }) {
  const t = useTranslations("org");
  const format = useFormatter();
  if (!org.paused_at) return null;
  const date = format.dateTime(new Date(org.paused_at), { dateStyle: "long" });
  return <div className="notice notice-action" role="note"><Icon name="pending" />
    <span>{t(org.role === "owner" ? "pausedOwner" : "paused", { date })}</span>
    {org.role === "owner" ? <Resume org={org} /> : null}
  </div>;
}
