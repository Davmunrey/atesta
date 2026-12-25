"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { ErrorMessage } from "@atesta/ui/error-message";
import { ActivityRecordView, NewActivityView } from "@/components/activity-record-view";
import { ApiError } from "@atesta/ui/api-error";
import { selectOrg } from "@/lib/org";

export default function ProcessingActivityPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  const id = params.get("id");
  if (org === null) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  return id ? <ActivityRecordView key={id} org={org} activityId={id} /> : <NewActivityView org={org} />;
}
