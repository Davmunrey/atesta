import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "./schema";
import { api } from "./client";

type Schemas = components["schemas"];
export type Incident = Schemas["StatusIncidentOut"];
export type NewIncident = Schemas["IncidentIn"];
export type IncidentUpdate = Schemas["UpdateIn"];
const KEY = ["service-status"] as const;

/** What the status page says now (operator-portal spec, "Service status"). */
export function useServiceStatus() {
  return useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET("/api/v1/service-status")) });
}

/** Both writes answer with the whole status as the public now reads it. */
export function useOpenIncident() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: NewIncident) => unwrap(api.POST("/api/v1/service-status/incidents", { body })),
    onSuccess: (status) => client.setQueryData(KEY, status),
  });
}

export function useUpdateIncident(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: IncidentUpdate) => unwrap(api.POST("/api/v1/service-status/incidents/{incident_id}/updates", { params: { path: { incident_id: id } }, body })),
    onSuccess: (status) => client.setQueryData(KEY, status),
  });
}
