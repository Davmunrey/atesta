import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type RiskRegister = Schemas["RegisterOut"];
export type RiskSummary = Schemas["RiskSummary"];
export type SupplierCandidate = Schemas["SupplierCandidate"];
export type RiskDetail = Schemas["RiskDetail"];
export type RiskEvaluation = Schemas["EvaluationOut"];
export type RiskAppetite = Schemas["AppetiteOut"];
export type RiskInput = Schemas["RiskIn"];
export type RiskEvaluationInput = Schemas["EvaluationIn"];
export type RiskCategory = Schemas["Category"];

export const CATEGORIES = ["legal", "financial", "operational", "technology"] as const satisfies readonly RiskCategory[];

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const at = (orgId: string, riskId: string) => ({ params: { path: { org_id: orgId, risk_id: riskId } } });

export const risksCsvUrl = (orgId: string, lang: string): string => `/api/v1/orgs/${encodeURIComponent(orgId)}/risks/export.csv?lang=${lang}`;

export function useRiskRegister(orgId: string) {
  return useQuery({ queryKey: ["risks", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/risks", inOrg(orgId))) });
}

export function useRisk(orgId: string, riskId: string) {
  return useQuery({ queryKey: ["risks", orgId, riskId], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/risks/{risk_id}", at(orgId, riskId))) });
}

function useRegisterMutation<I, O>(orgId: string, fn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: ["risks", orgId] }),
      client.invalidateQueries({ queryKey: ["routines-due", orgId] }),
    ]),
  });
}

export function useCreateRisk(orgId: string) {
  return useRegisterMutation(orgId, (body: RiskInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/risks", { ...inOrg(orgId), body })));
}

/** The supplier is fixed once recorded, so a change never sends it. */
export function useUpdateRisk(orgId: string, riskId: string) {
  return useRegisterMutation(orgId, ({ title, description, category, owner_user_id, control_keys, version_id }: RiskInput & { version_id: string }) =>
    unwrap(api.PUT("/api/v1/orgs/{org_id}/risks/{risk_id}", { ...at(orgId, riskId), body: { title, description, category, owner_user_id, control_keys, version_id } })));
}

export function useEvaluateRisk(orgId: string, riskId: string) {
  return useRegisterMutation(orgId, (body: RiskEvaluationInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/risks/{risk_id}/evaluations", { ...at(orgId, riskId), body })));
}

export function useCloseRisk(orgId: string, riskId: string) {
  return useRegisterMutation(orgId, (note: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/risks/{risk_id}/close", { ...at(orgId, riskId), body: { note } })));
}

export function useReopenRisk(orgId: string, riskId: string) {
  return useRegisterMutation(orgId, (note: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/risks/{risk_id}/reopen", { ...at(orgId, riskId), body: { note } })));
}

export function useApproveAppetite(orgId: string) {
  return useRegisterMutation(orgId, (body: Schemas["AppetiteIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-appetite", { ...inOrg(orgId), body })));
}
