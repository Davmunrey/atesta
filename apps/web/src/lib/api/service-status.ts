import { useQuery } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "./schema";
import { api } from "./client";

export type ServiceIncident = components["schemas"]["StatusIncidentOut"];

/** What the team publishes about the service (customer-experience spec, issue 721). Public: no session is needed. */
export function useServiceStatus() {
  return useQuery({ queryKey: ["service-status"], retry: false, staleTime: 5 * 60_000, queryFn: () => unwrap(api.GET("/api/v1/status")) });
}
