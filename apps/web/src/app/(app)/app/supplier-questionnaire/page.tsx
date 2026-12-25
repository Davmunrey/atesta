"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useMe } from "@/components/auth-gate";
import { QuestionnaireView } from "@/components/questionnaire-view";
import { selectOrg } from "@/lib/org";

export default function SupplierQuestionnairePage() {
  return <Suspense><Page /></Suspense>;
}

/** With no id it writes a new questionnaire. */
function Page() {
  const params = useSearchParams();
  const org = selectOrg(useMe().memberships, params.get("org"));
  const id = params.get("id");
  return org === null ? <ErrorMessage error={new ApiError(404, "identity.not_found")} /> : <QuestionnaireView key={id} org={org} questionnaireId={id} />;
}
