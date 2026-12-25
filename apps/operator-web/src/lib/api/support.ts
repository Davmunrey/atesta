import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "./schema";
import { api } from "./client";

export type Conversation = components["schemas"]["SupportDetail"];
const KEY = ["support"] as const;

/** Every customer's conversation, those waiting for the team first (operator-portal spec, "Messages"). */
export function useInbox() {
  return useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET("/api/v1/support")) });
}

export function useConversation(id: string) {
  return useQuery({ queryKey: [...KEY, id], queryFn: () => unwrap(api.GET("/api/v1/support/{thread_id}", { params: { path: { thread_id: id } } })) });
}

export function useAnswer(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: string) => unwrap(api.POST("/api/v1/support/{thread_id}/answers", { params: { path: { thread_id: id } }, body: { body } })),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}
