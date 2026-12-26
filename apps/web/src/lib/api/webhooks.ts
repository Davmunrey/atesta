import { useQuery, useQueryClient } from "@tanstack/react-query";
import { expectOk, unwrap } from "@atesta/ui/api-error";
import { api } from "./client";
import type { components } from "./schema";
import { useMutation } from "./use-mutation";

export type Webhook = components["schemas"]["WebhookOut"];
export type WebhookDelivery = components["schemas"]["DeliveryOut"];
export type WebhookEvent = components["schemas"]["EventType"];

/** Every notice Grulla can send, grouped as the form shows it (api-integrators spec, part B). */
export const WEBHOOK_EVENTS = {
  incidents: ["incident.created", "incident.updated", "incident.closed"],
  compliance: ["measure.assessed", "measure.assigned", "proposal.created", "proposal.decided", "control.reviewed", "corrective_action.created", "corrective_action.closed"],
  evidence: ["evidence.recorded", "evidence.malware_found"],
  routines: ["policy.approved", "access_review.created", "access_review.closed", "training.created", "training.closed"],
  scans: ["scan.finished", "scan.failed", "connection.problem"],
} as const satisfies Record<string, readonly WebhookEvent[]>;
export type EventGroup = keyof typeof WEBHOOK_EVENTS;
export const EVENT_GROUPS = Object.keys(WEBHOOK_EVENTS) as EventGroup[];

/** A message key cannot hold a dot. */
export const eventKey = <E extends string>(event: E) => event.replaceAll(".", "_") as E extends `${infer A}.${infer B}` ? `${A}_${B}` : E;

const list = (orgId: string) => ["webhooks", orgId];
const one = (orgId: string, id: string) => ({ params: { path: { org_id: orgId, webhook_id: id } } });

export function useWebhooks(orgId: string) {
  return useQuery({ queryKey: list(orgId), queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/webhooks", { params: { path: { org_id: orgId } } })) });
}

function useChange<V, R>(orgId: string, change: (value: V) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: change, onSettled: () => client.invalidateQueries({ queryKey: list(orgId) }) });
}

export const useCreateWebhook = (orgId: string) => useChange(orgId, (body: components["schemas"]["WebhookIn"]) =>
  unwrap(api.POST("/api/v1/orgs/{org_id}/webhooks", { params: { path: { org_id: orgId } }, body })));
export const useRotateSecret = (orgId: string) => useChange(orgId, (id: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/webhooks/{webhook_id}/secret", one(orgId, id))));
export const useResumeWebhook = (orgId: string) => useChange(orgId, (id: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/webhooks/{webhook_id}/resume", one(orgId, id))));
export const useRemoveWebhook = (orgId: string) => useChange(orgId, (id: string) => expectOk(api.DELETE("/api/v1/orgs/{org_id}/webhooks/{webhook_id}", one(orgId, id))));
export const useTestWebhook = (orgId: string) => useChange(orgId, (id: string) => unwrap(api.POST("/api/v1/orgs/{org_id}/webhooks/{webhook_id}/test", one(orgId, id))));
export const useResendDelivery = (orgId: string, id: string) => useChange(orgId, (delivery: string) =>
  unwrap(api.POST("/api/v1/orgs/{org_id}/webhooks/{webhook_id}/deliveries/{delivery_id}/resend", { params: { path: { org_id: orgId, webhook_id: id, delivery_id: delivery } } })));

/** The latest notices of one address, fetched while its log is open. A first attempt takes
 *  seconds, so the log is read again while one is about to happen. */
export function useDeliveries(orgId: string, id: string, enabled: boolean) {
  return useQuery({
    queryKey: [...list(orgId), id, "deliveries"], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/webhooks/{webhook_id}/deliveries", one(orgId, id))),
    refetchInterval: (query) => (query.state.data?.some((d) => d.status === "pending" && d.attempts === 0) ? 5000 : false),
  });
}
