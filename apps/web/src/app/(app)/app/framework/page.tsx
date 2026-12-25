"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useMe } from "@/components/auth-gate";
import { ErrorMessage } from "@atesta/ui/error-message";
import { FrameworkDetailView } from "@/components/framework-detail";
import { ApiError } from "@atesta/ui/api-error";
import { useVisit } from "@/components/queue-place";
import { selectOrg } from "@/lib/org";

export default function FrameworkPage() {
  return <Suspense><FrameworkHome /></Suspense>;
}

function FrameworkHome() {
  const visit = useVisit();
  const params = useSearchParams();
  const { id: userId, memberships } = useMe();
  const org = selectOrg(memberships, params.get("org"));
  const key = params.get("framework");
  const measure = params.get("measure") ?? undefined;
  if (!org) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  if (!key) return <ErrorMessage error={new ApiError(404, "compliance.not_found")} />;
  return <FrameworkDetailView key={`${org.organization_id}:${key}:${measure ?? ""}:${visit}`} orgId={org.organization_id} frameworkKey={key} measure={measure} role={org.role} userId={userId} orgName={org.organization_name} />;
}
