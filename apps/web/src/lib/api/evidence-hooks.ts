import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "./schema";
import { api } from "./client";
import { ApiError, unwrap, errorCode } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";
import { renewalKeys } from "./by-hand";

export const EVIDENCE_PAGE_SIZE = 20;
const path = "/api/v1/orgs/{org_id}/controls/{control_key}/evidence";

export function useControlEvidence(orgId: string, controlKey: string, offset: number, enabled = true) {
  return useQuery({
    queryKey: ["evidence", orgId, controlKey, offset], retry: false, enabled,
    queryFn: () => unwrap(api.GET(path, { params: {
      path: { org_id: orgId, control_key: controlKey }, query: { offset, limit: EVIDENCE_PAGE_SIZE },
    } })),
  });
}

/** The control's list, the home, and each measure that no longer lacks evidence. */
export function evidenceAdded(client: QueryClient, orgId: string, controlKey: string) {
  return Promise.all([["evidence", orgId, controlKey], ["overview", orgId], ["register", orgId], ["readiness", orgId]].map((queryKey) => client.invalidateQueries({ queryKey })));
}

export function useRecordEvidence(orgId: string, controlKey: string) {
  const client = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: (body: components["schemas"]["StatementIn"]) => unwrap(api.POST(path, {
      params: { path: { org_id: orgId, control_key: controlKey } }, body,
    })),
    onSuccess: () => evidenceAdded(client, orgId, controlKey),
  });
}

type FileUpload = { submissionId: string; title: string; file: File; guide?: string };

/** Multipart to the API on this origin: the browser never writes to the store (evidence-file-uploads spec). */
export function useUploadEvidenceFile(orgId: string, controlKey: string) {
  const client = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: ({ submissionId, title, file, guide }: FileUpload) => unwrap(api.POST(`${path}/files`, {
      params: { path: { org_id: orgId, control_key: controlKey } },
      body: { submission_id: submissionId, title, file: file as unknown as string, ...(guide ? { guide } : {}) },
      bodySerializer: () => {
        const form = new FormData();
        form.set("submission_id", submissionId);
        form.set("title", title);
        if (guide) form.set("guide", guide);
        form.set("file", file, file.name);
        return form;
      },
    })),
    onSuccess: (_, { guide }) => Promise.all([evidenceAdded(client, orgId, controlKey), ...(guide ? renewalKeys(orgId) : []).map((queryKey) => client.invalidateQueries({ queryKey }))]),
  });
}

/** The verified bytes, or the API's refusal: an integrity failure is an error, never an empty file. */
export function useDownloadEvidenceFile(orgId: string) {
  return useMutation({
    retry: false,
    mutationFn: async (evidenceId: string) => {
      const { data, error, response } = await api.GET("/api/v1/orgs/{org_id}/evidence/{evidence_id}/file", {
        params: { path: { org_id: orgId, evidence_id: evidenceId } }, parseAs: "blob",
      });
      if (!response.ok || data === undefined) throw new ApiError(response.status, errorCode(error));
      return data as Blob;
    },
  });
}
