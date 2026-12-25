"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useMe } from "@/components/auth-gate";
import { EvidenceRequestsView } from "@/components/evidence-requests";
import { selectOrg } from "@/lib/org";

export default function EvidenceRequestsPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const org = selectOrg(useMe().memberships, useSearchParams().get("org"));
  return org === null ? <ErrorMessage error={new ApiError(404, "identity.not_found")} /> : <EvidenceRequestsView org={org} />;
}
