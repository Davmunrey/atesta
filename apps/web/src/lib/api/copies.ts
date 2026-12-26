import { useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "./schema";
import { api } from "./client";
import { useMutation } from "./use-mutation";

export type IssuedCopy = components["schemas"]["CopyOut"];
export type CopyContents = components["schemas"]["CopyIn"]["contents"];

const path = (orgId: string, frameworkKey: string) => ({ params: { path: { org_id: orgId, framework_key: frameworkKey } } });
const key = (orgId: string, frameworkKey: string) => ["dossier-copies", orgId, frameworkKey];

/** The copies issued of one framework's dossier (verifiable-dossier spec), and whether more can be issued. */
export function useCopies(orgId: string, frameworkKey: string) {
  return useQuery({ queryKey: key(orgId, frameworkKey), retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier/copies", path(orgId, frameworkKey))) });
}

/** `save` is part of issuing: Grulla keeps no file, so it runs even if the panel closed meanwhile. */
export function useIssueCopy(orgId: string, frameworkKey: string, save: (copy: IssuedCopy) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (contents: CopyContents) => {
      const copy = await unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier/copies", { ...path(orgId, frameworkKey), body: { contents } }));
      save(copy);
      return copy;
    },
    onSuccess: () => { void client.invalidateQueries({ queryKey: key(orgId, frameworkKey) }); },
  });
}

/** Grulla's public keys, to check a copy. No session is needed, and nothing about the file is sent. */
export const copyKeys = async () => (await unwrap(api.GET("/api/v1/dossier-copy-keys"))).keys;
