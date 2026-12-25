import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type Rehearsals = Schemas["Rehearsals"];
export type RehearsalSummary = Schemas["RehearsalSummary"];
export type Rehearsal = Schemas["RehearsalOut"];
export type RehearsalDocument = Schemas["RehearsalDocument"];
export type RehearsalInput = Schemas["RehearsalIn"];
export type RehearsalQuestion = Schemas["RehearsalQuestion"];
export type RaisedQuestion = Schemas["RaisedQuestion"];
export type RehearsalAnswer = NonNullable<RehearsalQuestion["answer"]>;
export type RehearsalActionInput = Schemas["ActionIn"];

const LIST = "/api/v1/orgs/{org_id}/audit-rehearsals";
const ONE = `${LIST}/{rehearsal_id}` as const;
const QUESTION = `${ONE}/questions/{question_id}` as const;

export function useRehearsals(orgId: string) {
  return useQuery({ queryKey: ["rehearsals", orgId], queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId } } })) });
}

export function useRehearsal(orgId: string, id: string) {
  return useQuery({
    queryKey: ["rehearsals", orgId, id], retry: false,
    queryFn: () => unwrap(api.GET(ONE, { params: { path: { org_id: orgId, rehearsal_id: id } } })),
  });
}

/** The sample as the dossier shows it today. An answer changes nothing in it, so it has its own key.
 *  Read again on each visit, not on the way back to the tab: an objection that moved would close the task being written. */
export function useRehearsalDocument(orgId: string, id: string) {
  return useQuery({
    queryKey: ["rehearsal-document", orgId, id], retry: false, staleTime: 0, refetchOnWindowFocus: false, refetchOnReconnect: false,
    queryFn: () => unwrap(api.GET(`${ONE}/document`, { params: { path: { org_id: orgId, rehearsal_id: id } } })),
  });
}

export function useStartRehearsal(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: RehearsalInput) => unwrap(api.POST(LIST, { params: { path: { org_id: orgId } }, body })),
    onSettled: () => client.invalidateQueries({ queryKey: ["rehearsals", orgId] }),
  });
}

export function useAnswerQuestion(orgId: string, id: string, questionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (answer: RehearsalAnswer) =>
      unwrap(api.POST(`${QUESTION}/answer`, { params: { path: { org_id: orgId, rehearsal_id: id, question_id: questionId } }, body: { answer } })),
    onSettled: () => client.invalidateQueries({ queryKey: ["rehearsals", orgId] }),
  });
}

/** The question becomes a corrective action, so every list of open work reads it again. */
export function useOpenQuestionAction(orgId: string, id: string, questionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: RehearsalActionInput) =>
      unwrap(api.POST(`${QUESTION}/action`, { params: { path: { org_id: orgId, rehearsal_id: id, question_id: questionId } }, body })),
    onSettled: () => Promise.all(["rehearsals", "corrective-actions", "my-corrective-actions", "plan"].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}
