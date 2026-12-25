import { type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

export type CorrectiveAction = components["schemas"]["CorrectiveActionOut"];
export type CorrectiveActionInput = components["schemas"]["ActionIn"];
export type MyAction = components["schemas"]["MyAction"];

/** One change to an action; each adds a line to its history (requirement-register spec). */
export type ActionChange =
  | { kind: "plan"; body: components["schemas"]["ActionChangeIn"] }
  | { kind: "close"; body: components["schemas"]["ActionCloseIn"] }
  | { kind: "reopen"; body: components["schemas"]["ActionNoteIn"] };

/** What an action belongs to: a framework's review, a risk of the register, or nothing (a general task, work-plan spec). */
export type ActionParent = { framework: string } | { risk: string } | { task: true };

/** What failed and proposes a task: a control or a test of a service (linked-records spec). */
export type TaskProposal = components["schemas"]["TaskProposal"];
type Failure = { control_key: string } | { continuity_test_id: string };
const failureOf = (p: TaskProposal): Failure => p.control_key ? { control_key: p.control_key } : { continuity_test_id: p.continuity_test_id! };

const LIST = "/api/v1/orgs/{org_id}/frameworks/{framework_key}/corrective-actions";
const OF_RISK = "/api/v1/orgs/{org_id}/risks/{risk_id}/actions";
const PROPOSALS = "/api/v1/orgs/{org_id}/task-proposals";
const TASKS = "/api/v1/orgs/{org_id}/tasks";
const key = (orgId: string, frameworkKey: string) => ["corrective-actions", orgId, frameworkKey] as const;
const mine = (orgId: string) => ["my-corrective-actions", orgId] as const;

export function useCorrectiveActions(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: key(orgId, frameworkKey), retry: false,
    queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId, framework_key: frameworkKey } } })),
  });
}

function useActionMutation<T>(orgId: string, parent: ActionParent, mutationFn: (input: T) => Promise<unknown>) {
  const client = useQueryClient();
  const list = "framework" in parent ? key(orgId, parent.framework) : ["risk" in parent ? "risks" : "tasks", orgId];
  return useMutation({
    mutationFn,
    onSuccess: () => Promise.all([list, mine(orgId), ["tasks", orgId], ["plan", orgId], ["task-proposals", orgId]].map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}

/** `failure`: the proposal it accepts; without one, the person writes it from nothing. */
export function useCreateCorrectiveAction(orgId: string, parent: ActionParent, failure?: TaskProposal) {
  return useActionMutation(orgId, parent, ({ requirement_code, ...task }: CorrectiveActionInput): Promise<unknown> => failure
    ? unwrap(api.POST(PROPOSALS, { params: { path: { org_id: orgId } }, body: { ...task, ...failureOf(failure) } }))
    : "task" in parent
    ? unwrap(api.POST(TASKS, { params: { path: { org_id: orgId } }, body: task }))
    : "risk" in parent
    ? unwrap(api.POST(OF_RISK, { params: { path: { org_id: orgId, risk_id: parent.risk } }, body: task }))
    : unwrap(api.POST(LIST, { params: { path: { org_id: orgId, framework_key: parent.framework } }, body: { ...task, requirement_code } })));
}

export function useTaskProposals(orgId: string, enabled = true) {
  return useQuery({
    queryKey: ["task-proposals", orgId], retry: false, staleTime: 0, enabled,
    queryFn: () => unwrap(api.GET(PROPOSALS, { params: { path: { org_id: orgId } } })),
  });
}

/** There is nothing to do about it: the reason is kept as an action closed as dropped. */
export function useDismissProposal(orgId: string, failure: TaskProposal) {
  return useActionMutation(orgId, { task: true }, (body: { title: string; note: string }) =>
    unwrap(api.POST(`${PROPOSALS}/dismissals`, { params: { path: { org_id: orgId } }, body: { ...body, ...failureOf(failure) } })));
}

export function useChangeCorrectiveAction(orgId: string, parent: ActionParent, actionId: string) {
  return useActionMutation(orgId, parent, (change: ActionChange): Promise<unknown> => {
    if ("task" in parent) {
      const params = { path: { org_id: orgId, task_id: actionId } };
      if (change.kind === "plan") return unwrap(api.POST(`${TASKS}/{task_id}/plan`, { params, body: change.body }));
      if (change.kind === "close") return unwrap(api.POST(`${TASKS}/{task_id}/close`, { params, body: change.body }));
      return unwrap(api.POST(`${TASKS}/{task_id}/reopen`, { params, body: change.body }));
    }
    if ("risk" in parent) {
      const params = { path: { org_id: orgId, risk_id: parent.risk, action_id: actionId } };
      if (change.kind === "plan") return unwrap(api.POST(`${OF_RISK}/{action_id}/plan`, { params, body: change.body }));
      if (change.kind === "close") return unwrap(api.POST(`${OF_RISK}/{action_id}/close`, { params, body: change.body }));
      return unwrap(api.POST(`${OF_RISK}/{action_id}/reopen`, { params, body: change.body }));
    }
    const params = { path: { org_id: orgId, framework_key: parent.framework, action_id: actionId } };
    if (change.kind === "plan") return unwrap(api.POST(`${LIST}/{action_id}/plan`, { params, body: change.body }));
    if (change.kind === "close") return unwrap(api.POST(`${LIST}/{action_id}/close`, { params, body: change.body }));
    return unwrap(api.POST(`${LIST}/{action_id}/reopen`, { params, body: change.body }));
  });
}

/** The open actions the signed-in person owns, across frameworks and risks (Mi trabajo). */
export function useMyCorrectiveActions(orgId: string, enabled = true, options: { meta?: QueryMeta } = {}) {
  return useQuery({
    queryKey: mine(orgId), retry: false, enabled, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/my-work/corrective-actions", { params: { path: { org_id: orgId } } })),
  });
}
