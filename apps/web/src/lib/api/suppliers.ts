import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@/lib/api/schema";
import { api } from "./client";
import { unwrap } from "@atesta/ui/api-error";
import { useMutation } from "./use-mutation";

type Schemas = components["schemas"];
export type SupplierSummary = Schemas["SupplierSummary"];
export type Supplier = Schemas["SupplierOut"];
export type SupplierInput = Schemas["SupplierIn"];
export type SupplierDocument = Schemas["SupplierDocumentOut"];
export type SupplierDocumentInput = Schemas["SupplierDocumentIn"];
export type SupplierReviewInput = Schemas["SupplierReviewIn"];

export const CRITICALITIES = ["low", "important", "critical"] as const satisfies readonly SupplierSummary["criticality"][];
export const OUTCOMES = ["acceptable", "with_measures", "not_acceptable"] as const satisfies readonly SupplierReviewInput["outcome"][];
export const TERMS = ["service_levels", "responsibilities", "security_requirements", "incident_notice", "audit_right",
  "subcontracting", "vulnerabilities", "continuity", "exit"] as const satisfies readonly SupplierDocument["terms"][number][];

export function useSuppliers(orgId: string) {
  return useQuery({ queryKey: ["suppliers", orgId], queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/suppliers", { params: { path: { org_id: orgId } } })) });
}

export function useSupplier(orgId: string, supplierId: string) {
  return useQuery({
    queryKey: ["suppliers", orgId, supplierId], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/suppliers/{supplier_id}", { params: { path: { org_id: orgId, supplier_id: supplierId } } })),
  });
}

function useSupplierMutation<I>(orgId: string, fn: (input: I) => Promise<Supplier>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: ["suppliers", orgId] }),
      client.invalidateQueries({ queryKey: ["routines-due", orgId] }),
    ]),
  });
}

export function useCreateSupplier(orgId: string) {
  return useSupplierMutation(orgId, (body: SupplierInput) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers", { params: { path: { org_id: orgId } }, body })));
}

export function useUpdateSupplier(orgId: string, supplierId: string) {
  return useSupplierMutation(orgId, (body: SupplierInput) =>
    unwrap(api.PUT("/api/v1/orgs/{org_id}/suppliers/{supplier_id}", { params: { path: { org_id: orgId, supplier_id: supplierId } }, body })));
}

export function useAddSupplierDocument(orgId: string, supplierId: string) {
  return useSupplierMutation(orgId, (body: SupplierDocumentInput) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers/{supplier_id}/documents", { params: { path: { org_id: orgId, supplier_id: supplierId } }, body })));
}

export function useWithdrawSupplierDocument(orgId: string, supplierId: string) {
  return useSupplierMutation(orgId, (documentId: string) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers/{supplier_id}/documents/{document_id}/withdraw",
      { params: { path: { org_id: orgId, supplier_id: supplierId, document_id: documentId } } })));
}

export function useReviewSupplier(orgId: string, supplierId: string) {
  return useSupplierMutation(orgId, (body: SupplierReviewInput) =>
    unwrap(api.POST("/api/v1/orgs/{org_id}/suppliers/{supplier_id}/reviews", { params: { path: { org_id: orgId, supplier_id: supplierId } }, body })));
}
