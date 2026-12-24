import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

export type CorrectiveAction = components["schemas"]["CorrectiveActionOut"];
export type CorrectiveActionInput = components["schemas"]["ActionIn"];
export type MyAction = components["schemas"]["MyAction"];

/** One change to an action; each adds a line to its history (requirement-register spec). */
export type ActionChange =
  | { kind: "plan"; body: components["schemas"]["ActionPlanIn"] }
  | { kind: "close"; body: components["schemas"]["ActionCloseIn"] }
  | { kind: "reopen"; body: components["schemas"]["ActionNoteIn"] };

const LIST = "/api/v1/orgs/{org_id}/frameworks/{framework_key}/corrective-actions";
const key = (orgId: string, frameworkKey: string) => ["corrective-actions", orgId, frameworkKey] as const;
const mine = (orgId: string) => ["my-corrective-actions", orgId] as const;

export function useCorrectiveActions(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: key(orgId, frameworkKey), retry: false,
    queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId, framework_key: frameworkKey } } })),
  });
}

function useActionMutation<T>(orgId: string, frameworkKey: string, mutationFn: (input: T) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => Promise.all([key(orgId, frameworkKey), mine(orgId)].map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}

export function useCreateCorrectiveAction(orgId: string, frameworkKey: string) {
  return useActionMutation(orgId, frameworkKey, (body: CorrectiveActionInput) =>
    unwrap(api.POST(LIST, { params: { path: { org_id: orgId, framework_key: frameworkKey } }, body })));
}

export function useChangeCorrectiveAction(orgId: string, frameworkKey: string, actionId: string) {
  const params = { path: { org_id: orgId, framework_key: frameworkKey, action_id: actionId } };
  return useActionMutation(orgId, frameworkKey, (change: ActionChange): Promise<unknown> => {
    if (change.kind === "plan") return unwrap(api.POST(`${LIST}/{action_id}/plan`, { params, body: change.body }));
    if (change.kind === "close") return unwrap(api.POST(`${LIST}/{action_id}/close`, { params, body: change.body }));
    return unwrap(api.POST(`${LIST}/{action_id}/reopen`, { params, body: change.body }));
  });
}

/** The open actions the signed-in person owns, across frameworks (Mi trabajo). */
export function useMyCorrectiveActions(orgId: string) {
  return useQuery({
    queryKey: mine(orgId), retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/my-work/corrective-actions", { params: { path: { org_id: orgId } } })),
  });
}
