import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type LawChanges = Schemas["LawChangesOut"];
export type LawChange = Schemas["LawChangeOut"];
export type LawChangeReviewInput = Schemas["LawChangeReviewIn"];

export const LAW_OUTCOMES = ["no_action", "action_needed"] as const satisfies readonly LawChangeReviewInput["outcome"][];

export function useLawChanges(orgId: string) {
  return useQuery({ queryKey: ["law-changes", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/law-changes", { params: { path: { org_id: orgId } } })) });
}

export function useReviewLawChange(orgId: string, changeId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: LawChangeReviewInput) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/law-changes/{change_id}/reviews", { params: { path: { org_id: orgId, change_id: changeId } }, body })),
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: ["law-changes", orgId] }),
      client.invalidateQueries({ queryKey: ["routines-due", orgId] }),
      client.invalidateQueries({ queryKey: ["corrective-actions", orgId] }), // "action needed" opens one
      client.invalidateQueries({ queryKey: ["my-corrective-actions", orgId] }),
    ]),
  });
}
