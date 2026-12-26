import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import type { Membership } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type AiStatus = Schemas["AiStatus"];
export type AiDraft = Schemas["AiDraft"];
export type AiDraftPart = Schemas["AiDraftPart"];
export type PolicyDraft = Schemas["PolicyDraft"];

const PATH = "/api/v1/orgs/{org_id}/ai";
const key = (orgId: string) => ["ai", orgId];
const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });

/** Whether this installation has AI drafts and this organization turned them on (ai-drafts spec). */
export function useAiStatus(orgId: string, enabled = true) {
  return useQuery({ queryKey: key(orgId), retry: false, enabled, staleTime: 300_000, queryFn: () => unwrap(api.GET(PATH, inOrg(orgId))) });
}

/** Whether to offer a draft to this person. Without an answer nothing is offered: everything can be done by hand. */
export function useAiOn(org: Membership): boolean {
  const status = useAiStatus(org.organization_id, isContributor(org.role)).data;
  return status?.available === true && status.enabled;
}

export function useSetAi(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AiSettingIn"]) => unwrap(api.PUT(PATH, { ...inOrg(orgId), body })),
    onSuccess: (now) => client.setQueryData(key(orgId), now),
    // The provider changed since it was read about: show the one there is now.
    onError: () => void client.invalidateQueries({ queryKey: key(orgId) }),
  });
}

/** A draft is not asked for twice by itself: each one costs, also when its answer is lost. */
function useDraft<I, O>(orgId: string, ask: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({ retry: false, mutationFn: ask, onSettled: () => void client.invalidateQueries({ queryKey: key(orgId) }) });
}

export function useDraftPolicySection(orgId: string, policyId: string) {
  return useDraft(orgId, (body: Schemas["PolicyDraftIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/policies/{policy_id}/ai-draft", { params: { path: { org_id: orgId, policy_id: policyId } }, body })));
}

export function useDraftClientAnswer(orgId: string, questionnaireId: string, questionId: string) {
  return useDraft(orgId, () => unwrap(api.POST("/api/v1/orgs/{org_id}/client-questionnaires/{questionnaire_id}/questions/{question_id}/ai-draft", { params: { path: { org_id: orgId, questionnaire_id: questionnaireId, question_id: questionId } } })));
}

export function useDraftAuditPoints(orgId: string, auditId: string) {
  return useDraft(orgId, (body: Schemas["AuditPointsIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/internal-audits/{audit_id}/ai-points", { params: { path: { org_id: orgId, audit_id: auditId } }, body })));
}
