"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { PAGE_SIZE, SHOWN, type Shown, type SystemAccount, useAccountChanges, useSystemAccounts } from "@/lib/api/accounts";
import { type Membership, orgAccessReviews, orgHome } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { FilterBar, Pagination } from "@atesta/ui/lists";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { accountDetail, accountName } from "./account-changes";
import { SystemReading } from "./account-systems";
import { useDay } from "./record-facts";

/** Who has an account in one connected system, as its last reading found it (account-reading spec). */
export function AccountsView({ org, connection, show }: { org: Membership; connection: string; show: string | null }) {
  const t = useTranslations("routines.accounts");
  const r = useTranslations("routines.access");
  const day = useDay();
  const orgId = org.organization_id;
  const [state, setState] = useState<Shown | "">(SHOWN.find((s) => s === show) ?? "");
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [number, setNumber] = useState(1);
  const list = useSystemAccounts(orgId, connection, { q, state, number });
  const system = list.data?.system;
  const title = system ? t("accountsOf", { system: system.name }) : t("accounts");
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: r("title"), href: orgAccessReviews(orgId) }, { label: title }]} title={title} help={t("listHelp")}
      description={system ? <>{t("reading")}: <SystemReading system={system} /></> : null} />
    <Panel>
      {!list.data ? list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} /> : <Loading /> : <>
        <FilterBar label={t("filterBar")}>
          <form role="search" aria-label={t("filters")} onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); setNumber(1); }}>
            <label>{t("search")}<input type="search" className="field" value={text} onChange={(e) => setText(e.target.value)} maxLength={200} /></label>
            <button type="submit" className="dashboard-button">{t("find")}</button>
          </form>
          <label>{t("show")}<select className="field" value={state} onChange={(e) => { setState(e.target.value as Shown | ""); setNumber(1); }}>
            <option value="">{t("shown.all")}</option>{SHOWN.map((s) => <option key={s} value={s}>{t(`shown.${s}`)}</option>)}</select></label>
        </FilterBar>
        {list.data.accounts.length === 0 ? <Empty>{t(q || state ? "noMatch" : "noAccounts")}</Empty>
          : <div className="table-region" role="region" aria-label={title} tabIndex={0}><table className="w-full text-left">
            <thead><tr><th scope="col">{t("account")}</th><th scope="col">{t("state")}</th><th scope="col">{t("roles")}</th><th scope="col">{t("opened")}</th></tr></thead>
            <tbody>{list.data.accounts.map((a) => <tr key={a.id}>
              <td data-label={t("account")}><span className="account-name">{accountName(a)}</span>{accountDetail(a) ? <span className="block text-sm text-muted">{accountDetail(a)}</span> : null}</td>
              <td data-label={t("state")}><AccountState account={a} /></td>
              <td data-label={t("roles")}>{a.roles.length ? a.roles.join(", ") : "—"}</td>
              <td data-label={t("opened")} className="tabular-nums">{a.opened_on ? day(a.opened_on) : "—"}</td>
            </tr>)}</tbody>
          </table></div>}
        <Pagination page={number} pageSize={PAGE_SIZE} total={list.data.total} onPage={setNumber} />
      </>}
    </Panel>
    {list.data ? <Reviewed orgId={orgId} connection={connection} /> : null}
  </div>;
}

function AccountState({ account: a }: { account: SystemAccount }) {
  const t = useTranslations("routines.accounts");
  const format = useFormatter();
  const date = a.gone_at ? format.dateTime(new Date(a.gone_at), { dateStyle: "medium" }) : "";
  if (a.still_active) return <Badge state="accountStillActive">{t("leftDirectory")}</Badge>;
  if (a.state === "gone") return <Badge state="accountGone">{t("goneOn", { date })}</Badge>;
  if (a.state === "disabled") return <Badge state="accountDisabled">{t("shown.disabled")}</Badge>;
  return a.state_known ? <Badge state="accountActive">{t("shown.active")}</Badge> : <span className="text-muted">{t("stateUnknown")}</span>;
}

/** What people said about the changes of this system, folded until somebody wants it. */
function Reviewed({ orgId, connection }: { orgId: string; connection: string }) {
  const t = useTranslations("routines.accounts");
  const day = useDay();
  const [number, setNumber] = useState(1);
  const list = useAccountChanges(orgId, { number, reviewed: true, connection });
  if (!list.data?.total) return null;
  return <Panel><details><summary>{t("reviewed", { count: list.data.total })}</summary>
    <ol className="update-list mt-3">{list.data.changes.map((c) => <li key={c.id}>
      <span className="text-sm text-muted tabular-nums">{c.happened_on ? day(c.happened_on) : null}</span>
      <span>{accountName(c)}: {t(`kinds.${c.kind}`)}{c.roles.length ? ` (${c.roles.join(", ")})` : ""}{" "}
        {c.outcome === "unexpected" ? <Badge state="accountUnexpected">{t("unexpectedShort")}</Badge> : null}
        <span className="block text-sm text-muted">{c.reviewed_by ? t("reviewedBy", { email: c.reviewed_by }) : t("reviewedByFormer")}</span></span>
    </li>)}</ol>
    <Pagination page={number} pageSize={PAGE_SIZE} total={list.data.total} onPage={setNumber} />
  </details></Panel>;
}
