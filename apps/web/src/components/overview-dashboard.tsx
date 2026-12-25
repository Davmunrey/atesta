"use client";

import { useTranslations } from "next-intl";
import { useState, useSyncExternalStore } from "react";
import { useOverview } from "@/lib/api/hooks";
import { useReadiness } from "@/lib/api/register-hooks";
import { useStart } from "@/lib/api/start-hooks";
import { type Membership, START_HASH } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { FirstSteps } from "./first-steps";
import { FrameworkLines, leadOf, PhoneFigure } from "./framework-lines";
import { GuidedStart } from "./guided-start";
import { GettingStarted } from "./getting-started";
import { LoadError, PageHeader } from "@atesta/ui/page-frame";
import { RecordsGlance } from "./records-glance";
import { MyStart } from "./my-start";
import { AttentionList, AuditorStart, started, useAttention } from "./readiness";
import { TrialEnd } from "./trial-end";
import { START_LATER_KEY } from "@/lib/storage-keys";

const onHash = (changed: () => void) => { window.addEventListener("hashchange", changed); return () => window.removeEventListener("hashchange", changed); };
const useHash = () => useSyncExternalStore(onHash, () => window.location.hash, () => "");
/** Leaves the questions without a page load, and tells `useHash`. */
function leaveStart() {
  if (window.location.hash !== START_HASH) return;
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

const LATER = (orgId: string) => START_LATER_KEY + orgId;
/** "Decide later" holds in this browser, so the questions do not return on every visit. */
function saidLater(orgId: string): boolean {
  try { return window.localStorage.getItem(LATER(orgId)) === "1"; } catch { return false; }
}
function sayLater(orgId: string) {
  try { window.localStorage.setItem(LATER(orgId), "1"); } catch { /* no storage: it holds until the page is left */ }
}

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
  // A new organization answers a few questions before it meets the frameworks (guided-start spec).
  const asked = useHash() === START_HASH; // from "Marcos", to answer them again
  const [left, setLeft] = useState(false);
  const later = left || (!asked && saidLater(orgId));
  const decides = Boolean(org) && canReviewControls(org!.role) && !later;
  const choosable = (query.data?.frameworks ?? []).some((f) => f.requirements > 0);
  const mayStart = decides && choosable && readinessQuery.isSuccess && (asked || !readinessQuery.data.some(started));
  const start = useStart(orgId, mayStart);
  const leave = () => { leaveStart(); setLeft(true); window.scrollTo(0, 0); };
  const header = (actions?: React.ReactNode) => org ? <PageHeader title={org.organization_name} actions={actions} /> : null;
  // Whoever may see the questions waits for the answer: the frameworks must not flash by first.
  if (query.isPending || (decides && choosable && readinessQuery.isPending) || (mayStart && start.isPending)) return <>{header()}<div className="dashboard-loading" role="status" aria-busy="true">
    <p>{t("loading")}</p><div className="dashboard-skeleton" aria-hidden="true" /><div className="dashboard-skeleton" aria-hidden="true" />
  </div></>;
  if (query.isError) return <>{header()}<LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const trialEnd = org && canReviewControls(org.role) ? <TrialEnd org={org} readiness={readiness} evidence={query.data.evidence_count} /> : null;
  if (mayStart && start.data && (asked || start.data.pending)) return <div className="dashboard panel-grid">{header()}{trialEnd}
    <GuidedStart orgId={orgId} start={start.data} frameworks={query.data.frameworks} underway={readiness.filter(started).map((r) => r.key)}
      onLater={() => { sayLater(orgId); leave(); }} onDone={leave} /></div>;
  const frameworks = query.data.frameworks.filter((f) => !hidden.has(f.key));
  const lead = leadOf(frameworks, readiness);
  const underway = readiness.some(started);
  const refresh = query.data.frameworks.some((f) => f.snapshot) || query.data.scans.length > 0
    ? <button className="dashboard-button" disabled={query.isFetching} onClick={() => void query.refetch()}>{query.isFetching ? t("refreshing") : t("refresh")}</button> : null;
  const admin = !org || canReviewControls(org.role); // the steps and the checklist are an admin's work
  const contributor = Boolean(org) && !admin && isContributor(org!.role); // their own work comes before the figures (issue 717)
  const first = underway || !admin ? null : <FirstSteps orgId={orgId} frameworks={frameworks} readiness={readiness} />;
  return <div className="dashboard panel-grid">
    {header(refresh)}
    {trialEnd}
    {!org && refresh ? <div className="dashboard-toolbar">{refresh}</div> : null}
    {lead && !contributor ? <PhoneFigure r={lead} orgId={orgId} /> : null}
    <div className="home-grid">
      <div className="home-main">
        {org && !isContributor(org.role) ? <AuditorStart readiness={readiness} org={org} />
          : contributor ? <MyStart org={org!} others={tasks} />
          : underway || tasks.length > 0 || !admin ? <AttentionList items={tasks} readiness={readiness} org={membership} /> : null}
        {org ? <GettingStarted org={org} readiness={readiness} fallback={first} /> : first}
      </div>
      <FrameworkLines frameworks={frameworks} readiness={readiness} orgId={orgId} role={org?.role} />
      {underway ? <RecordsGlance org={membership} /> : null}
    </div>
    {query.data.development ? <p className="dashboard-environment">{t("development")}</p> : null}
  </div>;
}
