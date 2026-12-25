import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { refreshFollowed } from "./register-hooks";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

export type Start = components["schemas"]["StartOut"];

const key = (orgId: string) => ["start", orgId];

/** The guided start's questions, answers and proposal (guided-start spec). */
export function useStart(orgId: string, enabled = true) {
  return useQuery({ queryKey: key(orgId), retry: false, enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/start", { params: { path: { org_id: orgId } } })) });
}

export function useAnswerStart(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["StartAnswerIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/start/answers", { params: { path: { org_id: orgId } }, body })),
    onSuccess: (start) => client.setQueryData(key(orgId), start),
  });
}

export function useChooseFrameworks(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["ChoiceIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/start/frameworks", { params: { path: { org_id: orgId } }, body })),
    // The home needs the new choice before the questions leave it, or every framework flashes by.
    onSuccess: async (start) => {
      await refreshFollowed(client, orgId);
      client.setQueryData(key(orgId), start);
    },
  });
}
