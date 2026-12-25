"use client";

import { useTranslations } from "next-intl";
import { useOverview } from "@/lib/api/hooks";
import { useReadiness } from "@/lib/api/register-hooks";
import type { Membership } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { FirstSteps } from "./first-steps";
import { FrameworkLines, leadOf, PhoneFigure } from "./framework-lines";
import { GettingStarted } from "./getting-started";
import { LoadError, PageHeader } from "@atesta/ui/page-frame";
import { RecordsGlance } from "./records-glance";
import { AttentionList, AuditorStart, started, useAttention } from "./readiness";

/**
 * The organization's home is a task list (console-unification spec, owner decision 2026-11-24):
 * what needs someone now comes first, with where the lead framework stands beside it, then the
 * records (console-redesign spec). On a phone the same order runs down one column.
 */
export function OverviewDashboard({ orgId, org }: { orgId: string; org?: Membership }) {
  const t = useTranslations("dashboard");
  const query = useOverview(orgId);
  const readinessQuery = useReadiness(orgId);
  const membership: Membership = org ?? { organization_id: orgId, organization_name: "", role: "member", access_expires_on: null, closure_erase_after: null };
  // What the organization does not follow leaves the home and its tasks (home-goals spec).
  const readiness = (readinessQuery.data ?? []).filter((r) => r.followed !== false);
  const hidden = new Set((readinessQuery.data ?? []).filter((r) => r.followed === false).map((r) => r.key));
  const tasks = useAttention(membership, readiness);
  const header = (actions?: React.ReactNode) => org ? <PageHeader title={org.organization_name} actions={actions} /> : null;
  if (query.isPending) return <>{header()}<div className="dashboard-loading" role="status" aria-busy="true">
    <p>{t("loading")}</p><div className="dashboard-skeleton" aria-hidden="true" /><div className="dashboard-skeleton" aria-hidden="true" />
  </div></>;
  if (query.isError) return <>{header()}<LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const frameworks = query.data.frameworks.filter((f) => !hidden.has(f.key));
  const lead = leadOf(frameworks, readiness);
  const underway = readiness.some(started);
  const refresh = query.data.frameworks.some((f) => f.snapshot) || query.data.scans.length > 0
    ? <button className="dashboard-button" disabled={query.isFetching} onClick={() => void query.refetch()}>{query.isFetching ? t("refreshing") : t("refresh")}</button> : null;
  const admin = !org || canReviewControls(org.role); // the steps and the checklist are an admin's work
  const start = underway || !admin ? null : <FirstSteps orgId={orgId} frameworks={frameworks} readiness={readiness} />;
  return <div className="dashboard panel-grid">
    {header(refresh)}
    {!org && refresh ? <div className="dashboard-toolbar">{refresh}</div> : null}
    {lead ? <PhoneFigure r={lead} orgId={orgId} /> : null}
    <div className="home-grid">
      <div className="home-main">
        {org && !isContributor(org.role) ? <AuditorStart readiness={readiness} orgId={orgId} />
          : underway || tasks.length > 0 || !admin ? <AttentionList items={tasks} readiness={readiness} org={membership} /> : null}
        {org ? <GettingStarted org={org} readiness={readiness} fallback={start} /> : start}
      </div>
      <FrameworkLines frameworks={frameworks} readiness={readiness} orgId={orgId} role={org?.role} />
      {underway ? <RecordsGlance org={membership} /> : null}
    </div>
    {query.data.development ? <p className="dashboard-environment">{t("development")}</p> : null}
  </div>;
}
