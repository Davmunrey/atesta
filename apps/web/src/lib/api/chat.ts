import { useQuery, useQueryClient } from "@tanstack/react-query";
import { expectOk, unwrap, unwrapRead } from "@atesta/ui/api-error";
import { api } from "./client";
import type { components } from "./schema";
import { useMutation } from "./use-mutation";

/** Grulla in Slack and Microsoft Teams (chat-notices and chat-desk specs). */
export type ChatDestination = components["schemas"]["ChatDestinationOut"];
export type ChatDelivery = components["schemas"]["ChatDeliveryOut"];
export type ChatKind = components["schemas"]["ChatKind"];
export type ChatLink = components["schemas"]["ChatLinkOut"];

/** What a channel can be told, and a person: the week is for a channel, what others assign to them for a person. */
export const CHANNEL_KINDS = ["due_digest", "incident_clock", "weekly_summary"] as const satisfies readonly ChatKind[];
export const PERSON_KINDS = ["due_digest", "incident_clock", "assignment"] as const satisfies readonly ChatKind[];

const list = (orgId: string) => ["chat", orgId];
const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const one = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, destination_id: id } } });

export function useChat(orgId: string) {
  return useQuery({ queryKey: list(orgId), queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/chat", org(orgId))) });
}

function useChange<V, R>(orgId: string, change: (value: V) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: change, onSettled: () => client.invalidateQueries({ queryKey: list(orgId) }) });
}

export const useAuthorizeSlack = (orgId: string) => useMutation({
  mutationFn: () => unwrap(api.POST("/api/v1/orgs/{org_id}/chat/slack/authorize", org(orgId))),
});
export const useChangeKinds = (orgId: string) => useChange(orgId, ({ id, kinds }: { id: string; kinds: ChatKind[] }) =>
  unwrap(api.PUT("/api/v1/orgs/{org_id}/chat/{destination_id}", { ...one(orgId, id), body: { kinds } })));
export const useRemoveChat = (orgId: string) => useChange(orgId, (id: string) => expectOk(api.DELETE("/api/v1/orgs/{org_id}/chat/{destination_id}", one(orgId, id))));
export const useTestChat = (orgId: string) => useChange(orgId, (id: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/chat/{destination_id}/test", one(orgId, id))));

/** The page a platform sends people back to works before an organization is chosen. */
export const useFinishSlack = () => useMutation({
  mutationFn: ({ orgId, code, state }: { orgId: string; code: string; state: string }) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/chat/slack", { ...org(orgId), body: { code, state } })),
});
export const useConnectLink = () => useMutation({
  mutationFn: ({ orgId, link }: { orgId: string; link: string }) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/chat/links", { ...org(orgId), body: { link } })),
});
export function useChatLink(link: string) {
  return useQuery({ queryKey: ["chat-link", link], retry: false, queryFn: () => unwrapRead(api.POST("/api/v1/chat/link", { body: { link } })) });
}

/** The latest messages of one destination, read while its log is open, and again while one waits. */
export function useChatDeliveries(orgId: string, id: string, enabled: boolean) {
  return useQuery({
    queryKey: [...list(orgId), id, "deliveries"], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/chat/{destination_id}/deliveries", one(orgId, id))),
    refetchInterval: (query) => (query.state.data?.some((d) => d.status === "pending") ? 5000 : false),
  });
}
