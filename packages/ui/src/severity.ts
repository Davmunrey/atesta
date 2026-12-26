/**
 * One severity per recorded state (DESIGN.md, severity mapping; console-unification spec). Pages
 * name the state; `Badge` turns it into one icon and one colour, so a state looks the same everywhere.
 */
export type Severity = "clock" | "overdue" | "missing" | "pending" | "done";

export const STATE_SEVERITY = {
  policyUnapproved: "missing", policyReviewOverdue: "overdue", policyCurrent: "done", policyChanges: "pending", policyRetired: "pending",
  reviewOpen: "pending", reviewLate: "overdue", reviewClosed: "done", removalMissing: "missing", removalRecorded: "done", removalContradicted: "overdue",
  // Accounts read from the connected systems (account-reading spec).
  accountActive: "done", accountDisabled: "pending", accountGone: "pending", accountStillActive: "missing", accountUnexpected: "missing", accountsUnread: "missing",
  trainingOpen: "pending", trainingEnded: "overdue", trainingClosed: "done",
  incidentOverdue: "overdue", incidentClosed: "done",
  // Supplier register (supplier-register spec): the review of a supplier, and each of its documents.
  supplierUnreviewed: "missing", supplierReviewOverdue: "overdue", supplierRejected: "missing", supplierCurrent: "done", supplierEnded: "pending",
  supplierDocumentCurrent: "done", supplierDocumentEnding: "missing", supplierDocumentExpired: "overdue", supplierDocumentUpcoming: "pending", supplierDocumentWithdrawn: "pending",
  // The asset inventory (linked-records spec).
  assetUnowned: "missing", assetEnded: "pending",
  // The register of AI systems (ai-systems spec): what the last assessment says, never a verdict of Grulla.
  aiUnassessed: "missing", aiChanged: "missing", aiAssessed: "done", aiStopped: "overdue", aiEnded: "pending", aiUnowned: "missing",
  // Internal audits (internal-audits spec): the audit, and each finding by the kind a person gave it.
  auditPlanned: "pending", auditOverdue: "overdue", auditConcluded: "done", auditCancelled: "pending", auditUnanswered: "missing",
  auditToCheck: "missing", findingClosed: "done", auditStepDone: "done", auditStepLate: "overdue", auditNothingToShow: "missing",
  findingMajor: "overdue", findingMinor: "missing", findingObservation: "pending", findingWithdrawn: "pending",
  // Business continuity (business-continuity spec): the service, and each test by the outcome a person chose.
  continuityUnapproved: "missing", continuityReviewOverdue: "overdue", continuityUntested: "missing", continuityTestOverdue: "overdue", continuityCurrent: "done", continuityEnded: "pending",
  testWorked: "done", testProblems: "missing", testFailed: "overdue", objectiveMet: "done", objectiveMissed: "overdue",
  // Clients' questionnaires (client-questionnaires spec): the questionnaire, and an answer that says more than the records.
  clientQuestionnaireOpen: "pending", clientQuestionnaireLate: "overdue", clientQuestionnaireSent: "done", clientQuestionnaireDropped: "pending", clientAnswerContradicted: "missing",
  // Governance (governance spec): an objective against its target, and a meeting until its minutes are approved.
  objectiveOnTarget: "done", objectiveOffTarget: "missing", objectiveUnmeasured: "pending", objectiveOverdue: "overdue",
  objectiveAchieved: "done", objectiveNotAchieved: "missing", objectiveDropped: "pending",
  meetingPlanned: "pending", meetingUnapproved: "overdue", meetingApproved: "done", meetingCancelled: "pending", decisionWithdrawn: "pending",
  // Privacy registers (privacy-register spec): facts still to record are "missing", never a verdict.
  activityComplete: "done", activityIncomplete: "missing", activityEnded: "pending",
  impactNotScreened: "missing", impactNotNeeded: "done", impactUndecided: "missing", impactDecided: "done", impactConsult: "missing", impactStop: "overdue",
  requestOpen: "pending", requestOverdue: "overdue", requestAnswered: "done", requestAnsweredLate: "overdue",
  processorCovered: "done", processorIncomplete: "missing", processorUncovered: "missing", breachDocumented: "done", breachUndocumented: "missing",
  // Official forms (official-forms spec): a table or a row; what blocks stops the file.
  formBlocked: "overdue", formIncomplete: "missing", formComplete: "done", formEmpty: "pending",
  // Supplier assessments (supplier-assessment spec): a questionnaire sent, and the risk evaluated from it.
  assessmentWaiting: "pending", assessmentLate: "overdue", assessmentAnswered: "missing", assessmentEvaluated: "done", assessmentCancelled: "pending",
  riskLow: "done", riskMedium: "pending", riskHigh: "missing", riskVeryHigh: "overdue",
  clockRunning: "clock", clockOverdue: "overdue", clockMet: "done", clockMetLate: "overdue",
  // Risk analysis (risk-analysis spec): open, accepted until its review, overdue, or replaced.
  riskOpen: "pending", riskAccepted: "done", riskReviewOverdue: "overdue", riskReplaced: "pending", riskUnfinished: "missing",
  // Risk register (risk-register spec): what a risk needs, against the limit management accepts.
  riskUnevaluated: "missing", riskAboveLimit: "overdue", riskAcceptedAbove: "missing", riskNoLimit: "pending", riskWithinLimit: "done", riskClosed: "pending",
  tokenActive: "done", tokenExpired: "overdue", tokenRevoked: "pending",
  webhookActive: "done", webhookFailing: "missing", webhookPaused: "overdue",
  chatActive: "done", chatPaused: "overdue",
  deliveryPending: "pending", deliveryDelivered: "done", deliveryFailed: "overdue", deliveryCancelled: "pending",
  measureOverdue: "overdue",
  actionOpen: "pending", actionOverdue: "overdue", actionDone: "done", actionDropped: "pending",
  // An auditor's question (auditor-questions spec): it waits for an answer, for the auditor, or is over.
  questionWaits: "missing", questionAnswered: "pending", questionResolved: "done",
  // What the auditor concluded about a measure of their sample (issue 816).
  conclusionSufficient: "done", conclusionInsufficient: "missing",
  recordsLate: "overdue", recordsAct: "missing", recordsClear: "done", recordsEmpty: "pending",
  // Evidence file malware scan (evidence-malware-scanning spec).
  fileScanPending: "pending", fileClean: "done", fileBlocked: "overdue", fileNotScanned: "missing", evidenceRenewalLate: "overdue",
  fileDevUnscanned: "pending",
  connectionActive: "done", connectionWaiting: "pending", connectionIncomplete: "missing",
  connectionOverPrivileged: "overdue", connectionRevoked: "overdue",
  // Operator portal (operator-portal spec): an organization's state, its connections' health and
  // whether its billing details are complete.
  orgActive: "done", orgSuspended: "overdue", orgClosing: "missing",
  healthOk: "done", healthAttention: "missing", healthPending: "pending", healthNone: "pending",
  billingComplete: "done", billingMissing: "missing",
  staffEnabled: "done", staffDisabled: "pending",
  erasurePending: "pending", erasureApproved: "missing", erasureCancelled: "pending", erasureExecuted: "done",
} as const satisfies Record<string, Severity>;

export type State = keyof typeof STATE_SEVERITY;
