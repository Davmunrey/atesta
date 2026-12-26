import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { ApiError, errorCode, unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { multipart } from "./multipart";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
const LIST = "/api/v1/orgs/{org_id}/client-questionnaires";
const ONE = `${LIST}/{questionnaire_id}` as const;
const QUESTION = `${ONE}/questions/{question_id}` as const;

export type QuestionnaireSummary = Schemas["QuestionnaireSummary"];
export type ClientQuestionnaire = Schemas["ClientQuestionnaireOut"];
export type ClientQuestion = Schemas["ClientQuestionOut"];
export type ClientProposal = Schemas["ClientProposal"];
export type TopicRecords = Schemas["TopicRecords"];
export type QuestionnaireNames = Schemas["QuestionnaireNames"];
export type ReadSheet = Schemas["ReadSheet"];
/** How to read one sheet, as a person left it. It travels as JSON beside the file. */
export type SheetChoice = Pick<ReadSheet, "name" | "header_row" | "columns" | "headings">;
export type AnswerInput = Schemas["ClientAnswerIn"];
export type AnswerValue = NonNullable<AnswerInput["value"]>;
export type QuestionnaireStatus = Schemas["QuestionnaireStatusIn"];
export const VALUES = ["yes", "partly", "no", "not_applicable"] as const satisfies readonly AnswerValue[];
export const COLUMNS = ["question", "answer", "comment", "reference", "section"] as const;

const KEY = "client-questionnaires";
const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const inOne = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, questionnaire_id: id } } });

export function useClientQuestionnaires(orgId: string) {
  return useQuery({ queryKey: [KEY, orgId], queryFn: () => unwrap(api.GET(LIST, inOrg(orgId))) });
}

/** Its proposals follow the records, so each visit asks again. */
export function useClientQuestionnaire(orgId: string, id: string) {
  return useQuery({ queryKey: [KEY, orgId, id], retry: false, staleTime: 0, queryFn: () => unwrap(api.GET(ONE, inOne(orgId, id))) });
}

/** What would be read from a client's file. Nothing is recorded. */
export function useReadClientFile(orgId: string) {
  return useMutation({
    retry: false,
    mutationFn: ({ file, sheets }: { file: File; sheets?: SheetChoice[] }) => unwrap(api.POST(`${LIST}/read`, { ...inOrg(orgId), ...multipart(file, { sheets }) })),
  });
}

/** The lists that show how a questionnaire stands and when it is due. */
function useStale(orgId: string) {
  const client = useQueryClient();
  return () => {
    for (const key of ["plan", "routines-due", "my-work"]) void client.invalidateQueries({ queryKey: [key, orgId] });
    void client.invalidateQueries({ queryKey: [KEY, orgId], exact: true });
  };
}

export type NewQuestionnaire = QuestionnaireNames & ({ file: File; sheets: SheetChoice[] } | { file?: undefined; questions: string });

export function useCreateClientQuestionnaire(orgId: string) {
  const stale = useStale(orgId);
  return useMutation({
    retry: false,
    mutationFn: (made: NewQuestionnaire): Promise<ClientQuestionnaire> => {
      if (!made.file) return unwrap(api.POST(`${LIST}/pasted`, { ...inOrg(orgId), body: made }));
      const { file, ...options } = made;
      return unwrap(api.POST(LIST, { ...inOrg(orgId), ...multipart(file, options) }));
    },
    onSuccess: stale,
  });
}

/** Every change answers with the questionnaire as it stands, so the page never waits to read it again. */
function useChange<T>(orgId: string, id: string, send: (change: T) => Promise<ClientQuestionnaire>) {
  const client = useQueryClient();
  const stale = useStale(orgId);
  return useMutation({
    mutationFn: send,
    onSuccess: async (now) => {
      await client.cancelQueries({ queryKey: [KEY, orgId, id] }); // one asked before the change would undo it here
      client.setQueryData<ClientQuestionnaire>([KEY, orgId, id], now);
      stale();
    },
  });
}

export function useAnswerClientQuestion(orgId: string, id: string, questionId: string) {
  return useChange(orgId, id, (body: AnswerInput) =>
    unwrap(api.POST(`${QUESTION}/answer`, { params: { path: { org_id: orgId, questionnaire_id: id, question_id: questionId } }, body })));
}

/** Which records answer the question: a topic, none (""), or the one Grulla recognises (null). */
export function useChooseTopic(orgId: string, id: string, questionId: string) {
  return useChange(orgId, id, (topic: string | null) =>
    unwrap(api.POST(`${QUESTION}/topic`, { params: { path: { org_id: orgId, questionnaire_id: id, question_id: questionId } }, body: { topic } })));
}

export function useRenameClientQuestionnaire(orgId: string, id: string) {
  return useChange(orgId, id, (body: QuestionnaireNames) => unwrap(api.PUT(ONE, { ...inOne(orgId, id), body })));
}

export function useQuestionnaireStatus(orgId: string, id: string) {
  return useChange(orgId, id, (body: QuestionnaireStatus) => unwrap(api.POST(`${ONE}/status`, { ...inOne(orgId, id), body })));
}

/** Accepts at once the answers already given to the very same questions, or those the file had. */
export function useReuseAnswers(orgId: string, id: string) {
  const client = useQueryClient();
  const stale = useStale(orgId);
  return useMutation({
    mutationFn: (source: "previous" | "file") => unwrap(api.POST(`${ONE}/answers/reuse`, { ...inOne(orgId, id), body: { source } })),
    onSuccess: async () => { stale(); await client.invalidateQueries({ queryKey: [KEY, orgId, id] }); },
  });
}

/** The client's own workbook with the answers in its cells, and how many did not fit whole. */
export function useFillClientFile(orgId: string, id: string) {
  return useMutation({
    retry: false,
    mutationFn: async (file: File) => {
      const { data, error, response } = await api.POST(`${ONE}/file`, { ...inOne(orgId, id), parseAs: "blob", ...multipart(file, {}) });
      if (!response.ok || !data) throw new ApiError(response.status, errorCode(error));
      return { content: data as Blob, shortened: Number(response.headers.get("x-atesta-shortened") ?? 0) };
    },
  });
}
