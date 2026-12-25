import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "./use-mutation";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";

type Schemas = components["schemas"];
export type TrustPage = Schemas["TrustPageOut"];
export type TrustPicked = Required<Schemas["TrustPicked"]>;
export type TrustCertificate = Required<Schemas["TrustCertificate"]>;
export type PublicTrustPage = Schemas["PublicTrustPage"];

export const MAX_CERTIFICATES = 20;
const PAGE = "/api/v1/orgs/{org_id}/trust-page";
const org = (orgId: string) => ({ params: { path: { org_id: orgId } } });

export function useTrustPage(orgId: string, enabled = true) {
  return useQuery({ queryKey: ["trust-page", orgId], retry: false, enabled, queryFn: () => unwrap(api.GET(PAGE, org(orgId))) });
}

/** Every change answers with the page as it stands, so what is shown is never the earlier one. */
function useTrustMutation<I>(orgId: string, fn: (input: I) => Promise<TrustPage>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: (page) => { client.setQueryData(["trust-page", orgId], page); } });
}

export function useSaveTrustPage(orgId: string) {
  return useTrustMutation(orgId, (body: TrustPicked & { version: number }) => unwrap(api.PUT(PAGE, { ...org(orgId), body })));
}

export type TrustChange = { kind: "publish"; version: number } | { kind: "withdraw" } | { kind: "address" };

export function useChangeTrustPage(orgId: string) {
  return useTrustMutation(orgId, (change: TrustChange) => change.kind === "publish" ? unwrap(api.POST(`${PAGE}/publish`, { ...org(orgId), body: { version: change.version } }))
    : change.kind === "withdraw" ? unwrap(api.POST(`${PAGE}/withdraw`, org(orgId))) : unwrap(api.POST(`${PAGE}/address`, org(orgId))));
}

/** What anybody with the address reads. */
export function usePublicTrustPage(address: string | null) {
  return useQuery({ queryKey: ["public-trust", address], retry: false, enabled: address !== null,
    queryFn: () => unwrap(api.GET("/api/v1/trust/{address}", { params: { path: { address: address ?? "" } } })) });
}
