import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type ObjectiveSummary = Schemas["ObjectiveSummary"];
export type Objective = Schemas["ObjectiveOut"];
export type ObjectiveInput = Schemas["ObjectiveIn"];
export type MeasurementInput = Schemas["MeasurementIn"];
export type ObjectiveCloseInput = Schemas["ObjectiveCloseIn"];
export type Committee = Schemas["CommitteeOut"];
export type CommitteeInput = Schemas["CommitteeIn"];
export type MeetingSummary = Schemas["MeetingSummary"];
export type Meeting = Schemas["MeetingOut"];
export type MeetingInput = Schemas["MeetingIn"];
export type MeetingSaveInput = Schemas["MeetingSaveIn"];
export type MeetingApprovalInput = Schemas["MeetingApprovalIn"];
export type Decision = Schemas["DecisionOut"];
export type DecisionInput = Schemas["MeetingDecisionIn"];
export type DecisionActionInput = Schemas["DecisionActionIn"];
export type ReviewFigures = Schemas["ReviewFigures"];
export type RiskFact = Schemas["RiskFact"];
export type RegisterFacts = Schemas["RegisterFacts"];

export const OUTCOMES = ["achieved", "not_achieved", "dropped"] as const satisfies readonly ObjectiveCloseInput["outcome"][];

const OBJECTIVES = "/api/v1/orgs/{org_id}/objectives";
const OBJECTIVE = `${OBJECTIVES}/{objective_id}` as const;
const COMMITTEES = "/api/v1/orgs/{org_id}/committees";
const MEETINGS = "/api/v1/orgs/{org_id}/meetings";
const MEETING = `${MEETINGS}/{meeting_id}` as const;

const inOrg = (org_id: string) => ({ params: { path: { org_id } } });

export function useObjectives(orgId: string) {
  return useQuery({ queryKey: ["objectives", orgId], queryFn: () => unwrap(api.GET(OBJECTIVES, inOrg(orgId))) });
}

export function useObjective(orgId: string, id: string) {
  return useQuery({ queryKey: ["objectives", orgId, id], retry: false, queryFn: () => unwrap(api.GET(OBJECTIVE, { params: { path: { org_id: orgId, objective_id: id } } })) });
}

export function useCommittees(orgId: string) {
  return useQuery({ queryKey: ["committees", orgId], queryFn: () => unwrap(api.GET(COMMITTEES, inOrg(orgId))) });
}

export function useMeetings(orgId: string) {
  return useQuery({ queryKey: ["meetings", orgId], queryFn: () => unwrap(api.GET(MEETINGS, inOrg(orgId))) });
}

export function useMeeting(orgId: string, id: string) {
  return useQuery({ queryKey: ["meetings", orgId, id], retry: false, queryFn: () => unwrap(api.GET(MEETING, { params: { path: { org_id: orgId, meeting_id: id } } })) });
}

function useGovernance<I, O>(orgId: string, fn: (input: I) => Promise<O>, also: string[] = []) {
  const client = useQueryClient();
  const sending = useRef<Promise<O> | null>(null); // a double click joins the first one: nothing is recorded twice
  return useMutation({
    mutationFn: (input: I) => sending.current ??= fn(input).finally(() => { sending.current = null; }),
    onSettled: () => Promise.all(["objectives", "committees", "meetings", "routines-due", ...also].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function useSetObjective(orgId: string) {
  return useGovernance(orgId, (body: ObjectiveInput) => unwrap(api.POST(OBJECTIVES, { ...inOrg(orgId), body })));
}

export function useChangeObjective(orgId: string, objective_id: string) {
  return useGovernance(orgId, (body: Schemas["ObjectiveChangeIn"]) => unwrap(api.PUT(OBJECTIVE, { params: { path: { org_id: orgId, objective_id } }, body })));
}

export function useMeasureObjective(orgId: string, objective_id: string) {
  return useGovernance(orgId, (body: MeasurementInput) => unwrap(api.POST(`${OBJECTIVE}/measurements`, { params: { path: { org_id: orgId, objective_id } }, body })));
}

export function useCloseObjective(orgId: string, objective_id: string) {
  return useGovernance(orgId, (body: ObjectiveCloseInput) => unwrap(api.POST(`${OBJECTIVE}/close`, { params: { path: { org_id: orgId, objective_id } }, body })));
}

export function useReopenObjective(orgId: string, objective_id: string) {
  return useGovernance(orgId, () => unwrap(api.POST(`${OBJECTIVE}/reopen`, { params: { path: { org_id: orgId, objective_id } } })));
}

export function useCreateCommittee(orgId: string) {
  return useGovernance(orgId, (body: CommitteeInput) => unwrap(api.POST(COMMITTEES, { ...inOrg(orgId), body })));
}

export function useChangeCommittee(orgId: string, committee_id: string) {
  return useGovernance(orgId, (body: Schemas["CommitteeChangeIn"]) => unwrap(api.PUT(`${COMMITTEES}/{committee_id}`, { params: { path: { org_id: orgId, committee_id } }, body })));
}

export function usePlanMeeting(orgId: string) {
  return useGovernance(orgId, (body: MeetingInput) => unwrap(api.POST(MEETINGS, { ...inOrg(orgId), body })));
}

export function useSaveMeeting(orgId: string, meeting_id: string) {
  return useGovernance(orgId, (body: MeetingSaveInput) => unwrap(api.PUT(MEETING, { params: { path: { org_id: orgId, meeting_id } }, body })));
}

export function useApproveMeeting(orgId: string, meeting_id: string) {
  return useGovernance(orgId, (body: MeetingApprovalInput) => unwrap(api.POST(`${MEETING}/approve`, { params: { path: { org_id: orgId, meeting_id } }, body })));
}

export function useRecordDecision(orgId: string, meeting_id: string) {
  return useGovernance(orgId, (body: DecisionInput) => unwrap(api.POST(`${MEETING}/decisions`, { params: { path: { org_id: orgId, meeting_id } }, body })));
}

export function useWithdrawDecision(orgId: string, meeting_id: string, decision_id: string) {
  return useGovernance(orgId, () => unwrap(api.POST(`${MEETING}/decisions/{decision_id}/withdraw`, { params: { path: { org_id: orgId, meeting_id, decision_id } } })));
}

export function useOpenDecisionAction(orgId: string, meeting_id: string, decision_id: string) {
  return useGovernance(orgId, (body: DecisionActionInput) =>
    unwrap(api.POST(`${MEETING}/decisions/{decision_id}/action`, { params: { path: { org_id: orgId, meeting_id, decision_id } }, body })), ["corrective-actions", "my-corrective-actions"]);
}
