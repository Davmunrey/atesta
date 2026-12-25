import { type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });

/** Every open piece of work, who has it and by when (work-plan spec). It draws on every register, so each visit asks again. */
export function usePlan(orgId: string, options: { meta?: QueryMeta; enabled?: boolean } = {}) {
  return useQuery({ queryKey: ["plan", orgId], retry: false, staleTime: 0, ...options, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/plan", inOrg(orgId))) });
}

export type TaskDetail = components["schemas"]["TaskDetail"];

/** One task or corrective action with its history, open or closed. */
export function useTask(orgId: string, taskId: string) {
  return useQuery({
    queryKey: ["tasks", orgId, taskId], retry: false, staleTime: 0,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/tasks/{task_id}", { params: { path: { org_id: orgId, task_id: taskId } } })),
  });
}

/** Who has some measures, or who is in charge of a record. */
export type Handover =
  | { framework: string; body: components["schemas"]["AssignmentsIn"] }
  | { framework?: undefined; body: components["schemas"]["RecordOwnerIn"] };

/** `also` are the lists of the page that hands it over. */
export function useHandover(orgId: string, also: string[] = []) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: Handover): Promise<unknown> => change.framework !== undefined
      ? unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/assignments", { params: { path: { org_id: orgId, framework_key: change.framework } }, body: change.body }))
      : unwrap(api.POST("/api/v1/orgs/{org_id}/record-owners", { ...inOrg(orgId), body: change.body })),
    onSuccess: () => Promise.all(["plan", "my-work", "readiness", "routines-due", "register", ...also].map((name) => client.invalidateQueries({ queryKey: [name, orgId] }))),
  });
}
