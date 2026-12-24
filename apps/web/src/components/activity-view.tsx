"use client";

import { useFormatter, useTranslations } from "next-intl";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf } from "@/lib/org";
import { useState } from "react";
import { useActivity, useOverview } from "@/lib/api/hooks";
import type { components } from "@/lib/api/schema";
import type { Membership } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ColumnChart } from "./charts";
import { activityLabel, activityTarget, foldRepeated } from "@/lib/activity";

type ActivityEvent = components["schemas"]["ActivityEvent"];

const PERIODS = [30, 90] as const;
/** Days with activity before the chart says more than the table (console-unification spec). */
const CHART_MIN_DAYS = 7;

/** Who did what (insights spec): daily counts and the latest events. Admins and owners only. */
export function ActivityView({ org }: { org: Membership }) {
  const t = useTranslations("activity");
  const format = useFormatter();
  const [days, setDays] = useState<30 | 90>(30);
  const query = useActivity(org.organization_id, days);
  const overview = useOverview(org.organization_id);
  const names = new Map((overview.data?.frameworks ?? []).map((f) => [f.key, f.name]));
  if (!canReviewControls(org.role)) return <p className="text-muted">{t("adminsOnly")}</p>;
  const read = (e: ActivityEvent) => ({
    when: format.dateTime(new Date(e.occurred_at), { dateStyle: "medium", timeStyle: "short" }),
    who: e.actor_kind === "atesta" ? t("actor.atesta") : e.actor_email ?? t("system"),
    what: activityLabel(t, e.action), target: activityTarget(e.target_id, names),
  });
  const rows = foldRepeated(query.data?.events ?? [], (e) => JSON.stringify(read(e)));
  return <div className="activity-page panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={<div role="group" aria-label={t("period")} className="requirement-filters">
        {PERIODS.map((d) => <button key={d} type="button" className="dashboard-button" aria-pressed={days === d} onClick={() => setDays(d)}>{t("lastDays", { days: d })}</button>)}
      </div>} />
    {query.isPending ? <Loading label={t("loading")} />
      : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
      : <div className={`panel-grid${query.isFetching ? " is-refetching" : ""}`}>
        {query.data.daily.filter((d) => d.count > 0).length < CHART_MIN_DAYS ? null : <Panel><ColumnChart title={t("perDay")} periodLabel={t("day")} valueLabel={t("events")} tableLabel={t("showTable")}
          points={query.data.daily.map((d) => ({ label: format.dateTime(new Date(`${d.day}T00:00:00`), { day: "numeric", month: "short" }), value: d.count }))} /></Panel>}
        <Panel title={t("latest")}>
        {query.data.events.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty> : <div className="table-region" role="region" aria-label={t("latest")} tabIndex={0}><table className="activity-table">
          <thead><tr><th scope="col">{t("when")}</th><th scope="col">{t("who")}</th><th scope="col">{t("what")}</th></tr></thead>
          <tbody>{rows.map(({ event: e, count }, i) => { const r = read(e); return <tr key={`${e.occurred_at}-${i}`}>
            <td data-label={t("when")}><time dateTime={e.occurred_at}>{r.when}</time></td>
            <td data-label={t("who")}>{r.who}</td>
            <td data-label={t("what")}>{r.what}{count > 1 ? <> <span className="tag">{t("times", { count })}</span></> : null}{r.target ? <span className="activity-target">{r.target}</span> : null}</td>
          </tr>; })}</tbody>
        </table></div>}
        </Panel>
      </div>}
  </div>;
}
