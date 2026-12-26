import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "@/lib/api/schema";
import { FOR_FRAME } from "@/lib/late-answers";
import { api } from "./client";
import { useMutation } from "./use-mutation";
import { SUPPORT_READ_KEY } from "@/lib/storage-keys";

export type SupportThread = components["schemas"]["SupportThreadOut"];
type NewMessage = components["schemas"]["SupportMessageIn"];

const PATH = "/api/v1/orgs/{org_id}/support";
const key = (orgId: string | null) => ["support", orgId] as const;

/** A person's conversations with the Atesta team (customer-experience spec, issue 718). */
export function useSupport(orgId: string | null, options?: typeof FOR_FRAME) {
  return useQuery({
    queryKey: key(orgId), retry: false, enabled: orgId !== null, staleTime: 60_000, ...options,
    queryFn: () => unwrap(api.GET(PATH, { params: { path: { org_id: orgId! } } })),
  });
}

function useSupportMutation<T>(orgId: string, mutationFn: (input: T) => Promise<SupportThread>) {
  const client = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => client.invalidateQueries({ queryKey: key(orgId) }) });
}

export function useOpenSupport(orgId: string) {
  return useSupportMutation(orgId, (body: NewMessage) => unwrap(api.POST(PATH, { params: { path: { org_id: orgId } }, body })));
}

/** Write again in a conversation, or mark it as solved with null. */
export function useSupportTurn(orgId: string, threadId: string) {
  const params = { path: { org_id: orgId, thread_id: threadId } };
  return useSupportMutation(orgId, (body: string | null) => body === null
    ? unwrap(api.POST(`${PATH}/{thread_id}/solution`, { params }))
    : unwrap(api.POST(`${PATH}/{thread_id}/messages`, { params, body: { body } })));
}

// The answer this browser has shown in each conversation, so the mark on the button goes once it is read.
const READ = (orgId: string) => SUPPORT_READ_KEY + orgId;
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
function stored(orgId: string): string {
  try { return window.localStorage.getItem(READ(orgId)) ?? ""; } catch { return ""; }
}

const seenIn = (raw: string): Record<string, string> => { try { return JSON.parse(raw || "{}") as Record<string, string>; } catch { return {}; } };
const answeredAt = (thread: SupportThread) => thread.status === "answered" ? thread.messages.at(-1)!.written_at : "";

/** The person's own conversations with an answer they have not opened here, and how to say it was opened. */
export function useUnread(orgId: string | null, me: string | null) {
  const threads = useSupport(orgId, FOR_FRAME).data?.threads ?? [];
  const raw = useSyncExternalStore(subscribe, () => orgId ? stored(orgId) : "", () => "");
  const read = useCallback((thread: SupportThread) => {
    const at = answeredAt(thread);
    const seen = orgId ? seenIn(stored(orgId)) : {};
    if (!orgId || !at || seen[thread.id] === at) return;
    try { window.localStorage.setItem(READ(orgId), JSON.stringify({ ...seen, [thread.id]: at })); } catch { /* private window: the mark stays */ }
    listeners.forEach((l) => l());
  }, [orgId]);
  const seen = seenIn(raw);
  return { unread: threads.filter((t) => t.opened_by === me && answeredAt(t) > (seen[t.id] ?? "")), read };
}
