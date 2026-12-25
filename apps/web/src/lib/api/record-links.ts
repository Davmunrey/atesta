import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type RecordLinks = Schemas["RecordLinks"];
export type LinkedRecord = Schemas["LinkedRecord"];
export type LinkedKind = LinkedRecord["kind"];
export type StoppedService = Schemas["StoppedService"];

/** What a record names, what names it and which services would stop (linked-records spec). Any of the records may have changed, so each visit asks again. */
export function useRecordLinks(orgId: string, kind: LinkedKind, id: string) {
  return useQuery({
    queryKey: ["record-links", orgId, kind, id], staleTime: 0,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/record-links/{kind}/{record_id}", { params: { path: { org_id: orgId, kind, record_id: id } } })),
  });
}

/** Adds a link from this record or takes it away. */
export function useSetRecordLink(orgId: string, kind: LinkedKind, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ to, linked }: { to: Pick<LinkedRecord, "kind" | "id">; linked: boolean }) => unwrap(api.POST("/api/v1/orgs/{org_id}/record-links", {
      params: { path: { org_id: orgId } }, body: { from_kind: kind, from_id: id, to_kind: to.kind, to_id: to.id, linked },
    })),
    onSettled: () => client.invalidateQueries({ queryKey: ["record-links", orgId] }),
  });
}
