"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type AccountChange, PAGE_SIZE, useAccountChanges, useConfirmChanges, useReportChange } from "@/lib/api/accounts";
import { type Membership } from "@/lib/org";
import { isoToday } from "@/lib/today";
import { announce } from "@atesta/ui/announcer";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { Pagination } from "@atesta/ui/lists";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Panel } from "@atesta/ui/page-frame";
import { PlanFields } from "./corrective-actions";
import { useDay } from "./record-facts";

/** The name a person knows the account by, and what tells it apart from another with the same name. */
export const accountName = (a: { name: string; email: string; external_id: string }) => a.name || a.email || a.external_id;
export const accountDetail = (a: { name: string; email: string; external_id: string }) => (a.name ? a.email || a.external_id : a.email ? a.external_id : "");

function useMoment() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium" });
}

/** What changed since the reading before, for a person to confirm or to report (account-reading spec). */
export function AccountChanges({ org }: { org: Membership }) {
  const t = useTranslations("routines.accounts");
  const moment = useMoment();
  const orgId = org.organization_id;
  const [number, setNumber] = useState(1);
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const [opened, setOpened] = useState<AccountChange | null>(null);
  const list = useAccountChanges(orgId, { number });
  const confirm = useConfirmChanges(orgId);
  const all = useRef<HTMLInputElement>(null);
  const changes = list.data?.changes ?? [];
  const chosen = changes.filter((c) => ticked.has(c.id));
  const some = chosen.length > 0 && chosen.length < changes.length;
  useEffect(() => { if (all.current) all.current.indeterminate = some; });
  if (list.isError) return <Panel title={t("changes")}><LoadError error={list.error} onRetry={() => void list.refetch()} /></Panel>;
  if (!list.data?.total) return null;
  const last = Math.max(1, Math.ceil(list.data.total / PAGE_SIZE));
  if (number > last) setNumber(last); // the last page was confirmed whole
  const tick = (ids: string[], on: boolean) => setTicked((before) => {
    const after = new Set(before);
    for (const id of ids) if (on) after.add(id); else after.delete(id);
    return after;
  });
  return <Panel title={t("changes")} help={t("changesHelp")}
    actions={<button type="button" className="dashboard-button" disabled={chosen.length === 0 || confirm.isPending}
      onClick={() => confirm.mutate({ ids: chosen.map((c) => c.id), happened_on: null }, { onSuccess: (r) => { setTicked(new Set()); announce(t("confirmed", { count: r.reviewed })); } })}>
      {t("confirmChosen", { count: chosen.length })}</button>}>
    {confirm.isError ? <ErrorMessage error={confirm.error} /> : null}
    <label className="checkbox-row account-all"><input ref={all} type="checkbox" checked={chosen.length === changes.length} onChange={(e) => tick(changes.map((c) => c.id), e.target.checked)} />{t("all")}</label>
    <div className="table-region" role="group" aria-label={t("changes")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("account")}</th><th scope="col">{t("change")}</th><th scope="col">{t("system")}</th><th scope="col">{t("seen")}</th><th scope="col">{t("actions")}</th></tr></thead>
      <tbody>{changes.map((c) => <tr key={c.id}>
        <td data-label={t("account")}><label className="account-tick"><input type="checkbox" checked={ticked.has(c.id)} aria-label={t("choose", { name: accountName(c), change: t(`kinds.${c.kind}`) })} onChange={(e) => tick([c.id], e.target.checked)} />
          <span><span className="account-name">{accountName(c)}</span>{accountDetail(c) ? <span className="block text-sm text-muted">{accountDetail(c)}</span> : null}</span></label></td>
        <td data-label={t("change")}>{t(`kinds.${c.kind}`)}{c.roles.length ? <span className="block text-sm text-muted">{c.roles.join(", ")}</span> : null}
          {c.still_active_in.length ? <span className="block"><Badge state="accountStillActive">{t("activeIn", { systems: c.still_active_in.join(", ") })}</Badge></span> : null}</td>
        <td data-label={t("system")}>{c.system}</td>
        <td data-label={t("seen")} className="tabular-nums">{moment(c.detected_at)}</td>
        <td data-label={t("actions")}><button type="button" className="dashboard-button" aria-haspopup="dialog" aria-label={t("openNamed", { name: accountName(c), change: t(`kinds.${c.kind}`) })} onClick={() => setOpened(c)}>{t("open")}</button></td>
      </tr>)}</tbody>
    </table></div>
    <Pagination page={number} pageSize={PAGE_SIZE} total={list.data.total} onPage={(n) => { setNumber(n); setTicked(new Set()); }} />
    {opened ? <ChangePanel key={opened.id} orgId={orgId} change={opened} close={() => setOpened(null)} /> : null}
  </Panel>;
}

function ChangePanel({ orgId, change, close }: { orgId: string; change: AccountChange; close: () => void }) {
  const t = useTranslations("routines.accounts");
  const moment = useMoment();
  const day = useDay();
  const id = useId();
  const confirm = useConfirmChanges(orgId);
  const [wrong, setWrong] = useState(false);
  const seen = isoToday(new Date(change.detected_at));
  const happened = change.kind === "joined" && change.opened_on && change.opened_on < seen ? change.opened_on : seen;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const on = String(new FormData(e.currentTarget).get("happened_on") ?? "");
    confirm.mutate({ ids: [change.id], happened_on: on || null }, { onSuccess: (r) => { announce(t("confirmed", { count: r.reviewed })); close(); } });
  }
  return <SidePanel title={accountName(change)} onClose={close}>
    <Facts>
      <Fact label={t("change")}>{t(`kinds.${change.kind}`)}{change.roles.length ? `: ${change.roles.join(", ")}` : ""}</Fact>
      <Fact label={t("system")}>{change.system}</Fact>
      {change.email ? <Fact label={t("email")}>{change.email}</Fact> : null}
      {change.opened_on ? <Fact label={t("opened")}>{day(change.opened_on)}</Fact> : null}
      <Fact label={t("seen")}>{moment(change.detected_at)}</Fact>
      {change.still_active_in.length ? <Fact label={t("elsewhere")}><Badge state="accountStillActive">{change.still_active_in.join(", ")}</Badge></Fact> : null}
    </Facts>
    {wrong ? <Report orgId={orgId} change={change} close={close} back={() => setWrong(false)} />
      : <form onSubmit={submit} className="register-form" aria-label={t("confirm")}>
        <span><label htmlFor={`${id}-on`}>{t("happenedOn")}</label><input id={`${id}-on`} name="happened_on" type="date" required max={isoToday()} defaultValue={happened} /></span>
        {confirm.isError ? <ErrorMessage error={confirm.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={confirm.isPending}>{t("confirm")}</button>
          <button type="button" className="dashboard-button" onClick={() => setWrong(true)}>{t("unexpected")}</button></div>
      </form>}
  </SidePanel>;
}

/** A change that should not have happened: who puts it right in the system, and by when. */
function Report({ orgId, change, close, back }: { orgId: string; change: AccountChange; close: () => void; back: () => void }) {
  const t = useTranslations("routines.accounts");
  const id = useId();
  const report = useReportChange(orgId, change.id);
  const first = useRef<HTMLTextAreaElement>(null);
  useEffect(() => first.current?.focus(), []);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    report.mutate({ title: String(data.get("title") ?? ""), note: String(data.get("note") ?? ""), owner_user_id: String(data.get("owner")), due_on: String(data.get("due")) }, { onSuccess: () => { announce(t("reported")); close(); } });
  }
  return <form onSubmit={submit} className="register-form" aria-label={t("unexpected")}>
    <h3>{t("unexpected")}</h3>
    <p className="text-sm text-muted">{t("unexpectedHelp")}</p>
    <span><label htmlFor={`${id}-note`}>{t("why")}</label><textarea ref={first} id={`${id}-note`} name="note" rows={3} required maxLength={2000} /></span>
    <span><label htmlFor={`${id}-title`}>{t("task")}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={t("taskFor", { name: accountName(change), system: change.system }).slice(0, 200)} /></span>
    <PlanFields orgId={orgId} id={id} owner="" due="" required />
    {report.isError ? <ErrorMessage error={report.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={report.isPending}>{t("openTask")}</button>
      <button type="button" className="dashboard-button" onClick={back}>{t("back")}</button></div>
  </form>;
}
