import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type PrivacyRules = Schemas["PrivacyRules"];
export type Rule = Schemas["Rule"];
export type ProcessingRegister = Schemas["ProcessingRegister"];
export type Activity = Schemas["ActivityOut"];
export type ActivityDetail = Schemas["ActivityDetail"];
export type ActivityInput = Schemas["ActivityIn"];
export type PrivacyProfileInput = Schemas["PrivacyProfileIn"];
export type PrivacyReviewInput = Schemas["PrivacyReviewIn"];
export type Impact = Schemas["ImpactOut"];
export type ImpactRisk = Schemas["ImpactRisk"];
export type ImpactScreeningInput = Schemas["ImpactScreeningIn"];
export type ImpactAssessmentInput = Schemas["ImpactAssessmentIn"];
export type ImpactDecisionInput = Schemas["ImpactDecisionIn"];
export type PrivacyRequestSummary = Schemas["PrivacyRequestSummary"];
export type PrivacyRequest = Schemas["PrivacyRequestOut"];
export type PrivacyRequestInput = Schemas["PrivacyRequestIn"];
export type RequestEntryInput = Schemas["RequestEntryIn"];
export type Breach = Schemas["BreachVersionOut"];
export type BreachInput = Schemas["BreachIn"];
export type SupplierProcessing = Schemas["SupplierProcessingOut"];
export type SupplierProcessingInput = Schemas["SupplierProcessingIn"];

export const ACTIVITY_ROLES = ["controller", "joint", "processor"] as const satisfies readonly Activity["role"][];
export const LEVELS = ["low", "medium", "high"] as const satisfies readonly ImpactRisk["likelihood"][];
export const IMPACT_OUTCOMES = ["proceed", "consult", "stop"] as const satisfies readonly ImpactDecisionInput["outcome"][];
export const REQUEST_ENTRIES = ["answered", "extended", "identity_asked", "identity_confirmed", "note"] as const satisfies readonly RequestEntryInput["kind"][];
export const REQUEST_OUTCOMES = ["granted", "partial", "refused", "no_data", "forwarded"] as const satisfies readonly NonNullable<RequestEntryInput["outcome"]>[];
export const NATURES = ["confidentiality", "integrity", "availability"] as const satisfies readonly Breach["nature"][number][];
export const BREACH_RISKS = ["unlikely", "likely", "high"] as const satisfies readonly NonNullable<Breach["risk"]>[];
export const SUPPLIER_ROLES = ["processor", "controller", "joint"] as const satisfies readonly SupplierProcessing["role"][];
export const SUBCONTRACTING = ["specific", "general", "none"] as const satisfies readonly NonNullable<SupplierProcessing["subcontracting"]>[];

const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const activity = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, activity_id: id } } });
const request = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, request_id: id } } });

/** The official texts change with a release, not while a person works. */
export function usePrivacyRules(orgId: string) {
  return useQuery({ queryKey: ["privacy-rules", orgId], staleTime: Infinity, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/rules", org(orgId))) });
}

export function useProcessingRegister(orgId: string) {
  return useQuery({ queryKey: ["privacy", orgId, "register"], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/register", org(orgId))) });
}

export function useActivityRecord(orgId: string, id: string) {
  return useQuery({ queryKey: ["privacy", orgId, "activity", id], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}", activity(orgId, id))) });
}

export function useImpact(orgId: string, id: string) {
  return useQuery({ queryKey: ["privacy", orgId, "impact", id], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}/impact", activity(orgId, id))) });
}

export function usePrivacyRequests(orgId: string) {
  return useQuery({ queryKey: ["privacy", orgId, "requests"], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/requests", org(orgId))) });
}

export function usePrivacyRequest(orgId: string, id: string) {
  return useQuery({ queryKey: ["privacy", orgId, "request", id], retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/privacy/requests/{request_id}", request(orgId, id))) });
}

export function useBreach(orgId: string, incidentId: string) {
  return useQuery({
    queryKey: ["incidents", orgId, incidentId, "breach"], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/incidents/{incident_id}/breach", { params: { path: { org_id: orgId, incident_id: incidentId } } })),
  });
}

export function useSupplierProcessing(orgId: string, supplierId: string) {
  return useQuery({
    queryKey: ["suppliers", orgId, supplierId, "processing"], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/suppliers/{supplier_id}/processing", { params: { path: { org_id: orgId, supplier_id: supplierId } } })),
  });
}

function useSave<I, O>(orgId: string, fn: (input: I) => Promise<O>, also: string[] = []) {
  const client = useQueryClient();
  return useMutation<O, Error, I>({
    mutationFn: fn,
    onSettled: () => Promise.all(["privacy", "routines-due", ...also].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export const useSavePrivacyProfile = (orgId: string) =>
  useSave(orgId, (body: PrivacyProfileInput) => unwrap(api.PUT("/api/v1/orgs/{org_id}/privacy/profile", { ...org(orgId), body })));

export const useConfirmRegister = (orgId: string) =>
  useSave(orgId, (body: PrivacyReviewInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/reviews", { ...org(orgId), body })));

export const useCreateActivity = (orgId: string) =>
  useSave(orgId, (body: ActivityInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/activities", { ...org(orgId), body })));

export const useUpdateActivity = (orgId: string, id: string) =>
  useSave(orgId, (body: ActivityInput) => unwrap(api.PUT("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}", { ...activity(orgId, id), body })));

export const useScreenActivity = (orgId: string, id: string) =>
  useSave(orgId, (body: ImpactScreeningInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}/impact/screenings", { ...activity(orgId, id), body })));

export const useSaveAssessment = (orgId: string, id: string) =>
  useSave(orgId, (body: ImpactAssessmentInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}/impact/assessments", { ...activity(orgId, id), body })));

export const useDecideImpact = (orgId: string, id: string) =>
  useSave(orgId, (body: ImpactDecisionInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/activities/{activity_id}/impact/decisions", { ...activity(orgId, id), body })));

export const useCreatePrivacyRequest = (orgId: string) =>
  useSave(orgId, (body: PrivacyRequestInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/requests", { ...org(orgId), body })));

export const useAddRequestEntry = (orgId: string, id: string) =>
  useSave(orgId, (body: RequestEntryInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/privacy/requests/{request_id}/entries", { ...request(orgId, id), body })));

export const useSaveBreach = (orgId: string, incidentId: string) =>
  useSave(orgId, (body: BreachInput) =>
    unwrap(api.PUT("/api/v1/orgs/{org_id}/incidents/{incident_id}/breach", { params: { path: { org_id: orgId, incident_id: incidentId } }, body })), ["incidents"]);

export const useSaveSupplierProcessing = (orgId: string, supplierId: string) =>
  useSave(orgId, (body: SupplierProcessingInput) =>
    unwrap(api.PUT("/api/v1/orgs/{org_id}/suppliers/{supplier_id}/processing", { params: { path: { org_id: orgId, supplier_id: supplierId } }, body })), ["suppliers"]);

export const registerCsvUrl = (orgId: string, locale: string): string =>
  `/api/v1/orgs/${encodeURIComponent(orgId)}/privacy/register.csv?lang=${locale === "en" ? "en" : "es"}`;
