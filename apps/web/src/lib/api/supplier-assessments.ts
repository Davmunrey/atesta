import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import type { ActionChange } from "./corrective-actions";
import { api } from "./client";
import { unwrap, unwrapRead } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type Questionnaire = Schemas["QuestionnaireOut"];
export type QuestionnaireInput = Required<Schemas["QuestionnaireIn"]>;
export type Question = Required<Schemas["Question"]>;
export type AnswerValue = Schemas["AnswerValue"];
export type AssessmentSummary = Schemas["AssessmentSummary"];
export type SupplierAssessment = Schemas["SupplierAssessmentOut"];
export type CreatedAssessment = Schemas["CreatedAssessment"];
export type SupplierRisk = Schemas["SupplierRiskOut"];
export type SupplierRiskLevel = Schemas["SupplierRiskLevel"];
export type Correction = Schemas["SupplierCorrectionIn"];
export type EvaluationInput = Schemas["SupplierEvaluationIn"];
export type Followup = Schemas["FollowupOut"];
export type FollowupInput = Schemas["FollowupIn"];
export type PublicAssessment = Schemas["PublicAssessment"];
export type AnswerInput = Schemas["AnswerIn"];
export type SubmitInput = Schemas["SubmitIn"];

export const ANSWERS = ["yes", "partial", "no", "not_applicable"] as const satisfies readonly AnswerValue[];
/** An answer date is 1 to 90 days ahead (supplier-assessment spec). */
export const MAX_ANSWER_DAYS = 90;
export const MAX_QUESTIONS = 100;

const ORG = "/api/v1/orgs/{org_id}";
const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const supplier = (orgId: string, supplierId: string) => ({ params: { path: { org_id: orgId, supplier_id: supplierId } } });
const assessment = (orgId: string, assessmentId: string) => ({ params: { path: { org_id: orgId, assessment_id: assessmentId } } });

export function useQuestionnaires(orgId: string) {
  return useQuery({ queryKey: ["questionnaires", orgId], queryFn: () => unwrap(api.GET(`${ORG}/supplier-questionnaires`, org(orgId))) });
}

export function useQuestionnaire(orgId: string, id: string) {
  return useQuery({
    queryKey: ["questionnaires", orgId, id], retry: false,
    queryFn: () => unwrap(api.GET(`${ORG}/supplier-questionnaires/{questionnaire_id}`, { params: { path: { org_id: orgId, questionnaire_id: id } } })),
  });
}

/** Creates a questionnaire, or saves a new version over the `version` of the one named. */
export function useSaveQuestionnaire(orgId: string, id: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ version, ...body }: QuestionnaireInput & { version: number }) => id === null
      ? unwrap(api.POST(`${ORG}/supplier-questionnaires`, { ...org(orgId), body }))
      : unwrap(api.PUT(`${ORG}/supplier-questionnaires/{questionnaire_id}`, { params: { path: { org_id: orgId, questionnaire_id: id } }, body: { ...body, version } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["questionnaires", orgId] }),
  });
}

/** Everything a change to an assessment or a follow-up can move: both lists, the supplier and what falls due. */
function useAssessmentMutation<I, O>(orgId: string, fn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(["supplier-assessments", "supplier-followups", "suppliers", "routines-due"]
      .map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function useSupplierAssessments(orgId: string, supplierId: string) {
  return useQuery({ queryKey: ["supplier-assessments", orgId, "of", supplierId],
    queryFn: () => unwrap(api.GET(`${ORG}/suppliers/{supplier_id}/assessments`, supplier(orgId, supplierId))) });
}

export function useSupplierAssessment(orgId: string, assessmentId: string) {
  return useQuery({ queryKey: ["supplier-assessments", orgId, assessmentId], retry: false,
    queryFn: () => unwrap(api.GET(`${ORG}/supplier-assessments/{assessment_id}`, assessment(orgId, assessmentId))) });
}

export function useCreateAssessment(orgId: string, supplierId: string) {
  return useAssessmentMutation(orgId, (body: Schemas["SupplierAssessmentIn"]) =>
    unwrap(api.POST(`${ORG}/suppliers/{supplier_id}/assessments`, { ...supplier(orgId, supplierId), body })));
}

export function useReplaceAssessmentLink(orgId: string, assessmentId: string) {
  return useAssessmentMutation(orgId, (body: Schemas["LinkDateIn"]) =>
    unwrap(api.POST(`${ORG}/supplier-assessments/{assessment_id}/link`, { ...assessment(orgId, assessmentId), body })));
}

export function useCancelAssessment(orgId: string, assessmentId: string) {
  return useAssessmentMutation(orgId, () =>
    unwrap(api.POST(`${ORG}/supplier-assessments/{assessment_id}/cancel`, assessment(orgId, assessmentId))));
}

/** The risk with these corrections, before anyone decides. The API computes it and records nothing. */
export function useRiskPreview(orgId: string, assessmentId: string, corrections: Pick<Correction, "question" | "value">[], enabled: boolean) {
  return useQuery({
    queryKey: ["supplier-assessments", orgId, assessmentId, "risk", corrections], retry: false, enabled, placeholderData: keepPreviousData,
    queryFn: () => unwrapRead(api.POST(`${ORG}/supplier-assessments/{assessment_id}/risk`, { ...assessment(orgId, assessmentId), body: { corrections } })),
  });
}

export function useEvaluateAssessment(orgId: string, assessmentId: string) {
  return useAssessmentMutation(orgId, (body: EvaluationInput) =>
    unwrap(api.POST(`${ORG}/supplier-assessments/{assessment_id}/evaluations`, { ...assessment(orgId, assessmentId), body })));
}

const FOLLOWUPS = `${ORG}/suppliers/{supplier_id}/followups` as const;

export function useSupplierFollowups(orgId: string, supplierId: string) {
  return useQuery({ queryKey: ["supplier-followups", orgId, supplierId], queryFn: () => unwrap(api.GET(FOLLOWUPS, supplier(orgId, supplierId))) });
}

export function useCreateFollowup(orgId: string, supplierId: string) {
  return useAssessmentMutation(orgId, (body: FollowupInput) => unwrap(api.POST(FOLLOWUPS, { ...supplier(orgId, supplierId), body })));
}

export function useChangeFollowup(orgId: string, supplierId: string, followupId: string) {
  const params = { path: { org_id: orgId, supplier_id: supplierId, followup_id: followupId } };
  return useAssessmentMutation(orgId, (change: ActionChange): Promise<unknown> => {
    if (change.kind === "plan") return unwrap(api.POST(`${FOLLOWUPS}/{followup_id}/plan`, { params, body: change.body }));
    if (change.kind === "close") return unwrap(api.POST(`${FOLLOWUPS}/{followup_id}/close`, { params, body: change.body }));
    return unwrap(api.POST(`${FOLLOWUPS}/{followup_id}/reopen`, { params, body: change.body }));
  });
}

/** The supplier's side: no account, no cookie; the token goes only in request bodies. */
export function useAssessmentLink(token: string | null) {
  return useQuery({
    queryKey: ["assessment-link", token], retry: false, enabled: token !== null, staleTime: Infinity, refetchOnWindowFocus: false,
    queryFn: () => unwrapRead(api.POST("/api/v1/supplier-assessment/link", { body: { token: token ?? "" } })),
  });
}

export function useSubmitAnswers() {
  return useMutation({ mutationFn: (body: SubmitInput) => unwrap(api.POST("/api/v1/supplier-assessment/answers", { body })) });
}
