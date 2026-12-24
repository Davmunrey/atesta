"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { ImportView } from "@/components/import-view";
import type { ImportTarget } from "@/lib/api/imports";
import { selectOrg } from "@/lib/org";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";

export default function ImportPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  if (org === null) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  const framework = params.get("framework");
  const analysis = params.get("analysis");
  const target: ImportTarget = framework ? { kind: "register", framework } : analysis ? { kind: "assets", analysis } : { kind: "suppliers" };
  return <ImportView key={`${org.organization_id}:${framework}:${analysis}`} org={org} target={target} />;
}
