import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { expectOk, unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

export type ApiToken = components["schemas"]["TokenOut"];
export type CreatedToken = components["schemas"]["CreatedToken"];
export type Scope = components["schemas"]["TokenIn"]["scopes"][number];

/** Scopes grouped as the create form shows them (api-keys-v2 spec); reads never imply writes. */
export const SCOPES = {
  read: ["compliance:read", "evidence:read", "incidents:read", "routines:read", "reports:read", "scans:read", "activity:read"],
  write: ["evidence:write", "assessment:propose", "routines:write"],
} as const satisfies Record<string, readonly Scope[]>;
export const RATE_LIMITS = [10, 30, 60, 120, 300, 600] as const;

const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });

/** API tokens (evidence-ingestion-api spec); admins only. */
export function useApiTokens(orgId: string, enabled = true) {
  return useQuery({ queryKey: ["api-tokens", orgId], enabled, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/api-tokens", org(orgId))) });
}

export function useCreateApiToken(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["TokenIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/api-tokens", { ...org(orgId), body })),
    onSettled: () => client.invalidateQueries({ queryKey: ["api-tokens", orgId] }),
  });
}

/** One token in one of several clients, each in its own tenant context (api-integrators spec, part D). */
export function useCreateClientToken() {
  const client = useQueryClient();
  return async (orgId: string, body: components["schemas"]["TokenIn"]) => {
    try { return await unwrap(api.POST("/api/v1/orgs/{org_id}/api-tokens", { ...org(orgId), body })); }
    finally { void client.invalidateQueries({ queryKey: ["api-tokens", orgId] }); }
  };
}

/** The AI agents Grulla approved for sign-in (mcp-oauth spec); empty while that is off. */
export function useAgentClients(orgId: string) {
  return useQuery({ queryKey: ["agent-clients", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/agent-clients", org(orgId))) });
}

/** The person signed in authorizes one agent; the grant joins the token list. */
export function useCreateAgentGrant(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["GrantIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/agent-grants", { ...org(orgId), body })),
    onSettled: () => client.invalidateQueries({ queryKey: ["api-tokens", orgId] }),
  });
}

/** A key's usage log, fetched only when an admin opens it. */
export function useApiTokenUsage(orgId: string, tokenId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["api-token-usage", orgId, tokenId], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/api-tokens/{token_id}/usage", { params: { path: { org_id: orgId, token_id: tokenId } } })),
  });
}

export function useRevokeApiToken(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (tokenId: string) =>
      expectOk(api.DELETE("/api/v1/orgs/{org_id}/api-tokens/{token_id}", { params: { path: { org_id: orgId, token_id: tokenId } } })),
    onSettled: () => client.invalidateQueries({ queryKey: ["api-tokens", orgId] }),
  });
}

/** A ready-to-run example for the token just created; the control key is a real common control. */
export function curlExample(origin: string, token: string): string {
  return [
    `curl -X POST ${origin}/api/v1/ingest/evidence \\`,
    `  -H "Authorization: Bearer ${token}" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '{"control": "ctl.continuity_restore", "title": "Restore test", "statement": "The nightly restore finished without errors.", "source": "github-actions", "external_id": "run-1"}'`,
  ].join("\n");
}
