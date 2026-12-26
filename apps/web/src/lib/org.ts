import type { components } from "@/lib/api/schema";

type MembershipOut = components["schemas"]["MembershipOut"];
type Defaulted = "organization_locale" | "suspended" | "paused_at" | "company_sign_in_only";
/** The API always sends these; they are optional here so fixtures and older caches stay valid. */
export type Membership = Omit<MembershipOut, Defaulted> & Partial<Pick<MembershipOut, Defaulted>>;

/** The membership named in the URL; null when absent or not one of the user's orgs. */
export function selectOrg(memberships: Membership[], requested: string | null): Membership | null {
  return memberships.find((m) => m.organization_id === requested) ?? null;
}

/** Whether the organization lets in only Microsoft or Google accounts and this one is neither (company-sign-in spec). */
export const shutOut = (org: Membership | null, signIn: string | undefined): boolean =>
  Boolean(org?.company_sign_in_only) && signIn === "email";

/** The organizations this person administers: whose brand (consultancy-brand spec) and tokens (api-integrators spec) they may set. */
export const administered = (memberships: Membership[], signIn?: string): Membership[] =>
  memberships.filter((m) => (m.role === "owner" || m.role === "admin") && !m.suspended && !shutOut(m, signIn));

/** Opens the guided start's questions on the home (guided-start spec). */
export const START_HASH = "#start";
export const orgHome = (orgId: string): string => `/app/org?org=${encodeURIComponent(orgId)}`;

export const orgDossier = (orgId: string, key: string): string =>
  `/app/dossier?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}`;

export const orgFrameworks = (orgId: string): string => `/app/frameworks?org=${encodeURIComponent(orgId)}`;

export const orgFramework = (orgId: string, key: string): string =>
  `/app/framework?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}`;

/** One measure on its own (home-roles spec): what a link to a measure opens. */
export const orgMeasure = (orgId: string, key: string, code: string): string =>
  `${orgFramework(orgId, key)}&measure=${encodeURIComponent(code)}`;

/** The official form of a framework, or one of its tables (official-forms spec). */
export const orgForm = (orgId: string, key: string, table?: string): string =>
  `/app/form?org=${encodeURIComponent(orgId)}&framework=${encodeURIComponent(key)}${table ? `&table=${encodeURIComponent(table)}` : ""}`;

export const orgMembers = (orgId: string): string => `/app/members?org=${encodeURIComponent(orgId)}`;

export const orgInvitations = (orgId: string): string =>
  `/app/invitations?org=${encodeURIComponent(orgId)}`;

export const orgSettings = (orgId: string): string => `/app/settings?org=${encodeURIComponent(orgId)}`;

/** The home with the help panel open where the team is written to. */
export const orgHelp = (orgId: string): string => `${orgHome(orgId)}&help=team`;
export const orgAccessReviews = (orgId: string): string => `/app/access-reviews?org=${encodeURIComponent(orgId)}`;

export const orgAccessReview = (orgId: string, id: string): string =>
  `/app/access-review?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;

/** Who has an account in one connected system; `show` is one of the list's filters. */
export const orgAccounts = (orgId: string, connection: string, show?: string): string =>
  `/app/accounts?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(connection)}${show ? `&state=${encodeURIComponent(show)}` : ""}`;

export const orgPolicies = (orgId: string): string => `/app/policies?org=${encodeURIComponent(orgId)}`;
export const orgPolicy = (orgId: string, id: string): string =>
  `/app/policy?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgTrainingPeople = (orgId: string): string => `/app/training-people?org=${encodeURIComponent(orgId)}`;
export const orgTraining = (orgId: string): string => `/app/training-campaigns?org=${encodeURIComponent(orgId)}`;
export const orgTrainingCampaign = (orgId: string, id: string): string =>
  `/app/training-campaign?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Every register and how it stands (queue spec, part 2). */
export const orgRecords = (orgId: string): string => `/app/records?org=${encodeURIComponent(orgId)}`;
export const orgAssets = (orgId: string): string => `/app/assets?org=${encodeURIComponent(orgId)}`;
export const orgAsset = (orgId: string, id: string): string =>
  `/app/asset?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgAiSystems = (orgId: string): string => `/app/ai-systems?org=${encodeURIComponent(orgId)}`;
export const orgAiSystem = (orgId: string, id: string): string =>
  `/app/ai-system?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgSuppliers = (orgId: string): string => `/app/suppliers?org=${encodeURIComponent(orgId)}`;
export const orgSupplier = (orgId: string, id: string): string =>
  `/app/supplier?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Reads a document and proposes its data (document-reading spec), for a supplier or for a policy. */
export const orgReadDocument = (orgId: string, about: { supplier?: string; policy?: true } = {}): string =>
  `/app/read-document?org=${encodeURIComponent(orgId)}${about.supplier ? `&supplier=${encodeURIComponent(about.supplier)}` : ""}${about.policy ? "&for=policy" : ""}`;
export const orgLawChanges = (orgId: string): string => `/app/law-changes?org=${encodeURIComponent(orgId)}`;
export const orgAudits = (orgId: string): string => `/app/audits?org=${encodeURIComponent(orgId)}`;
export const orgAudit = (orgId: string, id: string): string =>
  `/app/audit?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Objectives, committees and meetings share one page (governance spec). */
export const orgGovernance = (orgId: string): string => `/app/governance?org=${encodeURIComponent(orgId)}`;
export const orgObjective = (orgId: string, id: string): string =>
  `/app/objective?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgMeeting = (orgId: string, id: string): string =>
  `/app/meeting?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgRehearsals = (orgId: string): string => `/app/rehearsals?org=${encodeURIComponent(orgId)}`;
export const orgRehearsal = (orgId: string, id: string): string =>
  `/app/rehearsal?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** The security questionnaires that the organization's own clients send it (client-questionnaires spec). */
export const orgClientQuestionnaires = (orgId: string): string => `/app/client-questionnaires?org=${encodeURIComponent(orgId)}`;
export const orgClientQuestionnaire = (orgId: string, id: string): string =>
  `/app/client-questionnaire?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgContinuity = (orgId: string): string => `/app/continuity?org=${encodeURIComponent(orgId)}`;
export const orgContinuityService = (orgId: string, id: string): string =>
  `/app/continuity-service?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Where a spreadsheet comes in: a framework's self-assessment, or the suppliers without one. */
export const orgImport = (orgId: string, into: { framework?: string; analysis?: string } = {}): string =>
  `/app/import?${new URLSearchParams({ org: orgId, ...into })}`;
export const orgPrivacy = (orgId: string): string => `/app/privacy?org=${encodeURIComponent(orgId)}`;
export const orgPrivacyRegister = (orgId: string): string => `/app/privacy-register?org=${encodeURIComponent(orgId)}`;
/** One processing activity; without an id, the form that records a new one. */
export const orgActivityRecord = (orgId: string, id?: string): string =>
  `/app/processing-activity?org=${encodeURIComponent(orgId)}${id ? `&id=${encodeURIComponent(id)}` : ""}`;
export const orgPrivacyRequest = (orgId: string, id: string): string =>
  `/app/privacy-request?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
export const orgQuestionnaires = (orgId: string): string => `/app/supplier-questionnaires?org=${encodeURIComponent(orgId)}`;
/** The editor: of one questionnaire, or of a new one. */
export const orgQuestionnaire = (orgId: string, id?: string): string =>
  `/app/supplier-questionnaire?org=${encodeURIComponent(orgId)}${id ? `&id=${encodeURIComponent(id)}` : ""}`;
export const orgSupplierAssessment = (orgId: string, id: string): string =>
  `/app/supplier-assessment?org=${encodeURIComponent(orgId)}&id=${encodeURIComponent(id)}`;
/** Evidence asked for by link that is still open (evidence-requests spec). */
export const orgEvidenceRequests = (orgId: string): string => `/app/evidence-requests?org=${encodeURIComponent(orgId)}`;
/** The public trust page: what it shows and whether it is published (trust-page spec). */
export const orgTrust = (orgId: string): string => `/app/trust?org=${encodeURIComponent(orgId)}`;
export const orgIncidents = (orgId: string): string => `/app/incidents?org=${encodeURIComponent(orgId)}`;
export const REPORTS_ID = "employee-reports";
export const orgEmployeeReports = (orgId: string): string => `${orgIncidents(orgId)}#${REPORTS_ID}`;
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

/** The plan, or one task open on it (work-plan spec). */
export const orgPlan = (orgId: string, task?: string): string =>
  `/app/plan?org=${encodeURIComponent(orgId)}${task ? `&task=${encodeURIComponent(task)}` : ""}`;

export const orgAuditQuestions = (orgId: string): string => `/app/audit-questions?org=${encodeURIComponent(orgId)}`;

export const orgActivity = (orgId: string): string => `/app/activity?org=${encodeURIComponent(orgId)}`;

/** Where the home's "Assess the N pending measures" lands: the first pending measure, ready to assess. */
export const ASSESS_HASH = "#assess";

/** Where the home's "measures that do not apply" lands: the block that confirms them in one step. */
export const EXCLUSIONS_HASH = "#exclusions";

/** Where the home's "open measures without an owner" lands: the form that assigns many at once. */
export const ASSIGN_HASH = "#assign";

/** Where the home's "implemented without evidence" lands: the register with that filter on. */
export const EVIDENCE_HASH = "#without-evidence";

/** Followed by a group's prefix: where the home's weakest areas land. */
export const GROUP_HASH = "#group-";
