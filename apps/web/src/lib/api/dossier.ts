import { useQuery } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

export type Dossier = components["schemas"]["Dossier"];
export type Months = components["schemas"]["DossierMonths"];
export const PERIODS: readonly Months[] = [3, 6, 12];

/** The auditor dossier of one framework (auditor-dossier spec), over the last months. Opening it is an audit event.
 *  While another period arrives, the page keeps the one it has. */
export function useDossier(orgId: string, frameworkKey: string, months: Months) {
  return useQuery({
    queryKey: ["dossier", orgId, frameworkKey, months], retry: false, staleTime: Infinity,
    placeholderData: (last: Dossier | undefined, from) => from?.queryKey[1] === orgId && from.queryKey[2] === frameworkKey ? last : undefined,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier",
      { params: { path: { org_id: orgId, framework_key: frameworkKey }, query: { months } } })),
  });
}
