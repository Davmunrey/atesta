import { useQuery } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

export type Report = components["schemas"]["Report"];

/** The monthly report for management (management-report spec). Opening it is an audit event, and reads it
 *  again: the person may come back from settling what it asked for. */
export function useReport(orgId: string, month: string) {
  return useQuery({
    queryKey: ["report", orgId, month], retry: false, staleTime: 0, refetchOnWindowFocus: false, refetchOnReconnect: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/report", { params: { path: { org_id: orgId }, query: { month } } })),
  });
}
