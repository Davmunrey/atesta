"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useMe } from "@/components/auth-gate";
import { ErrorMessage } from "@atesta/ui/error-message";
import { AuditQuestionsView } from "@/components/audit-questions";
import { ApiError } from "@atesta/ui/api-error";
import { selectOrg } from "@/lib/org";

export default function AuditQuestionsPage() {
  return (
    <Suspense>
      <AuditQuestions />
    </Suspense>
  );
}

function AuditQuestions() {
  const org = selectOrg(useMe().memberships, useSearchParams().get("org"));
  if (org === null) return <ErrorMessage error={new ApiError(404, "identity.not_found")} />;
  return <AuditQuestionsView org={org} />;
}
