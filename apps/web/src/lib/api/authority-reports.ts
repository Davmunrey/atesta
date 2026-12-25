import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { ApiError, errorCode, unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type ReportSet = Schemas["ReportSet"];
export type ReportDefinition = ReportSet["reports"][number];
export type ReportField = ReportDefinition["groups"][number]["fields"][number];
export type ReportOffer = Schemas["ReportOffer"];
export type ReportSummary = Schemas["ReportSummary"];
export type AuthorityReport = Schemas["ReportOut"];
export type Answers = AuthorityReport["answers"];

const path = (org_id: string, framework_key: string) => ({ org_id, framework_key });

/** The reports the plan's frameworks ask for, and those already started. */
export function useAuthorityReports(orgId: string) {
  return useQuery({
    queryKey: ["authority-reports", orgId], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/authority-reports", { params: { path: { org_id: orgId } } })),
  });
}

/** The fields, stages and options: catalog content, the same for every organization. */
export function useReportSet(orgId: string, key: string) {
  return useQuery({
    queryKey: ["report-set", orgId, key], retry: false, staleTime: Infinity,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports", { params: { path: path(orgId, key) } })),
  });
}

/** Read once when the page opens and then only replaced by its own saves: a refetch behind an
 *  unsaved form would pair somebody else's version with this person's text. */
export function useAuthorityReport(orgId: string, key: string, id: string) {
  return useQuery({
    queryKey: ["authority-report", orgId, key, id], retry: false,
    gcTime: 0, staleTime: Infinity, refetchOnWindowFocus: false, refetchOnReconnect: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports/records/{report_id}", { params: { path: { ...path(orgId, key), report_id: id } } })),
  });
}

export function useStartReport(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ framework_key, report, incident_id }: { framework_key: string; report: string; incident_id: string | null }) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports/records", { params: { path: path(orgId, framework_key) }, body: { report, incident_id } })),
    // Not awaited: whoever started it goes to the report, and must not wait for the list or lose the way if it fails.
    onSettled: () => { void client.invalidateQueries({ queryKey: ["authority-reports", orgId] }); },
  });
}

export function useSaveReport(orgId: string, key: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AnswersIn"]) =>
      unwrap(api.PUT("/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports/records/{report_id}", { params: { path: { ...path(orgId, key), report_id: id } }, body })),
    onSuccess: (saved) => {
      client.setQueryData<AuthorityReport>(["authority-report", orgId, key, id], saved);
      void client.invalidateQueries({ queryKey: ["authority-reports", orgId] });
    },
  });
}

/** The authority's own file, filled in. The body is the file as the person chose it. */
export function useFillWorkbook(orgId: string, key: string, id: string) {
  return useMutation({
    retry: false,
    mutationFn: async (file: File) => {
      const { data, error, response } = await api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports/records/{report_id}/workbook", {
        params: { path: { ...path(orgId, key), report_id: id } }, parseAs: "blob",
        headers: { "content-type": "application/octet-stream" }, body: file as unknown as string, bodySerializer: (body) => body,
      });
      if (!response.ok || data === undefined) throw new ApiError(response.status, errorCode(error));
      return data as Blob;
    },
  });
}
