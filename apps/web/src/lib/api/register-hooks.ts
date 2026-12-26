import { type QueryClient, type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { FOR_FRAME, FOR_QUEUE } from "@/lib/late-answers";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

export type Register = components["schemas"]["Register"];
export type RegisterItem = components["schemas"]["RegisterItem"];
export type AssessmentInput = components["schemas"]["AssessmentIn"];
export type AssessmentReviewInput = components["schemas"]["AssessmentReviewIn"];
export type AxisValues = components["schemas"]["ScopeIn"]["axis_values"];

const key = (orgId: string, frameworkKey: string) => ["register", orgId, frameworkKey] as const;
const path = (orgId: string, frameworkKey: string) => ({ path: { org_id: orgId, framework_key: frameworkKey } });

/** The organization's own register (requirement-register spec). A 404 means the framework has none. */
export function useRegister(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: key(orgId, frameworkKey), retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/register", { params: path(orgId, frameworkKey) })),
  });
}

export type Crosswalk = components["schemas"]["CrosswalkOut"];

/** Published relations to other frameworks, with this organization's record there (framework-crosswalk spec). */
export function useCrosswalks(orgId: string, frameworkKey: string, enabled: boolean) {
  return useQuery({
    queryKey: ["crosswalks", orgId, frameworkKey], retry: false, enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/crosswalks", { params: path(orgId, frameworkKey) })),
  });
}

function useRegisterMutation<T, R>(orgId: string, frameworkKey: string, mutationFn: (input: T) => Promise<R>) {
  const client = useQueryClient();
  // Invalidating the register prefix also refreshes its history. Also after a refusal: it can say that
  // someone else changed the register, and trying again needs what is there now.
  return useMutation({ mutationFn, onSettled: () => client.invalidateQueries({ queryKey: key(orgId, frameworkKey) }) });
}

export function useRecordScope(orgId: string, frameworkKey: string) {
  return useRegisterMutation(orgId, frameworkKey, (axis_values: AxisValues) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/scope", { params: path(orgId, frameworkKey), body: { axis_values } })));
}

/** `onStored` runs once the API has it, before the register is read again. */
export function useRecordAssessment(orgId: string, frameworkKey: string, onStored?: () => void) {
  return useRegisterMutation(orgId, frameworkKey, ({ code, body }: { code: string; body: AssessmentInput }) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/register/{requirement_code}", {
      params: { path: { org_id: orgId, framework_key: frameworkKey, requirement_code: code } }, body,
    })).then((stored) => { onStored?.(); return stored; }));
}

/** One owner and due date for many measures, all or nothing (guided-work spec). */
export function useRecordAssignments(orgId: string, frameworkKey: string) {
  return useRegisterMutation(orgId, frameworkKey, (body: components["schemas"]["AssignmentsIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/assignments", { params: path(orgId, frameworkKey), body })));
}

/** The measures the scope excludes, confirmed by a person, all or nothing (requirement-register spec). */
export function useConfirmExclusions(orgId: string, frameworkKey: string) {
  return useRegisterMutation(orgId, frameworkKey, (body: { requirement_codes: string[]; justification: string }) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/exclusions", { params: path(orgId, frameworkKey), body: { performed_by: "", ...body } })));
}

/** A person confirms or rejects an API key's proposal (mcp-server spec, ADR-005). */
export function useDecideProposal(orgId: string, frameworkKey: string) {
  return useRegisterMutation<{ id: string; verb: "confirm" | "reject" }, unknown>(orgId, frameworkKey, ({ id, verb }) => {
    const params = { path: { org_id: orgId, framework_key: frameworkKey, proposal_id: id } };
    return verb === "confirm"
      ? unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/proposals/{proposal_id}/confirm", { params }))
      : unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/proposals/{proposal_id}/reject", { params }));
  });
}

export function useRecordAssessmentReview(orgId: string, frameworkKey: string) {
  return useRegisterMutation(orgId, frameworkKey, (body: AssessmentReviewInput) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/assessment-reviews", { params: path(orgId, frameworkKey), body })));
}

/** Same-origin download links; the session cookie authenticates them. */
export function applicabilityUrl(orgId: string, frameworkKey: string, format: "csv" | "json"): string {
  const base = `/api/v1/orgs/${encodeURIComponent(orgId)}/frameworks/${encodeURIComponent(frameworkKey)}/applicability`;
  return format === "csv" ? `${base}.csv` : base;
}

export type MaturityReport = components["schemas"]["MaturityReport"];

/** Levels and indices for the yearly status report (status-report-exchange spec). */
export function useMaturity(orgId: string, frameworkKey: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: [...key(orgId, frameworkKey), "maturity"], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/maturity", { params: path(orgId, frameworkKey) })),
  });
}

export function maturityCsvUrl(orgId: string, frameworkKey: string): string {
  return `/api/v1/orgs/${encodeURIComponent(orgId)}/frameworks/${encodeURIComponent(frameworkKey)}/maturity.csv`;
}

export type Progress = { /** Without the ones waiting for confirmation. */ total: number; toConfirm: number; applies: number; notApplicable: number; assessed: number; implemented: number; partial: number };

/** The scope's rules exclude it and nobody has decided yet: neither assessed nor open work (issue 621).
 * One with specific criteria in the profile's guide stays open: someone has to judge it. */
export const toConfirm = (item: RegisterItem) => !item.assessment && item.proposal.decision === "not_applicable" && !item.proposal.criterion;

/** Nothing left to do on it: implemented, not applicable, or excluded by the scope. */
export const isSettled = (item: RegisterItem) => toConfirm(item) || item.assessment?.applicability === "not_applicable" || item.assessment?.implementation === "implemented";

/** Counts from the organization's recorded assessments; a proposal never counts as a decision. */
export function registerProgress(items: RegisterItem[]): Progress {
  const assessed = items.filter((i) => i.assessment);
  const applying = assessed.filter((i) => i.assessment!.applicability === "applies");
  const waiting = items.filter(toConfirm).length;
  return {
    total: items.length - waiting,
    toConfirm: waiting,
    assessed: assessed.length,
    applies: applying.length,
    notApplicable: assessed.length - applying.length,
    implemented: applying.filter((i) => i.assessment!.implementation === "implemented").length,
    partial: applying.filter((i) => i.assessment!.implementation === "partially_implemented").length,
  };
}

/** Requirements grouped by their code prefix (the code without its last segment), in code order. */
export function groupByPrefix<T extends { code: string }>(items: T[]): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const prefix = item.code.includes(".") ? item.code.slice(0, item.code.lastIndexOf(".")) : item.code;
    groups.set(prefix, [...(groups.get(prefix) ?? []), item]);
  }
  return [...groups.entries()];
}

/** Groups in the order the pack declares its headings (the source's own order), then the rest. */
export function orderGroups<T>(groups: [string, T][], declared: string[]): [string, T][] {
  const rank = (prefix: string) => { const i = declared.indexOf(prefix); return i === -1 ? declared.length : i; };
  return [...groups].sort(([a], [b]) => rank(a) - rank(b));
}

export type HistoryPoint = components["schemas"]["HistoryPoint"];
export type AssignmentInput = components["schemas"]["AssignmentIn"];

export function useRegisterHistory(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: [...key(orgId, frameworkKey), "history"], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/register/history", { params: path(orgId, frameworkKey) })),
  });
}

export function useScoreTrend(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: ["trend", orgId, frameworkKey], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/trend", { params: path(orgId, frameworkKey) })),
  });
}

export function useRecordAssignment(orgId: string, frameworkKey: string) {
  return useRegisterMutation(orgId, frameworkKey, ({ code, body }: { code: string; body: AssignmentInput }) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/register/{requirement_code}/assignment", {
      params: { path: { org_id: orgId, framework_key: frameworkKey, requirement_code: code } }, body,
    })));
}

/** Not implemented and past its due date: the one state an owner must act on now. */
export function isOverdue(item: RegisterItem, today: string): boolean {
  const due = item.assignment?.due_on;
  return Boolean(due && due < today && !isSettled(item));
}

/** Open measures (applicable and not yet implemented) per owner id; null collects the unowned. */
export function workload(items: RegisterItem[]): Map<string | null, number> {
  const counts = new Map<string | null, number>();
  for (const item of items) {
    if (isSettled(item)) continue;
    const owner = item.assignment?.owner_user_id ?? null;
    counts.set(owner, (counts.get(owner) ?? 0) + 1);
  }
  return counts;
}

export type MyWorkItem = components["schemas"]["MyWorkItem"];

/** Mi trabajo: the measures assigned to the signed-in person, across frameworks (rbac spec). */
export function useMyWork(orgId: string, enabled = true, options: { meta?: QueryMeta } = {}) {
  return useQuery({
    queryKey: ["my-work", orgId], retry: false, enabled, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/my-work", { params: { path: { org_id: orgId } } })),
  });
}

/** A Mi trabajo row is overdue on the same rule as the register: past due and still open. */
export function isMyWorkOverdue(item: MyWorkItem, today: string): boolean {
  const done = item.applicability === "not_applicable" || item.implementation === "implemented";
  return Boolean(item.due_on && item.due_on < today && !done);
}

type OrganizationReadiness = components["schemas"]["OrganizationReadiness"];
/** The counts everywhere; whether it is followed, its audit date, its groups and what lacks evidence on the home. */
export type Readiness = components["schemas"]["FrameworkReadiness"] & Partial<Pick<OrganizationReadiness, "followed" | "audit_on" | "audit_id" | "groups" | "unevidenced">>;

/** Self-assessment counts per framework for the dashboard cockpit (readiness-cockpit spec). */
export function useReadiness(orgId: string, options: { meta?: QueryMeta; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: ["readiness", orgId], retry: false, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/readiness", { params: { path: { org_id: orgId } } })),
  });
}

export type RecordKey = components["schemas"]["RecordUse"]["key"];

/** Which records a followed framework asks for, and which hold something (console-navigation spec).
 *  Asked for again after anything is saved: the first record of a register brings its entry to the menu. */
export function useRecordUse(orgId: string, enabled: boolean, options: { meta?: QueryMeta } = FOR_QUEUE) {
  return useQuery({
    queryKey: ["record-use", orgId], retry: false, enabled, staleTime: 60_000, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/record-use", { params: { path: { org_id: orgId } } })),
  });
}

/** Everything that reads only the followed frameworks, after one is followed or dropped. */
export const refreshFollowed = (client: QueryClient, orgId: string) =>
  Promise.all(["readiness", "my-work", "record-use", "routines-due", "law-changes", "incidents"].map((key) => client.invalidateQueries({ queryKey: [key, orgId] })));

/** Whether the organization follows a framework, and when its audit is (home-goals spec). */
export function useSetGoal(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ frameworkKey, body }: { frameworkKey: string; body: components["schemas"]["GoalIn"] }) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/goal", { params: path(orgId, frameworkKey), body })),
    onSuccess: () => Promise.all([refreshFollowed(client, orgId), client.resetQueries({ queryKey: ["start", orgId] })]), // reset: the questions must not open on the old choice
  });
}

/** Global search over the catalog's requirements (console-shell spec); 2 characters or more. */
export function useSearch(orgId: string, q: string) {
  return useQuery({
    queryKey: ["search", orgId, q], retry: false, enabled: q.length >= 2, staleTime: 60_000, ...FOR_FRAME,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/search", { params: { path: { org_id: orgId }, query: { q } } })),
  });
}
