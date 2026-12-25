import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

export type RiskMethod = components["schemas"]["MethodOut"];
export type RiskTerm = components["schemas"]["ScaleTerm"];
export type RiskAnalysis = components["schemas"]["AnalysisOut"];
export type RiskAnalysisSummary = components["schemas"]["AnalysisSummary"];
export type RiskAsset = components["schemas"]["AssetOut"];
export type RiskThreat = components["schemas"]["ThreatOut"];
export type RiskThreatInput = components["schemas"]["ThreatIn"];

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const at = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, analysis_id: id } } });

export const riskCsvUrl = (orgId: string, id: string): string =>
  `/api/v1/orgs/${encodeURIComponent(orgId)}/risk-analyses/${encodeURIComponent(id)}/export.csv`;

export function useRiskMethod(orgId: string) {
  return useQuery({ queryKey: ["risk-method", orgId], staleTime: Infinity, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/risk-method", inOrg(orgId))) });
}

export function useRiskAnalyses(orgId: string) {
  return useQuery({ queryKey: ["risk-analyses", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/risk-analyses", inOrg(orgId))) });
}

export function useRiskAnalysis(orgId: string, id: string) {
  return useQuery({ queryKey: ["risk-analyses", orgId, id], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}", at(orgId, id))) });
}

/** Every write returns the whole analysis: its risks depend on all the assets. */
function useRiskMutation<I>(orgId: string, fn: (input: I) => Promise<RiskAnalysis>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (data) => client.setQueryData(["risk-analyses", orgId, data.id], data),
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: ["risk-analyses", orgId] }),
      client.invalidateQueries({ queryKey: ["risks", orgId] }), // it lists the accepted ones
      client.invalidateQueries({ queryKey: ["assets", orgId] }), // an asset new to an analysis joins them
      client.invalidateQueries({ queryKey: ["routines-due", orgId] }),
    ]),
  });
}

export function useCreateRiskAnalysis(orgId: string) {
  return useRiskMutation(orgId, (body: components["schemas"]["AnalysisIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses", { ...inOrg(orgId), body })));
}

export function useRecordAsset(orgId: string, id: string) {
  return useRiskMutation(orgId, (body: components["schemas"]["AssetIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets", { ...at(orgId, id), body })));
}

export function useTakeAssets(orgId: string, id: string) {
  return useRiskMutation(orgId, (asset_ids: string[]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets/from-inventory", { ...at(orgId, id), body: { asset_ids } })));
}

export function useRemoveAsset(orgId: string, id: string) {
  return useRiskMutation(orgId, (assetId: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets/{asset_id}/remove",
    { params: { path: { org_id: orgId, analysis_id: id, asset_id: assetId } } })));
}

export function useRecordThreat(orgId: string, id: string) {
  return useRiskMutation(orgId, (body: RiskThreatInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/threats", { ...at(orgId, id), body })));
}

export function useRemoveThreat(orgId: string, id: string) {
  return useRiskMutation(orgId, (body: components["schemas"]["ThreatRef"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/threats/remove", { ...at(orgId, id), body })));
}

export function useAcceptRisk(orgId: string, id: string) {
  return useRiskMutation(orgId, (body: components["schemas"]["AcceptanceIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/acceptance", { ...at(orgId, id), body })));
}
