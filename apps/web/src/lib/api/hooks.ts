import { type QueryMeta, useQuery, useQueryClient } from "@tanstack/react-query";
import { expectOk, unwrap, unwrapRead } from "@atesta/ui/api-error";
import type { components } from "@/lib/api/schema";
import type { Role } from "@/lib/permissions";
import { api } from "./client";
import { useMutation } from "./use-mutation";

export const ME = ["me"] as const;
const members = (orgId: string) => ["members", orgId] as const;
const invitations = (orgId: string) => ["invitations", orgId] as const;

export function useMeQuery() {
  return useQuery({ queryKey: ME, queryFn: () => unwrap(api.GET("/api/v1/me")), retry: false });
}

/** Which company sign-ins this environment offers (company-sign-in spec); public. */
export function useSignInProviders() {
  return useQuery({ queryKey: ["sign-in-providers"], queryFn: () => unwrap(api.GET("/auth/providers")), retry: false });
}

export function useCreateOrg() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => unwrap(api.POST("/api/v1/orgs", { body: { name } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

/** The signed-in person, once known. */
export function useMyId(): string | null {
  return useQueryClient().getQueryData<components["schemas"]["MeOut"]>(ME)?.id ?? null;
}

/** Auditors never see the people list (rbac spec), so their browser does not ask for it. */
export function useMembers(orgId: string, enabled = true, options: { meta?: QueryMeta } = {}) {
  const me = useQueryClient().getQueryData<components["schemas"]["MeOut"]>(ME);
  const auditor = me?.memberships.find((m) => m.organization_id === orgId)?.role === "auditor";
  return useQuery({
    queryKey: members(orgId), enabled: enabled && !auditor, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/members", { params: { path: { org_id: orgId } } })),
  });
}

export function useOverview(orgId: string, options: { meta?: QueryMeta } = {}) {
  return useQuery({
    queryKey: ["overview", orgId], retry: false, ...options,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/overview", { params: { path: { org_id: orgId } } })),
  });
}

export function useFrameworkDetail(orgId: string, frameworkKey: string) {
  return useQuery({
    queryKey: ["framework", orgId, frameworkKey], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/frameworks/{framework_key}", { params: { path: { org_id: orgId, framework_key: frameworkKey } } })),
  });
}

type ReviewInput = { controlKey: string } & components["schemas"]["ReviewIn"];

/** A review changes the register now and the score once the rescore job runs. */
export function useRecordReview(orgId: string, frameworkKey: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ controlKey, ...body }: ReviewInput) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/controls/{control_key}/reviews", { params: { path: { org_id: orgId, control_key: controlKey } }, body })),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["framework", orgId, frameworkKey] }),
        client.invalidateQueries({ queryKey: ["overview", orgId] }),
      ]),
  });
}

/** Role changes and removals can change the caller's own memberships, so /me refreshes too. */
function useMemberMutation<T>(orgId: string, mutationFn: (input: T) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: members(orgId) }),
        client.invalidateQueries({ queryKey: ME }),
      ]),
  });
}

export function useChangeRole(orgId: string) {
  return useMemberMutation(orgId, ({ userId, role, accessExpiresOn = null }: { userId: string; role: Role; accessExpiresOn?: string | null }) =>
    unwrap(
      api.PATCH("/api/v1/orgs/{org_id}/members/{user_id}", {
        params: { path: { org_id: orgId, user_id: userId } },
        body: { role, access_expires_on: accessExpiresOn },
      }),
    ),
  );
}

export function useRemoveMember(orgId: string) {
  return useMemberMutation(orgId, (userId: string) =>
    expectOk(
      api.DELETE("/api/v1/orgs/{org_id}/members/{user_id}", {
        params: { path: { org_id: orgId, user_id: userId } },
      }),
    ),
  );
}

export type WorkKind = keyof components["schemas"]["MemberWork"];

/** What a person has in their name, by kind, before they leave (issue 715). */
export function useMemberWork(orgId: string, userId: string) {
  return useQuery({
    queryKey: ["member-work", orgId, userId],
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/members/{user_id}/work", { params: { path: { org_id: orgId, user_id: userId } } })),
    gcTime: 0, // work given a moment ago must be counted
  });
}

/** Hand over and remove, in one step. Every list that names an owner changes. */
export function useDeparture(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, handTo }: { userId: string; handTo: Partial<Record<WorkKind, string | null>> }) =>
      expectOk(api.POST("/api/v1/orgs/{org_id}/members/{user_id}/departure", { params: { path: { org_id: orgId, user_id: userId } }, body: { hand_to: handTo } })),
    onSuccess: () => client.invalidateQueries(),
  });
}

export function useInvitations(orgId: string) {
  return useQuery({
    queryKey: invitations(orgId),
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/invitations", { params: { path: { org_id: orgId } } })),
  });
}

export function useCreateInvitation(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; role: Role; access_expires_on?: string | null }) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/invitations", { params: { path: { org_id: orgId } }, body })),
    onSettled: () => client.invalidateQueries({ queryKey: invitations(orgId) }),
  });
}

export function useRevokeInvitation(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: string) =>
      expectOk(
        api.DELETE("/api/v1/orgs/{org_id}/invitations/{invitation_id}", {
          params: { path: { org_id: orgId, invitation_id: invitationId } },
        }),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: invitations(orgId) }),
  });
}

/** What an invitation offers, before accepting it. The token stays in the body (identity-auth spec). */
export function useInvitationPreview(token: string | null | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["invitation-preview"], enabled: enabled && Boolean(token), retry: false, gcTime: 0,
    queryFn: () => unwrapRead(api.POST("/api/v1/invitations/preview", { body: { token: token! } })),
  });
}

export function useAcceptInvitation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => unwrap(api.POST("/api/v1/invitations/accept", { body: { token } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

/** What a link offers, read before signing in (issue 716). */
export function useInvitationLink(token: string | null | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["invitation-link"], enabled: enabled && Boolean(token), retry: false, gcTime: 0,
    queryFn: () => unwrapRead(api.POST("/api/v1/invitations/link", { body: { token: token! } })),
  });
}

/** The open invitations sent to this person's email (issue 716). */
export function useMyInvitations() {
  return useQuery({ queryKey: ["my-invitations"], retry: false, queryFn: () => unwrap(api.GET("/api/v1/me/invitations")) });
}

export function useAcceptMyInvitation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST("/api/v1/me/invitations/{invitation_id}/accept", { params: { path: { invitation_id: id } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

export function useSetName() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => unwrap(api.PATCH("/api/v1/me", { body: { display_name: name } })),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ME }), client.invalidateQueries({ queryKey: ["members"] })]),
  });
}

/** Organization activity from the audit log (insights spec); admins and owners only. */
export function useActivity(orgId: string, days: 30 | 90, enabled = true) {
  return useQuery({
    queryKey: ["activity", orgId, days], retry: false, enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/activity", { params: { path: { org_id: orgId }, query: { days } } })),
  });
}

/** The 14-day trial (operator-portal spec, owner answer 1): ends_at is null once a plan is set. */
export function useTrial(orgId: string, enabled = true) {
  return useQuery({
    queryKey: ["trial", orgId], retry: false, enabled,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/trial", { params: { path: { org_id: orgId } } })),
  });
}

/** Billing details the operator recorded (operator-portal spec): owners only, read-only. */
export function useBillingProfile(orgId: string) {
  return useQuery({
    queryKey: ["billing-profile", orgId], retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/orgs/{org_id}/billing-profile", { params: { path: { org_id: orgId } } })),
  });
}

/** Deletes the person's own account (account-deletion spec). From then on the API refuses it. */
export function useDeleteAccount() {
  return useMutation({
    mutationFn: (confirmEmail: string) => expectOk(api.POST("/api/v1/me/deletion", { body: { confirm_email: confirmEmail } })),
  });
}

/** Closure (organization-closure spec): the erase date reaches every member through /me. */
export function useRequestClosure(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (confirmName: string) =>
      unwrap(api.POST("/api/v1/orgs/{org_id}/closure", { params: { path: { org_id: orgId } }, body: { confirm_name: confirmName } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

/** The language of what employees, auditors and clients read (english-only spec); owner only. */
export function useSetOrganizationLocale(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (locale: "es" | "en") =>
      unwrap(api.PUT("/api/v1/orgs/{org_id}/locale", { params: { path: { org_id: orgId } }, body: { locale } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

/** Lets in only who signs in with Microsoft or Google (company-sign-in spec); owner only. */
export function useCompanyOnly(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (only: boolean) =>
      unwrap(api.PUT("/api/v1/orgs/{org_id}/company-sign-in", { params: { path: { org_id: orgId } }, body: { company_sign_in_only: only } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

/** An owner's pause (customer-experience spec): read-only for everybody until an owner ends it. */
/** Seven more days of trial (customer-experience spec): the answer is the new trial. */
export function useExtendTrial(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/orgs/{org_id}/trial/extension", { params: { path: { org_id: orgId } } })),
    onSuccess: (trial) => client.setQueryData(["trial", orgId], trial),
  });
}

export function usePause(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/orgs/{org_id}/pause", { params: { path: { org_id: orgId } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

export function useEndPause(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => expectOk(api.DELETE("/api/v1/orgs/{org_id}/pause", { params: { path: { org_id: orgId } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

export function useCancelClosure(orgId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => expectOk(api.DELETE("/api/v1/orgs/{org_id}/closure", { params: { path: { org_id: orgId } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}
