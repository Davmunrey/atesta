import { type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { expectOk, unwrap } from "@atesta/ui/api-error";

export type Brand = components["schemas"]["BrandOut"];
export type Write = () => Promise<unknown>;
export type BrandIn = { name: string; contact: string; logo: string | null };

const path = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const key = (orgId: string) => ["brand", orgId];

/** Who prepares the organization's compliance work (consultancy-brand spec); null when nobody is set. */
export function useBrand(orgId: string, enabled = true, options: { meta?: QueryMeta } = {}) {
  return useQuery({ queryKey: key(orgId), retry: false, enabled, staleTime: 300_000, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/brand", path(orgId))) });
}

/** One request per organization: each is written in its own tenant context (ADR-012). */
export function useBrandWrites() {
  const client = useQueryClient();
  return {
    set: async (orgId: string, body: BrandIn) => client.setQueryData(key(orgId), await unwrap(api.PUT("/api/v1/orgs/{org_id}/brand", { ...path(orgId), body }))),
    remove: async (orgId: string) => { await expectOk(api.DELETE("/api/v1/orgs/{org_id}/brand", path(orgId))); client.setQueryData(key(orgId), null); },
  };
}
