import { useMutation } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@atesta/ui/api-error";
import { api } from "./client";

type Schemas = components["schemas"];
export type DocumentReading = Schemas["DocumentReadingOut"];
export type Finding = Schemas["Finding"];
export type Candidate = Schemas["Candidate"];
export type DocumentKind = NonNullable<DocumentReading["kind"]>;

/** The API's limit, said before a file is chosen. The API decides. */
export const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;

/** The file travels once and the API keeps no copy (document-reading spec). */
export function useReadDocument(orgId: string) {
  return useMutation({
    retry: false,
    mutationFn: ({ file, kind }: { file: File; kind?: DocumentKind }): Promise<DocumentReading> =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/document-readings", {
        params: { path: { org_id: orgId } },
        body: { file: file as unknown as string, kind },
        bodySerializer: () => {
          const form = new FormData();
          if (kind) form.set("kind", kind);
          form.set("file", file, file.name);
          return form;
        },
      })),
  });
}
