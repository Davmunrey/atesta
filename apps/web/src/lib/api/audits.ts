import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type AuditSummary = Schemas["InternalAuditSummary"];
export type Audit = Schemas["InternalAuditOut"];
export type AuditNewInput = Schemas["AuditNewIn"];
export type AuditKind = AuditSummary["kind"];
export type AuditPreparation = Schemas["Preparation"];
export type PreparationStep = Schemas["PreparationStep"];
export type AuditChangeInput = Schemas["AuditChangeIn"];
export type AuditFinding = Schemas["AuditFindingOut"];
export type AuditFindingInput = Schemas["AuditFindingIn"];
export type AuditFindingActionInput = Schemas["AuditFindingActionIn"];
export type AuditReportInput = Schemas["AuditReportIn"];

export const AUDIT_KINDS = ["internal", "certification", "surveillance", "renewal"] as const satisfies readonly AuditKind[];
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

/** What to have done before an external audit. Outside the audits' own key: finishing or cancelling one would ask for a
 *  preparation it no longer has. A change of plan asks for it again, by its version. */
export function useAuditPreparation(orgId: string, auditId: string, versionId: string) {
  return useQuery({
    queryKey: ["audit-preparation", orgId, auditId, versionId], retry: false, staleTime: 0,
    queryFn: () => unwrap(api.GET(`${ONE}/preparation`, { params: { path: { org_id: orgId, audit_id: auditId } } })),
  });
}

function useAuditMutation<I>(orgId: string, fn: (input: I) => Promise<Audit>, also: string[] = []) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(["internal-audits", "routines-due", "plan", ...also].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

/** An external audit sets the audit date of its frameworks. */
const DATES = ["readiness"];

export function usePlanAudit(orgId: string) {
  return useAuditMutation(orgId, (body: AuditNewInput) => unwrap(api.POST(LIST, { params: { path: { org_id: orgId } }, body })), DATES);
}

export function useChangeAudit(orgId: string, auditId: string) {
  return useAuditMutation(orgId, (body: AuditChangeInput) => unwrap(api.PUT(ONE, { params: { path: { org_id: orgId, audit_id: auditId } }, body })), DATES);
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
    unwrap(api.POST(`${ONE}/conclude`, { params: { path: { org_id: orgId, audit_id: auditId } }, body })), DATES);
}

export function useRecordCause(orgId: string, auditId: string, findingId: string) {
  return useAuditMutation(orgId, (body: Schemas["FindingCauseIn"]) =>
    unwrap(api.POST(`${ONE}/findings/{finding_id}/cause`, { params: { path: { org_id: orgId, audit_id: auditId, finding_id: findingId } }, body })));
}

/** One that says the correction did not work opens the corrective action again. */
export function useCheckFinding(orgId: string, auditId: string, findingId: string) {
  return useAuditMutation(orgId, (body: Schemas["FindingCheckIn"]) =>
    unwrap(api.POST(`${ONE}/findings/{finding_id}/check`, { params: { path: { org_id: orgId, audit_id: auditId, finding_id: findingId } }, body })),
  ["corrective-actions", "my-corrective-actions"]);
}
