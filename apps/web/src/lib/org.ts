import type { components } from "@/lib/api/schema";

type MembershipOut = components["schemas"]["MembershipOut"];
type Defaulted = "organization_locale" | "suspended";
/** The API always sends these; they are optional here so fixtures and older caches stay valid. */
export type Membership = Omit<MembershipOut, Defaulted> & Partial<Pick<MembershipOut, Defaulted>>;

/** The membership named in the URL; null when absent or not one of the user's orgs. */
export function selectOrg(memberships: Membership[], requested: string | null): Membership | null {
  return memberships.find((m) => m.organization_id === requested) ?? null;
}

export const orgHome = (orgId: string): string => `/app/org?org=${encodeURIComponent(orgId)}`;

export const orgDossier = (orgId: string, key: string): string =>
  `/app/dossier?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}`;

export const orgFrameworks = (orgId: string): string => `/app/frameworks?org=${encodeURIComponent(orgId)}`;

export const orgFramework = (orgId: string, key: string): string =>
  `/app/framework?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}`;

/** The official form of a framework, or one of its tables (official-forms spec). */
export const orgForm = (orgId: string, key: string, table?: string): string =>
  `/app/form?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}${table ? `&table=${encodeURIComponent(table)}` : ""}`;

export const orgMembers = (orgId: string): string => `/app/members?org=${encodeURIComponent(orgId)}`;

export const orgInvitations = (orgId: string): string =>
  `/app/invitations?org=${encodeURIComponent(orgId)}`;

export const orgSettings = (orgId: string): string => `/app/settings?org=${encodeURIComponent(orgId)}`;

export const orgAccessReviews = (orgId: string): string => `/app/access-reviews?org=${encodeURIComponent(orgId)}`;

export const orgAccessReview = (orgId: string, id: string): string =>
  `/app/access-review?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;

export const orgPolicies = (orgId: string): string => `/app/policies?org=${encodeURIComponent(orgId)}`;
export const orgPolicy = (orgId: string, id: string): string =>
  `/app/policy?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgTraining = (orgId: string): string => `/app/training-campaigns?org=${encodeURIComponent(orgId)}`;
export const orgTrainingCampaign = (orgId: string, id: string): string =>
  `/app/training-campaign?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgSuppliers = (orgId: string): string => `/app/suppliers?org=${encodeURIComponent(orgId)}`;
export const orgSupplier = (orgId: string, id: string): string =>
  `/app/supplier?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgAudits = (orgId: string): string => `/app/audits?org=${encodeURIComponent(orgId)}`;
export const orgAudit = (orgId: string, id: string): string =>
  `/app/audit?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgContinuity = (orgId: string): string => `/app/continuity?org=${encodeURIComponent(orgId)}`;
export const orgContinuityService = (orgId: string, id: string): string =>
  `/app/continuity-service?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Where a spreadsheet comes in: a framework's self-assessment, or the suppliers without one. */
export const orgImport = (orgId: string, framework?: string): string =>
  `/app/import?org=${encodeURIComponent(orgId)}${framework ? `&framework=${encodeURIComponent(framework)}` : ""}`;
export const orgQuestionnaires = (orgId: string): string => `/app/supplier-questionnaires?org=${encodeURIComponent(orgId)}`;
/** The editor: of one questionnaire, or of a new one. */
export const orgQuestionnaire = (orgId: string, id?: string): string =>
  `/app/supplier-questionnaire?org=${encodeURIComponent(orgId)}${id ? `&id=${encodeURIComponent(id)}` : ""}`;
export const orgSupplierAssessment = (orgId: string, id: string): string =>
  `/app/supplier-assessment?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgIncidents = (orgId: string): string => `/app/incidents?org=${encodeURIComponent(orgId)}`;
export const orgIncident = (orgId: string, id: string): string =>
  `/app/incident?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;

export const orgRisks = (orgId: string): string => `/app/risks?org=${encodeURIComponent(orgId)}`;
export const orgRisk = (orgId: string, id: string): string => `/app/risk?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgRiskAnalyses = (orgId: string): string => `/app/risk-analyses?org=${encodeURIComponent(orgId)}`;
export const orgRiskAnalysis = (orgId: string, id: string): string =>
  `/app/risk-analysis?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** A report for an authority (incident-reports spec). */
export const orgAuthorityReport = (orgId: string, key: string, id: string): string =>
  `/app/authority-report?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}&id=${encodeURIComponent(id)}`;

export const orgNotifications = (orgId: string): string => `/app/notifications?org=${encodeURIComponent(orgId)}`;
export const orgConnections = (orgId: string): string => `/app/connections?org=${encodeURIComponent(orgId)}`;
export const orgIntegrations = (orgId: string): string => `/app/integrations?org=${encodeURIComponent(orgId)}`;

export const orgReport = (orgId: string): string => `/app/report?org=${encodeURIComponent(orgId)}`;

export const orgMyWork = (orgId: string): string => `/app/my-work?org=${encodeURIComponent(orgId)}`;

export const orgActivity = (orgId: string): string => `/app/activity?org=${encodeURIComponent(orgId)}`;

/** Where the home's "Evaluar las N medidas pendientes" lands: the first pending measure, ready to assess. */
export const ASSESS_HASH = "#assess";

/** Where the home's "medidas abiertas sin responsable" lands: the form that assigns many at once. */
export const ASSIGN_HASH = "#assign";
