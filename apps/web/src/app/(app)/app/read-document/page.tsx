"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { DocumentReader } from "@/components/document-reader";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { selectOrg } from "@/lib/org";

export default function ReadDocumentPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  if (org === null) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  return <DocumentReader org={org} purpose={params.get("for") === "policy" ? "policy" : "supplier"} supplierId={params.get("supplier") ?? undefined} />;
}
