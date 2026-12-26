"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type AccountSystem, useAccountSystems, useReviewFromReading } from "@/lib/api/accounts";
import { goTo } from "@/lib/navigation";
import { type Membership, orgAccessReview, orgAccounts, orgConnections } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { Empty, LoadError, Loading, Panel } from "@atesta/ui/page-frame";

/** The day of the last whole reading, and the later one that failed, if any. */
export function SystemReading({ system: s }: { system: AccountSystem }) {
  const t = useTranslations("routines.accounts");
  const format = useFormatter();
  const moment = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium" });
  return <>
    {s.read_at ? <span className="tabular-nums">{moment(s.read_at)}</span> : s.state === "not_listed" ? t("notListed") : s.unread_at ? null : t("waiting")}
    {s.unread_at && s.unread_reason ? <> <Badge state="accountsUnread">{t("unreadOn", { date: moment(s.unread_at) })}</Badge><span className="block text-sm text-muted">{t(`unread.${s.unread_reason}`)}</span></> : null}
  </>;
}

/** Each connected system with the accounts its last reading found (account-reading spec). */
export function AccountSystems({ org }: { org: Membership }) {
  const t = useTranslations("routines.accounts");
  const orgId = org.organization_id;
  const list = useAccountSystems(orgId);
  const admin = canReviewControls(org.role);
  const [starting, setStarting] = useState<AccountSystem | null>(null);
  return <Panel title={t("systems")} help={t("systemsHelp")}>
    {!list.data ? list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} /> : <Loading />
      : list.data.length === 0 ? <Empty><strong className="empty-title">{t("noSystems")}</strong> {admin
        ? t.rich("connectOne", { link: (text) => <Link href={orgConnections(orgId)} className="text-link underline">{text}</Link> }) : t("askAdmin")}</Empty>
      : <div className="table-region" role="group" aria-label={t("systems")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("system")}</th><th scope="col">{t("accounts")}</th><th scope="col">{t("withRoles")}</th><th scope="col">{t("reading")}</th>{admin ? <th scope="col">{t("actions")}</th> : null}</tr></thead>
        <tbody>{list.data.map((s) => <tr key={s.connection_id}>
          <td data-label={t("system")}>{s.read_at ? <Link href={orgAccounts(orgId, s.connection_id)} className="text-link underline">{s.name}</Link> : s.name}
            {s.account ? <span className="block text-sm text-muted">{s.account}</span> : null}</td>
          <td data-label={t("accounts")} className="tabular-nums">{s.read_at ? <>{s.total}{s.disabled ? <span className="text-sm text-muted"> {t("disabledCount", { count: s.disabled })}</span> : null}
            {s.still_active ? <Link href={orgAccounts(orgId, s.connection_id, "still_active")} className="block"><Badge state="accountStillActive">{t("stillActive", { count: s.still_active })}</Badge></Link> : null}</> : null}</td>
          <td data-label={t("withRoles")} className="tabular-nums">{s.read_at ? s.with_roles : null}</td>
          <td data-label={t("reading")}><SystemReading system={s} /></td>
          {admin ? <td data-label={t("actions")}>{s.read_at && s.total > 0 ? <button type="button" className="dashboard-button whitespace-nowrap" aria-haspopup="dialog" aria-label={t("startNamed", { system: s.name })} onClick={() => setStarting(s)}>{t("start")}</button> : null}</td> : null}
        </tr>)}</tbody>
      </table></div>}
    {starting ? <StartReview orgId={orgId} system={starting} close={() => setStarting(null)} /> : null}
  </Panel>;
}

function StartReview({ orgId, system, close }: { orgId: string; system: AccountSystem; close: () => void }) {
  const t = useTranslations("routines.accounts");
  const r = useTranslations("routines.access");
  const format = useFormatter();
  const id = useId();
  const start = useReviewFromReading(orgId, system.connection_id);
  const month = format.dateTime(new Date(), { month: "long", year: "numeric" });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    start.mutate({ title: String(data.get("title") ?? ""), due_on: String(data.get("due_on") ?? "") || null, only_with_roles: data.get("which") === "roles" }, { onSuccess: (made) => goTo(orgAccessReview(orgId, made.id)) });
  }
  return <SidePanel title={t("startNamed", { system: system.name })} description={t("startHelp")} onClose={close}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-title`}>{r("reviewTitle")}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={`${system.name}, ${month}`} /></span>
      <span><label htmlFor={`${id}-due`}>{r("due")}</label><input id={`${id}-due`} name="due_on" type="date" /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-which`}>{t("which")}</label>
        <select id={`${id}-which`} name="which" defaultValue="all"><option value="all">{t("whichAll", { count: system.total })}</option>
          {system.with_roles ? <option value="roles">{t("whichRoles", { count: system.with_roles })}</option> : null}</select></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={start.isPending}>{r("start")}</button></div>
      {start.isError ? <ErrorMessage error={start.error} /> : null}
    </form>
  </SidePanel>;
}
