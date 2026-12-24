import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type ContinuitySummary = Schemas["ContinuitySummary"];
export type Continuity = Schemas["ContinuityOut"];
export type ContinuityTest = Schemas["ContinuityTestOut"];
export type ContinuityInput = Schemas["ContinuityIn"];
export type ContinuityChangeInput = Schemas["ContinuityChangeIn"];
export type ContinuityApprovalInput = Schemas["ContinuityApprovalIn"];
export type ContinuityTestInput = Schemas["ContinuityTestIn"];

export const IMPACTS = ["none", "low", "moderate", "severe"] as const satisfies readonly ContinuitySummary["impact_4h"][];
export const IMPACT_TIMES = ["impact_4h", "impact_1d", "impact_3d", "impact_1w"] as const satisfies readonly (keyof ContinuitySummary)[];
export const TEST_KINDS = ["restore", "switch", "desk"] as const satisfies readonly ContinuityTest["kind"][];
export const TEST_OUTCOMES = ["worked", "with_problems", "failed"] as const satisfies readonly ContinuityTest["outcome"][];

const LIST = "/api/v1/orgs/{org_id}/continuity";
const ONE = `${LIST}/{service_id}` as const;

export function useContinuity(orgId: string) {
  return useQuery({ queryKey: ["continuity", orgId], queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId } } })) });
}

export function useContinuityService(orgId: string, serviceId: string) {
  return useQuery({
    queryKey: ["continuity", orgId, serviceId], retry: false,
    queryFn: () => unwrap(api.GET(ONE, { params: { path: { org_id: orgId, service_id: serviceId } } })),
  });
}

function useContinuityMutation<I>(orgId: string, fn: (input: I) => Promise<Continuity>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(["continuity", "routines-due"].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function useCreateContinuity(orgId: string) {
  return useContinuityMutation(orgId, (body: ContinuityInput) => unwrap(api.POST(LIST, { params: { path: { org_id: orgId } }, body })));
}

export function useChangeContinuity(orgId: string, serviceId: string) {
  return useContinuityMutation(orgId, (body: ContinuityChangeInput) => unwrap(api.PUT(ONE, { params: { path: { org_id: orgId, service_id: serviceId } }, body })));
}

export function useApproveContinuity(orgId: string, serviceId: string) {
  return useContinuityMutation(orgId, (body: ContinuityApprovalInput) =>
    unwrap(api.POST(`${ONE}/approvals`, { params: { path: { org_id: orgId, service_id: serviceId } }, body })));
}

export function useRecordContinuityTest(orgId: string, serviceId: string) {
  return useContinuityMutation(orgId, (body: ContinuityTestInput) =>
    unwrap(api.POST(`${ONE}/tests`, { params: { path: { org_id: orgId, service_id: serviceId } }, body })));
}
