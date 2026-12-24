import { useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type ImportPreview = Schemas["ImportPreview"];
export type ImportRow = Schemas["ImportRow"];
export type ImportField = Schemas["ImportFieldOut"];
export type ImportResult = Schemas["ImportResult"];

/** Where the rows go (spreadsheet-import spec): a framework's self-assessment, the suppliers or
 *  the assets of a risk analysis. */
export type ImportTarget = { kind: "register"; framework: string } | { kind: "suppliers" } | { kind: "assets"; analysis: string };

/** What the person chose. Absent, the API recognises it. */
export type ImportOptions = {
  sheet?: string; header_row?: number; columns?: Record<string, number>;
  values?: Record<string, Record<string, string>>; defaults?: Record<string, string>;
};

/** The API's limits, said before a file is chosen. The API decides. */
export const MAX_IMPORT_BYTES = 5 * 1024 * 1024;
export const MAX_IMPORT_ROWS = 2000;

/** The file travels with the preview and again with the confirmation: the API keeps no copy. */
function multipart(file: File, options: object) {
  return {
    body: { file: file as unknown as string },
    bodySerializer: () => {
      const form = new FormData();
      form.set("options", JSON.stringify(options));
      form.set("file", file, file.name);
      return form;
    },
  };
}

export function usePreviewImport(orgId: string, target: ImportTarget, lang: string) {
  return useMutation({
    retry: false,
    mutationFn: ({ file, options }: { file: File; options: ImportOptions }): Promise<ImportPreview> => {
      const sent = multipart(file, { ...options, lang });
      return target.kind === "register"
        ? unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/import/preview", { params: { path: { org_id: orgId, framework_key: target.framework } }, ...sent }))
        : target.kind === "assets"
          ? unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets/import/preview", { params: { path: { org_id: orgId, analysis_id: target.analysis } }, ...sent }))
          : unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers/import/preview", { params: { path: { org_id: orgId } }, ...sent }));
    },
  });
}

export function useApplyImport(orgId: string, target: ImportTarget, lang: string) {
  const client = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: ({ file, options }: { file: File; options: ImportOptions & { fingerprint: string; rows: number[] } }): Promise<ImportResult> => {
      const sent = multipart(file, { ...options, lang });
      return target.kind === "register"
        ? unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/import/apply", { params: { path: { org_id: orgId, framework_key: target.framework } }, ...sent }))
        : target.kind === "assets"
          ? unwrap(api.POST("/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets/import/apply", { params: { path: { org_id: orgId, analysis_id: target.analysis } }, ...sent }))
          : unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers/import/apply", { params: { path: { org_id: orgId } }, ...sent }));
    },
    onSuccess: () => client.invalidateQueries(), // the home, the register and what falls due all read these rows
  });
}

/** A same-origin link; the session cookie authenticates it. */
export function importTemplateUrl(orgId: string, target: ImportTarget, lang: string): string {
  const org = `/api/v1/orgs/${encodeURIComponent(orgId)}`;
  const base = target.kind === "register" ? `${org}/frameworks/${encodeURIComponent(target.framework)}` : target.kind === "assets" ? `${org}/risk-analyses/${encodeURIComponent(target.analysis)}/assets` : `${org}/suppliers`;
  return `${base}/import/template.xlsx?lang=${encodeURIComponent(lang)}`;
}
