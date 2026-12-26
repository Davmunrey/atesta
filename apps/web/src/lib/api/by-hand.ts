import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { expectOk, unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

/** Services Grulla does not connect to, with what to upload from each (manual-evidence-guides spec,
 *  issue 766). They are not connectors: nothing here reads the service. */
export type ByHandService = components["schemas"]["GuideService"];
export type ByHandDocument = components["schemas"]["GuideDocument"];

const path = "/api/v1/orgs/{org_id}/evidence-by-hand";

export function useByHand(orgId: string) {
  return useQuery({
    queryKey: ["by-hand", orgId],
    queryFn: () => unwrap(api.GET(path, { params: { path: { org_id: orgId } } })),
  });
}

/** What changes with a renewal: this list, and what falls due. */
export const renewalKeys = (orgId: string) => [["by-hand", orgId], ["routines-due", orgId], ["plan", orgId]];

export function useStopRenewing(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ service, document }: { service: string; document: string }) => expectOk(api.DELETE(`${path}/{service_key}/{document_id}`, {
      params: { path: { org_id: orgId, service_key: service, document_id: document } },
    })),
    onSettled: () => Promise.all(renewalKeys(orgId).map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}
