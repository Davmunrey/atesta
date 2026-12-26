import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type AiRules = Schemas["AiRules"];
export type AiSystem = Schemas["AiSystemOut"];
export type AiSystemDetail = Schemas["AiSystemDetail"];
export type AiSystemInput = Schemas["AiSystemIn"];
export type AiAssessmentInput = Schemas["AiAssessmentIn"];

export const AI_OUTCOMES = ["proceed", "stop"] as const satisfies readonly AiAssessmentInput["outcome"][];
/** The official categories, by the group the page shows them in. */
export const AI_GROUPS = ["prohibited", "high_risk", "transparency"] as const satisfies readonly (keyof AiRules)[];

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const one = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, system_id: id } } });

/** The official texts change with a release, not while a person works. */
export function useAiRules(orgId: string) {
  return useQuery({ queryKey: ["ai-rules", orgId], staleTime: Infinity, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/ai-rules", inOrg(orgId))) });
}

/** The register of AI systems (ai-systems spec). */
export function useAiSystems(orgId: string, enabled = true) {
  return useQuery({ queryKey: ["ai-systems", orgId], enabled, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/ai-systems", inOrg(orgId))) });
}

export function useAiSystem(orgId: string, id: string) {
  return useQuery({ queryKey: ["ai-systems", orgId, id], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/ai-systems/{system_id}", one(orgId, id))) });
}

function useAiSystemMutation<I, O>(orgId: string, mutationFn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => Promise.all(["ai-systems", "routines-due", "record-use", "evidence"].map((name) => client.invalidateQueries({ queryKey: [name, orgId] }))) });
}

export function useCreateAiSystem(orgId: string) {
  return useAiSystemMutation(orgId, (body: AiSystemInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/ai-systems", { ...inOrg(orgId), body })));
}

export function useChangeAiSystem(orgId: string, id: string) {
  return useAiSystemMutation(orgId, (body: Schemas["AiSystemChangeIn"]) => unwrap(api.PUT("/api/v1/orgs/{org_id}/ai-systems/{system_id}", { ...one(orgId, id), body })));
}

export function useAssessAiSystem(orgId: string, id: string) {
  return useAiSystemMutation(orgId, (body: AiAssessmentInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/ai-systems/{system_id}/assessments", { ...one(orgId, id), body })));
}
