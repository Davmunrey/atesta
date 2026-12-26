import { type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { unwrap } from "@atesta/ui/api-error";

export type AuditQuestion = components["schemas"]["AuditQuestionOut"];
export type QuestionInput = components["schemas"]["QuestionIn"];

/** What the auditor concludes on a measure of their sample; it goes with a note. */
export type Conclusion = NonNullable<AuditQuestion["messages"][number]["conclusion"]>;
export type AuditSample = components["schemas"]["SampleOut"];

/** One turn on a question: a new question or answer, or the auditor accepting it. */
export type QuestionTurn = { kind: "reply"; body: string } | { kind: "accept"; read: number; conclusion?: Conclusion; note?: string };

const LIST = "/api/v1/orgs/{org_id}/audit-questions";
const key = (orgId: string) => ["audit-questions", orgId] as const;

/** Every question of the organization, those that wait for it first (auditor-questions spec). */
export function useAuditQuestions(orgId: string, enabled = true, options: { meta?: QueryMeta } = {}) {
  return useQuery({
    queryKey: key(orgId), retry: false, enabled, ...options,
    queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId } } })),
  });
}

/** The saved question replaces its old copy at once, then the list is read again for its order. */
function useQuestionMutation<T>(orgId: string, mutationFn: (input: T) => Promise<AuditQuestion>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (saved) => {
      client.setQueryData<AuditQuestion[]>(key(orgId), (list) =>
        list && (list.some((q) => q.id === saved.id) ? list.map((q) => (q.id === saved.id ? saved : q)) : [...list, saved]));
    },
    onSettled: () => client.invalidateQueries({ queryKey: key(orgId) }), // a refused turn also means there is something new to read
  });
}

export function useAskQuestion(orgId: string) {
  return useQuestionMutation(orgId, (body: QuestionInput) =>
    unwrap(api.POST(LIST, { params: { path: { org_id: orgId } }, body })));
}

export function useQuestionTurn(orgId: string, questionId: string) {
  const params = { path: { org_id: orgId, question_id: questionId } };
  return useQuestionMutation(orgId, (turn: QuestionTurn) => turn.kind === "accept"
    ? unwrap(api.POST(`${LIST}/{question_id}/accept`, { params, body: { messages_read: turn.read, conclusion: turn.conclusion ?? null, note: turn.note ?? "" } }))
    : unwrap(api.POST(`${LIST}/{question_id}/messages`, { params, body: { body: turn.body } })));
}

/** Under the questions' own key: what changes one is read again with the other. */
const samples = (orgId: string) => [...key(orgId), "samples"] as const;

/** The auditors' samples, the latest first (issue 816). */
export function useAuditSamples(orgId: string) {
  return useQuery({
    queryKey: samples(orgId), retry: false,
    queryFn: () => unwrap(api.GET(`${LIST}/samples`, { params: { path: { org_id: orgId } } })),
  });
}

export function useRequestSample(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["SampleIn"]) => unwrap(api.POST(`${LIST}/samples`, { params: { path: { org_id: orgId } }, body })),
    onSettled: () => client.invalidateQueries({ queryKey: key(orgId) }),
  });
}
