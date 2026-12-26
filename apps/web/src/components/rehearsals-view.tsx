"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Rehearsals, type RehearsalSummary, useRehearsals, useStartRehearsal } from "@/lib/api/rehearsals";
import { goTo } from "@/lib/navigation";
import { type Membership, orgFrameworks, orgHome, orgRehearsal } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";

/** A rehearsal has no name of its own: the day and time it was started. */
export function useRehearsalDate() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium", timeStyle: "short" });
}

/** Audit rehearsals (audit-rehearsal spec): the samples Grulla has picked and what is left of each. */
export function RehearsalsView({ org }: { org: Membership }) {
  const t = useTranslations("rehearsals");
  const orgId = org.organization_id;
  const query = useRehearsals(orgId);
  const form = useCreatePanel();
  const seen = (query.data?.frameworks ?? []).filter((f) => f.rehearsed > 0);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("intro")} description={t("notAVerdict")}
      actions={query.data ? <CreateButton panel={form}>{t("start")}</CreateButton> : null} />
    {query.data ? <CreatePanel panel={form} title={t("start")} description={t("startHelp")}><Start orgId={orgId} frameworks={query.data.frameworks} /></CreatePanel> : null}
    <Panel>
      {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
        : query.data.rehearsals.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <>
          <List orgId={orgId} rows={query.data.rehearsals} />
          {seen.map((f) => <p key={f.key} className="mt-4 text-sm text-muted">{t("coverage", { framework: f.name, rehearsed: f.rehearsed, measures: f.measures })}</p>)}
        </>}
    </Panel>
  </div>;
}

function List({ orgId, rows }: { orgId: string; rows: RehearsalSummary[] }) {
  const t = useTranslations("rehearsals");
  const dateOf = useRehearsalDate();
  return <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("rehearsal")}</th><th scope="col">{t("measures")}</th><th scope="col">{t("unanswered")}</th><th scope="col">{t("missing")}</th><th scope="col">{t("tasks")}</th></tr></thead>
    <tbody>{rows.map((r) => <tr key={r.id}>
      <td data-label={t("rehearsal")}><Link href={orgRehearsal(orgId, r.id)} className="text-link underline">{dateOf(r.started_at)}</Link>
        <span className="block text-sm text-muted">{r.framework_name}{r.repeats_id ? ` · ${t("repeated")}` : null}</span></td>
      <td data-label={t("measures")} className="tabular-nums">{r.measures}</td>
      <td data-label={t("unanswered")} className="tabular-nums">{r.unanswered}</td>
      <td data-label={t("missing")} className="tabular-nums">{r.missing}</td>
      <td data-label={t("tasks")}>{t("taskCounts", { open: r.actions_open, closed: r.actions_closed })}</td>
    </tr>)}</tbody>
  </table></div>;
}

const SIZES = [10, 25];

function Start({ orgId, frameworks }: { orgId: string; frameworks: Rehearsals["frameworks"] }) {
  const t = useTranslations("rehearsals");
  const id = useId();
  const start = useStartRehearsal(orgId);
  const possible = frameworks.filter((f) => f.measures > 0);
  const [key, setKey] = useState(possible[0]?.key ?? "");
  const chosen = possible.find((f) => f.key === key);
  if (!chosen) return <Empty>{t("noFramework")} <Link href={orgFrameworks(orgId)} className="text-link underline">{t("chooseFramework")}</Link></Empty>;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const size = String(new FormData(e.currentTarget).get("size"));
    // Five is the fewest the API takes; asking for more than there are gives them all.
    start.mutate({ framework_key: key, size: size === "all" ? Math.max(5, chosen.measures) : Number(size) }, { onSuccess: (r) => goTo(orgRehearsal(orgId, r.id)) });
  };
  const sizes = SIZES.filter((n) => n < chosen.measures);
  return <form onSubmit={submit} className="register-form">
    <label htmlFor={`${id}-framework`}>{t("framework")}</label>
    <select id={`${id}-framework`} value={key} onChange={(e) => setKey(e.target.value)}>
      {possible.map((f) => <option key={f.key} value={f.key}>{f.name}</option>)}</select>
    <fieldset key={key}><legend>{t("howMany")}</legend>
      {sizes.map((n, i) => <label key={n} className="radio"><input type="radio" name="size" value={n} defaultChecked={i === 0} />{n}</label>)}
      <label className="radio"><input type="radio" name="size" value="all" defaultChecked={sizes.length === 0} />{t("all", { count: chosen.measures })}</label>
    </fieldset>
    {start.isError ? <ErrorMessage error={start.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={start.isPending}>{t("pick")}</button></div>
  </form>;
}
