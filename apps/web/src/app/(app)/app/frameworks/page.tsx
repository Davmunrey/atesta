"use client";

import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FrameworkChoice } from "@/components/framework-choice";
import { FrameworkLedger } from "@/components/framework-ledger";
import { LawChangesPanel } from "@/components/law-changes-view";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";
import { ScanHistory } from "@/components/scan-history";
import { ApiError } from "@atesta/ui/api-error";
import { useOverview } from "@/lib/api/hooks";
import { useReadiness } from "@/lib/api/register-hooks";
import { orgHome, selectOrg } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";

export default function FrameworksPage() {
  return <Suspense><Frameworks /></Suspense>;
}

function Frameworks() {
  const c = useTranslations("console");
  const t = useTranslations("cockpit.choice");
  const org = selectOrg(useMe().memberships, useSearchParams().get("org"));
  const overview = useOverview(org?.organization_id ?? "");
  const readiness = useReadiness(org?.organization_id ?? "");
  if (org === null) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  const hidden = new Set((readiness.data ?? []).filter((r) => r.followed === false).map((r) => r.key));
  return <>
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: c("frameworks") }]}
      title={c("frameworks")} help={c("frameworksPage")}
      actions={overview.data && canReviewControls(org.role) ? <FrameworkChoice frameworks={overview.data.frameworks} readiness={readiness.data ?? []} orgId={org.organization_id} /> : null} />
    {overview.isError ? <LoadError error={overview.error} onRetry={() => void overview.refetch()} />
      : overview.data ? <div className="panel-grid">
        <FrameworkLedger frameworks={overview.data.frameworks.filter((f) => !hidden.has(f.key))} orgId={org.organization_id} readiness={readiness.data ?? []} headless />
        {hidden.size > 0 ? <details className="templates-fold"><summary>{t("unfollowed", { count: hidden.size })}</summary>
          <FrameworkLedger frameworks={overview.data.frameworks.filter((f) => hidden.has(f.key))} orgId={org.organization_id} readiness={readiness.data ?? []} headless /></details> : null}
        <LawChangesPanel orgId={org.organization_id} />
        {/* The latest scans moved here from the home (console-unification spec). */}
        {overview.data.scans.length > 0 || overview.data.evidence_count > 0 ? <ScanHistory scans={overview.data.scans} evidenceCount={overview.data.evidence_count} /> : null}
      </div>
      : <Loading />}
  </>;
}
