"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useMe } from "@/components/auth-gate";
import { QuestionnairesView } from "@/components/questionnaires-view";
import { selectOrg } from "@/lib/org";

export default function SupplierQuestionnairesPage() {
  return <Suspense><Page /></Suspense>;
}

function Page() {
  const org = selectOrg(useMe().memberships, useSearchParams().get("org"));
  return org === null ? <ErrorMessage error={new ApiError(404, "identity.not_found")} /> : <QuestionnairesView org={org} />;
}
