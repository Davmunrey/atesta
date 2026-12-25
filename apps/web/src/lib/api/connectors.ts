import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

/** Applications connected with a read-only key (connector-definitions spec, issue 741). The API
 *  serves the steps, the fields and the reads of each one; the console types none of them. */
export type Connector = components["schemas"]["ConnectorSummary"];
export type ConnectorDetail = components["schemas"]["ConnectorDetail"];
type Key = components["schemas"]["KeyIn"];

const DAY_MS = 86_400_000; // the catalogue ships with the API: it changes with a release

export function useConnectors(orgId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["connectors", orgId], enabled, staleTime: DAY_MS,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/connectors", { params: { path: { org_id: orgId } } })),
  });
}

export function useConnector(orgId: string, key: string) {
  return useQuery({
    queryKey: ["connectors", orgId, key], staleTime: DAY_MS,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/connectors/{connector_key}", { params: { path: { org_id: orgId, connector_key: key } } })),
  });
}

/** The last scan of a connection: why a verification did not end in an active one. */
export function useLastScan(orgId: string, connectionId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["connections", orgId, connectionId, "last-scan"], enabled, staleTime: 0, // it ends between two looks
    queryFn: async () => (await unwrap(api.GET("/api/v1/orgs/{org_id}/scans", {
      params: { path: { org_id: orgId }, query: { connection_id: connectionId, limit: 1 } },
    }))).items[0] ?? null,
  });
}

/** Stores a key, for a new connection or in place of the one it had, and asks for its verification.
 *  A verification that cannot start is not a failure of this step: the row offers Verify. The
 *  request is forgotten as soon as it ends, since it carries the key. */
export function useStoreKey(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: async ({ connector, connection, name, ...body }: { connector: string; connection?: string; name?: string } & Key) => {
      const stored = await unwrap(connection === undefined
        ? api.POST("/api/v1/orgs/{org_id}/connectors/{connector_key}/connections", { params: { path: { org_id: orgId, connector_key: connector } }, body: { ...body, ...(name ? { display_name: name } : {}) } })
        : api.PUT("/api/v1/orgs/{org_id}/connections/{connection_id}/key", { params: { path: { org_id: orgId, connection_id: connection } }, body }));
      await api.POST("/api/v1/orgs/{org_id}/connections/{connection_id}/verify", { params: { path: { org_id: orgId, connection_id: stored.id } } }).catch(() => null);
      return stored;
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["connections", orgId] }),
  });
}
