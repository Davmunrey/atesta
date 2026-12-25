import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type Asset = Schemas["InventoryAsset"];
export type AssetDetail = Schemas["InventoryAssetDetail"];
export type AssetInventory = Schemas["AssetInventory"];
export type AssetInput = Schemas["InventoryAssetIn"];

const inOrg = (orgId: string) => ({ params: { path: { org_id: orgId } } });
const one = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, asset_id: id } } });

/** The organization's assets (linked-records spec). The analyses add to it, so each visit asks again. */
export function useAssets(orgId: string, enabled = true) {
  return useQuery({ queryKey: ["assets", orgId], staleTime: 0, enabled, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/assets", inOrg(orgId))) });
}

export function useAsset(orgId: string, id: string) {
  return useQuery({ queryKey: ["assets", orgId, id], staleTime: 0, retry: false, queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/assets/{asset_id}", one(orgId, id))) });
}

function useAssetMutation<I, O>(orgId: string, mutationFn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({ mutationFn, onSettled: () => Promise.all(["assets", "record-links", "record-use", "evidence"].map((name) => client.invalidateQueries({ queryKey: [name, orgId] }))) });
}

export function useCreateAsset(orgId: string) {
  return useAssetMutation(orgId, (body: AssetInput) => unwrap(api.POST("/api/v1/orgs/{org_id}/assets", { ...inOrg(orgId), body })));
}

export function useChangeAsset(orgId: string, id: string) {
  return useAssetMutation(orgId, (body: Schemas["InventoryAssetChangeIn"]) => unwrap(api.PUT("/api/v1/orgs/{org_id}/assets/{asset_id}", { ...one(orgId, id), body })));
}

export function useBringInAssets(orgId: string) {
  return useAssetMutation(orgId, () => unwrap(api.POST("/api/v1/orgs/{org_id}/assets/bring-in", inOrg(orgId))));
}

export function useReviewAssets(orgId: string) {
  return useAssetMutation(orgId, (body: Schemas["AssetReviewIn"]) => unwrap(api.POST("/api/v1/orgs/{org_id}/assets/reviews", { ...inOrg(orgId), body })));
}
