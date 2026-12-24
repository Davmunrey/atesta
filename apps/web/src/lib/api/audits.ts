import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type AuditSummary = Schemas["InternalAuditSummary"];
export type Audit = Schemas["InternalAuditOut"];
export type AuditPlanInput = Schemas["AuditPlanIn"];
export type AuditChangeInput = Schemas["AuditChangeIn"];
export type AuditFinding = Schemas["AuditFindingOut"];
export type AuditFindingInput = Schemas["AuditFindingIn"];
export type AuditFindingActionInput = Schemas["AuditFindingActionIn"];
export type AuditReportInput = Schemas["AuditReportIn"];

export const FINDING_KINDS = ["major", "minor", "observation"] as const satisfies readonly AuditFinding["kind"][];

const LIST = "/api/v1/orgs/{org_id}/internal-audits";
const ONE = `${LIST}/{audit_id}` as const;

export function useAudits(orgId: string) {
  return useQuery({ queryKey: ["internal-audits", orgId], queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId } } })) });
}

export function useAudit(orgId: string, auditId: string) {
  return useQuery({
    queryKey: ["internal-audits", orgId, auditId], retry: false,
    queryFn: () => unwrap(api.GET(ONE, { params: { path: { org_id: orgId, audit_id: auditId } } })),
  });
}

function useAuditMutation<I>(orgId: string, fn: (input: I) => Promise<Audit>, also: string[] = []) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(["internal-audits", "routines-due", ...also].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function usePlanAudit(orgId: string) {
  return useAuditMutation(orgId, (body: AuditPlanInput) => unwrap(api.POST(LIST, { params: { path: { org_id: orgId } }, body })));
}

export function useChangeAudit(orgId: string, auditId: string) {
  return useAuditMutation(orgId, (body: AuditChangeInput) => unwrap(api.PUT(ONE, { params: { path: { org_id: orgId, audit_id: auditId } }, body })));
}

export function useRecordFinding(orgId: string, auditId: string) {
  return useAuditMutation(orgId, (body: AuditFindingInput) =>
    unwrap(api.POST(`${ONE}/findings`, { params: { path: { org_id: orgId, audit_id: auditId } }, body })));
}

export function useWithdrawFinding(orgId: string, auditId: string, findingId: string) {
  return useAuditMutation(orgId, () =>
    unwrap(api.POST(`${ONE}/findings/{finding_id}/withdraw`, { params: { path: { org_id: orgId, audit_id: auditId, finding_id: findingId } } })));
}

export function useOpenFindingAction(orgId: string, auditId: string, findingId: string) {
  return useAuditMutation(orgId, (body: AuditFindingActionInput) =>
    unwrap(api.POST(`${ONE}/findings/{finding_id}/action`, { params: { path: { org_id: orgId, audit_id: auditId, finding_id: findingId } }, body })),
  ["corrective-actions", "my-corrective-actions"]);
}

export function useConcludeAudit(orgId: string, auditId: string) {
  return useAuditMutation(orgId, (body: AuditReportInput) =>
    unwrap(api.POST(`${ONE}/conclude`, { params: { path: { org_id: orgId, audit_id: auditId } }, body })));
}
