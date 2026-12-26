"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { parseAccounts, systemsChanged, useAccessReviews, useCreateAccessReview, useRoutinesDue } from "@/lib/api/routines";
import { FOR_QUEUE } from "@/lib/late-answers";
import { type Membership, orgAccessReview, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AccountChanges } from "./account-changes";
import { AccountSystems } from "./account-systems";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "@/lib/today";

/** Access reviews (recorded-routines spec): who keeps access, decided and recorded per account. */
export function AccessReviewsView({ org }: { org: Membership }) {
  const t = useTranslations("routines.access");
  const format = useFormatter();
  const list = useAccessReviews(org.organization_id);
  const admin = canReviewControls(org.role);
  const changed = systemsChanged(useRoutinesDue(org.organization_id, FOR_QUEUE).data);
  const states = useRecordStates();
  const form = useCreatePanel();
  const today = isoToday();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={admin ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {admin ? <CreateReview org={org} panel={form} /> : null}
    {list.data && list.data.length + changed > 0 ? <RecordSummary state={states.access(list.data, changed)} /> : null}
    {isContributor(org.role) ? <><AccountChanges org={org} /><AccountSystems org={org} /></> : null}
    <Panel title={t("list")}>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <div className="table-region" role="group" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("review")}</th><th scope="col">{t("progress")}</th><th scope="col">{t("state")}</th></tr></thead>
          <tbody>{list.data.map((r) => <tr key={r.id}>
            <td data-label={t("review")}><Link href={orgAccessReview(org.organization_id, r.id)} className="text-link underline">{r.title}</Link>
              <span className="block text-sm text-muted">{r.system}</span></td>
            <td data-label={t("progress")} className="tabular-nums">{t("decided", { decided: r.total - r.pending, total: r.total })}</td>
            <td data-label={t("state")}>{r.removals_contradicted > 0 ? <Badge state="removalContradicted">{t("removalsContradicted", { count: r.removals_contradicted })}</Badge>
              : r.removals_pending > 0 ? <Badge state="removalMissing">{t("removalsPending", { count: r.removals_pending })}</Badge>
              : r.closed_at ? <Badge state="reviewClosed">{t("closedOn", { date: format.dateTime(new Date(r.closed_at), { dateStyle: "medium" }) })}</Badge>
              : r.due_on ? <Badge state={r.due_on < today ? "reviewLate" : "reviewOpen"}>{t("dueOn", { date: format.dateTime(new Date(`${r.due_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) })}</Badge>
              : <Badge state="reviewOpen">{t("open")}</Badge>}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  </div>;
}

function CreateReview({ org, panel }: { org: Membership; panel: CreateState }) {
  const t = useTranslations("routines.access");
  const create = useCreateAccessReview(org.organization_id);
  const ids = { title: useId(), system: useId(), due: useId(), accounts: useId(), file: useId(), help: useId() };
  const [text, setText] = useState("");
  const accounts = parseAccounts(text);
  async function readFile(file: File | undefined) { if (file) setText(await file.text()); }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({
      title: String(data.get("title") ?? ""), system: String(data.get("system") ?? ""),
      due_on: String(data.get("due_on") ?? "") || null, accounts,
    }, { onSuccess: () => { setText(""); panel.close(); } });
  }
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={ids.title}>{t("reviewTitle")}</label><input id={ids.title} name="title" required maxLength={200} /></span>
      <span><label htmlFor={ids.system}>{t("system")}</label><input id={ids.system} name="system" required maxLength={200} /></span>
      <span><label htmlFor={ids.due}>{t("due")}</label><input id={ids.due} name="due_on" type="date" /></span>
      <span className="routine-form-wide">
        <label htmlFor={ids.accounts}>{t("accounts")}</label>
        <textarea id={ids.accounts} rows={6} value={text} onChange={(e) => setText(e.target.value)} aria-describedby={ids.help} />
        <span id={ids.help} className="text-sm text-muted">{t("accountsHelp", { count: accounts.length })}</span>
      </span>
      <span className="routine-form-wide"><label htmlFor={ids.file}>{t("csv")}</label>
        <input id={ids.file} type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(e) => void readFile(e.target.files?.[0])} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending || accounts.length === 0}>{t("start")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
  </CreatePanel>;
}
