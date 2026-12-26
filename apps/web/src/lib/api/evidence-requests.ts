import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { expectOk, unwrap, unwrapRead } from "@atesta/ui/api-error";
import { evidenceAdded } from "./evidence-hooks";

type Schemas = components["schemas"];
export type EvidenceRequest = Schemas["EvidenceRequestOut"];
export type CreatedEvidenceRequest = Schemas["CreatedEvidenceRequest"];
export type PublicEvidenceRequest = Schemas["PublicEvidenceRequest"];
export type EvidenceAnswerInput = Schemas["EvidenceAnswerIn"];

/** An answer date is from today to 90 days ahead (evidence-requests spec). */
export const MAX_REQUEST_DAYS = 90;

const LIST = "/api/v1/orgs/{org_id}/evidence-requests";
const one = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, request_id: id } } });

/** The open requests of one control, or of the whole organization. */
export function useEvidenceRequests(orgId: string, controlKey?: string, enabled = true) {
  return useQuery({
    queryKey: ["evidence-requests", orgId, controlKey ?? ""], enabled,
    queryFn: () => unwrap(api.GET(LIST, { params: { path: { org_id: orgId }, query: controlKey ? { control_key: controlKey } : {} } })),
  });
}

function useRequestMutation<I, O>(orgId: string, fn: (input: I) => Promise<O>, also?: () => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: also,
    onSettled: () => Promise.all(["evidence-requests", "routines-due"].map((key) => client.invalidateQueries({ queryKey: [key, orgId] }))),
  });
}

export function useAskEvidence(orgId: string, controlKey: string) {
  return useRequestMutation(orgId, (body: Schemas["EvidenceRequestIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/controls/{control_key}/evidence-requests", { params: { path: { org_id: orgId, control_key: controlKey } }, body })));
}

export function useReplaceEvidenceLink(orgId: string, id: string) {
  return useRequestMutation(orgId, (body: Schemas["EvidenceLinkDateIn"]) => unwrap(api.POST(`${LIST}/{request_id}/link`, { ...one(orgId, id), body })));
}

/** `accept` records the answer as evidence of its control; `discard` leaves nothing there. `cancel` is
 * for a request with no answer: if one has just arrived, it is refused, so nobody loses it unread. */
export function useDecideEvidence(orgId: string, request: EvidenceRequest) {
  const client = useQueryClient();
  return useRequestMutation(orgId, (decision: "accept" | "discard" | "cancel") => decision === "accept"
    ? expectOk(api.POST(`${LIST}/{request_id}/accept`, one(orgId, request.id)))
    : expectOk(api.POST(`${LIST}/{request_id}/discard`, { ...one(orgId, request.id), body: { answered: decision === "discard" } })),
  () => evidenceAdded(client, orgId, request.control_key));
}

/** The side of who answers: no account, no cookie; the token goes only in request bodies. */
export function useEvidenceLink(token: string | null) {
  return useQuery({
    queryKey: ["evidence-link", token], retry: false, enabled: token !== null, staleTime: Infinity, refetchOnWindowFocus: false,
    queryFn: () => unwrapRead(api.POST("/api/v1/evidence-request/link", { body: { token: token ?? "" } })),
  });
}

export function useAnswerEvidence() {
  return useMutation({ mutationFn: (body: EvidenceAnswerInput) => expectOk(api.POST("/api/v1/evidence-request/answer", { body })) });
}
