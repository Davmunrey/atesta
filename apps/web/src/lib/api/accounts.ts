import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type AccountSystem = Schemas["AccountSystem"];
export type AccountChange = Schemas["AccountChangeOut"];
export type SystemAccount = Schemas["SystemAccountOut"];
/** Which accounts of a system the list shows; the API's `state`, and none of them for the ones it has now. */
export const SHOWN = ["active", "disabled", "with_roles", "still_active", "gone"] as const;
export type Shown = (typeof SHOWN)[number];
export const PAGE_SIZE = 50;

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const one = (orgId: string, connection: string) => ({ path: { org_id: orgId, connection_id: connection } });
const page = (n: number) => ({ offset: (n - 1) * PAGE_SIZE, limit: PAGE_SIZE });

/** The connected systems and what the last reading of each found (account-reading spec). A scan changes it, so each visit asks again. */
export function useAccountSystems(orgId: string, enabled = true) {
  return useQuery({ queryKey: ["accounts", orgId, "systems"], enabled, staleTime: 0, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/account-systems", inOrg(orgId))) });
}

/** What changed since the reading before: the changes that wait for a person, or the ones already looked at. */
export function useAccountChanges(orgId: string, { number, reviewed = false, connection, enabled = true }: { number: number; reviewed?: boolean; connection?: string; enabled?: boolean }) {
  return useQuery({
    queryKey: ["accounts", orgId, "changes", { number, reviewed, connection }], enabled, staleTime: 0, placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/account-changes", { params: { path: { org_id: orgId }, query: { reviewed, connection_id: connection, ...page(number) } } })),
  });
}

export function useSystemAccounts(orgId: string, connection: string, { q, state, number }: { q: string; state: Shown | ""; number: number }) {
  return useQuery({
    queryKey: ["accounts", orgId, "list", connection, { q, state, number }], retry: false, staleTime: 0, placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/account-systems/{connection_id}/accounts", { params: { ...one(orgId, connection), query: { q, state: state || undefined, ...page(number) } } })),
  });
}

function useAccountMutation<I, O>(orgId: string, mutationFn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => Promise.all(["accounts", "access-reviews", "routines-due", "readiness", "plan", "my-work", "evidence"].map((name) => client.invalidateQueries({ queryKey: [name, orgId] }))) });
}

export function useConfirmChanges(orgId: string) {
  return useAccountMutation(orgId, (body: Schemas["ConfirmIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/account-changes/confirm", { ...inOrg(orgId), body })));
}

export function useReportChange(orgId: string, change: string) {
  return useAccountMutation(orgId, (body: Schemas["UnexpectedIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/account-changes/{change_id}/unexpected", { params: { path: { org_id: orgId, change_id: change } }, body })));
}

export function useReviewFromReading(orgId: string, connection: string) {
  return useAccountMutation(orgId, (body: Schemas["ReadReviewIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/account-systems/{connection_id}/access-review", { params: one(orgId, connection), body })));
}
