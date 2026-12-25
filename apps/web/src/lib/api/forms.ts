import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { ApiError, errorCode, unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type OfficialForm = Schemas["OfficialForm"];
export type FormTable = OfficialForm["tables"][number];
export type FormColumn = FormTable["columns"][number];
export type FormOption = OfficialForm["options"][string][number];
export type FormRecord = Schemas["FormRecordOut"];
export type FormRow = Schemas["FormRowOut"];
export type FormFinding = Schemas["FormFindingOut"];
export type FormPackage = Schemas["FormPackageIn"];

const path = (org_id: string, framework_key: string) => ({ org_id, framework_key });

/** The tables, columns and options: catalog content, the same for every organization. */
export function useForm(orgId: string, key: string) {
  return useQuery({
    queryKey: ["form", orgId, key], retry: false, staleTime: Infinity,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form", { params: { path: path(orgId, key) } })),
  });
}

export function useFormRecord(orgId: string, key: string) {
  return useQuery({
    queryKey: ["form-rows", orgId, key], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/rows", { params: { path: path(orgId, key) } })),
  });
}

/** Every write answers with the whole record, because one row changes what others show. */
function useFormMutation<I, O extends FormRecord>(orgId: string, key: string, fn: (input: I) => Promise<O>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (record) => { client.setQueryData<FormRecord>(["form-rows", orgId, key], record); },
    onError: () => client.invalidateQueries({ queryKey: ["form-rows", orgId, key] }),
  });
}

export function useAddFormRow(orgId: string, key: string) {
  return useFormMutation(orgId, key, (body: Schemas["NewFormRowIn"]) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/rows", { params: { path: path(orgId, key) }, body })));
}

export function useUpdateFormRow(orgId: string, key: string, rowId: string) {
  return useFormMutation(orgId, key, (body: Schemas["FormRowChangeIn"]) =>
    unwrap(api.PUT("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/rows/{row_id}", { params: { path: { ...path(orgId, key), row_id: rowId } }, body })));
}

export function useRemoveFormRow(orgId: string, key: string, rowId: string) {
  return useFormMutation(orgId, key, () =>
    unwrap(api.DELETE("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/rows/{row_id}", { params: { path: { ...path(orgId, key), row_id: rowId } } })));
}

export function useBringIn(orgId: string, key: string) {
  return useFormMutation(orgId, key, () =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/bring-in", { params: { path: path(orgId, key) } })));
}

/** The file and the name the authority expects, which the API sets. */
export function useFormPackage(orgId: string, key: string) {
  return useMutation({
    retry: false,
    mutationFn: async (body: FormPackage) => {
      const { data, error, response } = await api.POST("/api/v1/orgs/{org_id}/frameworks/{framework_key}/form/package", { params: { path: path(orgId, key) }, body, parseAs: "blob" });
      if (!response.ok || data === undefined) throw new ApiError(response.status, errorCode(error));
      const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1] ?? "package.zip";
      return { name, content: data as Blob };
    },
  });
}
