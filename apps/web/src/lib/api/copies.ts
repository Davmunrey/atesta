import { useQuery, useQueryClient } from "@tanstack/react-query";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "./schema";
import { api } from "./client";
import type { Months } from "./dossier";
import { useMutation } from "./use-mutation";

export type IssuedCopy = components["schemas"]["CopyOut"];
export type CopyContents = components["schemas"]["CopyIn"]["contents"];

const path = (orgId: string, frameworkKey: string) => ({ params: { path: { org_id: orgId, framework_key: frameworkKey } } });
const key = (orgId: string, frameworkKey: string) => ["dossier-copies", orgId, frameworkKey];

/** The copies issued of one framework's dossier (verifiable-dossier spec), and whether more can be issued. A package
 *  downloads outside the page, so its caller gives the newest copy there was and the list is read until another comes. */
export function useCopies(orgId: string, frameworkKey: string, before: string | null) {
  return useQuery({ queryKey: key(orgId, frameworkKey), retry: false,
    refetchInterval: ({ state }) => before !== null && newest(state.data) === before ? 3000 : false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier/copies", path(orgId, frameworkKey))) });
}

/** The fingerprint of the newest copy, or an empty text. */
export const newest = (found: components["schemas"]["CopiesOut"] | undefined) => found?.copies[0]?.sha256 ?? "";

/** A complete copy with its documents, in one ZIP (auditor-package spec): the browser downloads it by itself. */
export const packagePath = (orgId: string, frameworkKey: string, months: Months) =>
  `/api/v1/orgs/${encodeURIComponent(orgId)}/frameworks/${encodeURIComponent(frameworkKey)}/dossier/package?months=${months}`;

/** `save` is part of issuing: Grulla keeps no file, so it runs even if the panel closed meanwhile. */
export function useIssueCopy(orgId: string, frameworkKey: string, months: Months, save: (copy: IssuedCopy) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (contents: CopyContents) => {
      const copy = await unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/dossier/copies", { ...path(orgId, frameworkKey), body: { contents, months } }));
      save(copy);
      return copy;
    },
    onSuccess: () => { void client.invalidateQueries({ queryKey: key(orgId, frameworkKey) }); },
  });
}

/** Grulla's public keys, to check a copy. No session is needed, and nothing about the file is sent. */
export const copyKeys = async () => (await unwrap(api.GET("/api/v1/dossier-copy-keys"))).keys;
