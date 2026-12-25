"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useId, useState } from "react";
import {
  CHANNEL_KINDS, type ChatDestination, type ChatKind, PERSON_KINDS, useAuthorizeSlack, useChangeKinds, useChat, useChatDeliveries,
  useRemoveChat, useTestChat,
} from "@/lib/api/chat";
import { rememberSlackOrg } from "@/lib/chat-return";
import { goTo } from "@/lib/navigation";
import type { Membership } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, Panel } from "@atesta/ui/page-frame";

const DELIVERY = { pending: "deliveryPending", sent: "deliveryDelivered", failed: "deliveryFailed", cancelled: "deliveryCancelled" } as const;

/** The channels Atesta writes to, for owners and admins (chat-notices spec). Nothing appears while
 *  both platforms are off and no channel was connected. */
export function ChatChannels({ orgId }: { orgId: string }) {
  const t = useTranslations("chat");
  const chat = useChat(orgId);
  if (chat.isError) return <Panel title={t("channels")}><LoadError error={chat.error} onRetry={() => void chat.refetch()} /></Panel>;
  if (!chat.data || (!chat.data.slack && !chat.data.teams && chat.data.channels.length === 0)) return null;
  const { slack, teams, teams_install_url: install, channels, limit } = chat.data;
  return <Panel title={t("channels")} description={t("channelsHelp")}>
    {channels.length === 0 ? <Empty>{t("noChannels")}</Empty> : <Destinations items={channels} orgId={orgId} name={t("channels")} kinds={CHANNEL_KINDS} />}
    <div className="chat-add">{channels.length >= limit ? <p className="text-sm text-muted">{t("full", { limit })}</p> : <>
      {slack ? <AddSlack orgId={orgId} /> : null}
      {teams ? <p className="text-sm">{install ? t.rich("addTeamsStore", { link: (c) => <a href={install} className="underline" target="_blank" rel="noreferrer">{c}</a> }) : t("addTeams")}</p> : null}
    </>}
    <p className="text-sm text-muted">{t("shares")}</p></div>
  </Panel>;
}

/** A person's own notices in Slack and Teams, on their notifications page. */
export function ChatMine({ org }: { org: Membership }) {
  const t = useTranslations("chat");
  const chat = useChat(org.organization_id);
  if (chat.isError) return <Panel title={t("mine")}><LoadError error={chat.error} onRetry={() => void chat.refetch()} /></Panel>;
  if (!chat.data || (chat.data.channels.length === 0 && chat.data.mine.length === 0)) return null;
  // Incident clocks go to owners and admins, as the emails do.
  const kinds = PERSON_KINDS.filter((kind) => kind !== "incident_clock" || canReviewControls(org.role));
  return <Panel title={t("mine")} description={t("mineHelp")}>
    {chat.data.mine.length === 0 ? <Empty>{t("noneMine")}</Empty> : <Destinations items={chat.data.mine} orgId={org.organization_id} name={t("mine")} kinds={kinds} />}
    <p className="text-sm text-muted">{t("ackMeans")}</p>
  </Panel>;
}

function AddSlack({ orgId }: { orgId: string }) {
  const t = useTranslations("chat");
  const authorize = useAuthorizeSlack(orgId);
  return <div className="form-actions">
    <button type="button" className="button-primary" disabled={authorize.isPending || authorize.isSuccess}
      onClick={() => authorize.mutate(undefined, { onSuccess: ({ url }) => { rememberSlackOrg(orgId); goTo(url); } })}>{t("addSlack")}</button>
    {authorize.isError ? <ErrorMessage error={authorize.error} /> : null}
  </div>;
}

function Destinations({ items, orgId, name, kinds }: { items: ChatDestination[]; orgId: string; name: string; kinds: readonly ChatKind[] }) {
  const t = useTranslations("chat");
  return <div className="table-region" role="region" aria-label={name} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("where")}</th><th scope="col">{t("state")}</th><th scope="col"><span className="sr-only">{t("actions")}</span></th></tr></thead>
    <tbody>{items.map((item) => <DestinationRow key={item.id} item={item} orgId={orgId} kinds={kinds} />)}</tbody>
  </table></div>;
}

function DestinationRow({ item, orgId, kinds }: { item: ChatDestination; orgId: string; kinds: readonly ChatKind[] }) {
  const t = useTranslations("chat");
  const format = useFormatter();
  const change = { kinds: useChangeKinds(orgId), test: useTestChat(orgId), remove: useRemoveChat(orgId) };
  const [removing, setRemoving] = useState(false);
  const [log, setLog] = useState(false);
  const id = useId();
  const named = { name: item.label };
  const busy = Object.values(change).some((m) => m.isPending);
  const failed = Object.values(change).find((m) => m.isError);
  const toggle = (kind: ChatKind) =>
    change.kinds.mutate({ id: item.id, kinds: item.kinds.includes(kind) ? item.kinds.filter((k) => k !== kind) : [...item.kinds, kind] });
  return <tr>
    <td data-label={t("where")}>{item.label}
      <span className="block text-sm text-muted">{[t(`platform.${item.platform}`), item.workspace_name].filter((part, i, all) => all.indexOf(part) === i).join(" · ")}</span>
      <fieldset className="chat-kinds" disabled={busy}><legend className="sr-only">{t("kindsOf", named)}</legend>
        {kinds.map((kind) => <span key={kind} className="checkbox-row"><input id={`${id}-${kind}`} type="checkbox" checked={item.kinds.includes(kind)} onChange={() => toggle(kind)} />
          <label htmlFor={`${id}-${kind}`}>{t(`kind.${kind}`)}</label></span>)}</fieldset>
      <MessageLog item={item} orgId={orgId} open={log} setOpen={setLog} /></td>
    <td data-label={t("state")}>{item.paused_at
      ? <><Badge state="chatPaused">{t("paused")}</Badge><span className="block text-sm text-muted">{t(`pausedHelp.${item.scope}`, { date: format.dateTime(new Date(item.paused_at), { dateStyle: "medium" }) })}</span></>
      : <Badge state="chatActive">{t("active")}</Badge>}</td>
    <td data-label={t("actions")}>
      {removing ? <div className="confirm-row" role="group" aria-label={t("removeNamed", named)}>
        <p>{t(`removeAsk.${item.scope}`)}</p>
        <button type="button" className="button-danger" disabled={busy} onClick={() => change.remove.mutate(item.id)}>{t("removeConfirm")}</button>
        <button type="button" className="dashboard-button" onClick={() => setRemoving(false)}>{t("cancel")}</button>
      </div> : <div className="form-actions">
        <button type="button" className="dashboard-button" disabled={busy} aria-label={t("testNamed", named)} onClick={() => change.test.mutate(item.id, { onSuccess: () => setLog(true) })}>{t("test")}</button>
        <button type="button" className="dashboard-button" disabled={busy} aria-label={t("removeNamed", named)} onClick={() => setRemoving(true)}>{t("remove")}</button>
      </div>}
      {failed ? <ErrorMessage error={failed.error} /> : null}</td>
  </tr>;
}

function MessageLog({ item, orgId, open, setOpen }: { item: ChatDestination; orgId: string; open: boolean; setOpen: (open: boolean) => void }) {
  const t = useTranslations("chat");
  const format = useFormatter();
  const log = useChatDeliveries(orgId, item.id, open);
  return <details className="technical-details" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary>{t("logOf", { name: item.label })}</summary>
    {!open ? null : log.isPending ? <Loading label={t("loading")} /> : log.isError ? <LoadError error={log.error} onRetry={() => void log.refetch()} />
      : log.data.length === 0 ? <p>{t("logEmpty")}</p>
      : <ol className="webhook-log">{log.data.map((d) => <li key={d.id}>
        <Badge state={DELIVERY[d.status]}>{t(`delivery.${d.status}`)}</Badge>
        <span className="webhook-log-what">{t(`kind.${d.kind}`)} <span className="tabular-nums text-muted">{format.dateTime(new Date(d.created_at), { dateStyle: "medium", timeStyle: "short" })}</span>
          {d.kind === "test" || d.status !== "sent" ? null : <span className="block text-sm text-muted">{d.acknowledged_by.length ? t("ackBy", { people: format.list(d.acknowledged_by) }) : t("ackNobody")}</span>}</span>
      </li>)}</ol>}
  </details>;
}
