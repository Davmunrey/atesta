"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { AuthorityReportView } from "@/components/authority-report-view";
import { ErrorMessage } from "@atesta/ui/error-message";
import { ApiError } from "@atesta/ui/api-error";
import { selectOrg } from "@/lib/org";

export default function AuthorityReportPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  const framework = params.get("framework");
  const id = params.get("id");
  if (org === null || !framework || !id) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  return <AuthorityReportView key={id} org={org} frameworkKey={framework} reportId={id} />;
}
