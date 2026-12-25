"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { type ChatDestination, useChatLink, useConnectLink, useFinishSlack } from "@/lib/api/chat";
import { type ChatReturn, forgetChatReturn, readChatReturn } from "@/lib/chat-return";
import { type Membership, orgIntegrations, orgNotifications } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Loading, PageHeader, Panel } from "@atesta/ui/page-frame";

/** Where Slack and Teams send people back: it finishes adding Slack, or asks before connecting a
 *  channel or an account (chat-notices spec, Connecting). */
export function ChatConnect({ memberships }: { memberships: Membership[] }) {
  const t = useTranslations("chat");
  const [found, setFound] = useState<ChatReturn | null>(null);
  // Browser-only state (address bar, sessionStorage), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setFound(readChatReturn()), []);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: t("connect.title") }]} title={t("connect.title")} />
    {found === null ? <Loading label={t("loading")} />
      : found.from === "slack" ? <FinishSlack {...found} />
      : found.from === "link" ? <ConfirmLink link={found.link} memberships={memberships} />
      : found.from === "slack-declined" ? <Panel title={t("connect.declined")}><p>{t("connect.declinedHelp")}</p>{found.orgId ? <Back href={orgIntegrations(found.orgId)}>{t("connect.toIntegrations")}</Back> : null}</Panel>
      : <Panel title={t("connect.nothing")}><p>{t("connect.nothingHelp")}</p></Panel>}
  </div>;
}

function Back({ href, children }: { href: string; children: ReactNode }) {
  return <p><Link href={href} className="dashboard-button">{children}</Link></p>;
}

function FinishSlack({ orgId, code, state }: { orgId: string; code: string; state: string }) {
  const t = useTranslations("chat");
  const finish = useFinishSlack();
  const { mutate } = finish;
  const sent = useRef(false); // Slack takes a code once
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    forgetChatReturn();
    mutate({ orgId, code, state });
  }, [mutate, orgId, code, state]);
  if (finish.isSuccess) return <Connected made={finish.data} orgId={orgId} />;
  if (!finish.isError) return <Loading label={t("connect.finishing")} />;
  return <Panel title={t("connect.failed")}><ErrorMessage error={finish.error} /><Back href={orgIntegrations(orgId)}>{t("connect.toIntegrations")}</Back></Panel>;
}

function ConfirmLink({ link, memberships }: { link: string; memberships: Membership[] }) {
  const t = useTranslations("chat");
  const opened = useChatLink(link);
  const connect = useConnectLink();
  const org = useId();
  const [where, setWhere] = useState("");
  if (opened.isPending) return <Loading label={t("loading")} />;
  if (opened.isError) return <Panel title={t("connect.failed")}><ErrorMessage error={opened.error} /></Panel>;
  if (connect.isSuccess) return <Connected made={connect.data} orgId={connect.variables.orgId} />;
  const { scope, label, workspace_name: workspace, platform, organization_id: asked } = opened.data;
  const allowed = scope === "channel" ? canReviewControls : isContributor;
  const choices = memberships.filter((m) => allowed(m.role) && (asked === null || m.organization_id === asked));
  const names = { label, workspace, platform: t(`platform.${platform}`) };
  if (choices.length === 0) return <Panel title={t(`connect.${scope}.title`, names)}><p>{t(`connect.${scope}.notAllowed`)}</p></Panel>;
  const chosen = choices.length === 1 ? choices[0]!.organization_id : where;
  function submit(e: FormEvent) {
    e.preventDefault();
    connect.mutate({ orgId: chosen, link }, { onSuccess: forgetChatReturn });
  }
  return <Panel title={t(`connect.${scope}.title`, names)} description={t(`connect.${scope}.help`, names)}>
    <form onSubmit={submit} className="routine-form">
      {choices.length === 1 ? <p className="routine-form-wide">{t("connect.for", { org: choices[0]!.organization_name })}</p>
        : <span><label htmlFor={org}>{t("connect.org")}</label>
          <select id={org} required value={where} onChange={(e) => setWhere(e.target.value)}><option value="">{t("connect.choose")}</option>
            {choices.map((m) => <option key={m.organization_id} value={m.organization_id}>{m.organization_name}</option>)}</select></span>}
      <p className="routine-form-wide text-sm text-muted">{t("shares")}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={connect.isPending}>{t(`connect.${scope}.confirm`)}</button></div>
      {connect.isError ? <ErrorMessage error={connect.error} /> : null}
    </form>
  </Panel>;
}

function Connected({ made, orgId }: { made: ChatDestination; orgId: string }) {
  const t = useTranslations("chat");
  const names = { label: made.label, workspace: made.workspace_name, platform: t(`platform.${made.platform}`) };
  return <Panel title={t("connect.done")}>
    <p role="status">{t(`connect.${made.scope}.done`, names)}</p>
    {made.scope === "channel" ? <Back href={orgIntegrations(orgId)}>{t("connect.toIntegrations")}</Back>
      : <><p className="text-sm text-muted">{t("ackMeans")}</p><Back href={orgNotifications(orgId)}>{t("connect.toNotifications")}</Back></>}
  </Panel>;
}
