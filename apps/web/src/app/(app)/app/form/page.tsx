"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { FormView } from "@/components/form-view";
import { ErrorMessage } from "@atesta/ui/error-message";
import { ApiError } from "@atesta/ui/api-error";
import { selectOrg } from "@/lib/org";

export default function FormPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  const framework = params.get("framework");
  if (org === null || !framework) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  return <FormView org={org} frameworkKey={framework} tableCode={params.get("table")} />;
}
