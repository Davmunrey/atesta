"""Table classes from ADR-012. Adding a table means adding it here (the schema linter checks)."""

from collections import Counter

TENANT_ROOT = "organizations"
MIGRATIONS = "alembic_version"
TENANT = frozenset(
    {
        "audit_events",
        "memberships",
        "invitations",
        "score_snapshots",
        "evidence",
        "evidence_controls",
        "evidence_statements",
        "evidence_file_scans",
        "evidence_renewals",
        "connections",
        "scans",
        "scan_check_results",
        "findings",
        "control_reviews",
        "framework_scopes",
        "requirement_assessments",
        "assessment_reviews",
        "requirement_assignments",
        "corrective_actions",
        "corrective_action_updates",
        "record_owners",
        "record_links",
        "assets",
        "asset_versions",
        "asset_reviews",
        "ai_systems",
        "ai_system_versions",
        "ai_system_assessments",
        "framework_goals",
        "audit_samples",
        "audit_questions",
        "audit_question_messages",
        "start_answers",
        "organization_brands",
        "access_reviews",
        "account_readings",
        "system_accounts",
        "account_changes",
        "access_review_entries",
        "access_review_decisions",
        "access_removals",
        "policies",
        "policy_approvals",
        "policy_texts",
        "policy_retirements",
        "training_campaigns",
        "training_people",
        "training_recipients",
        "training_attempts",
        "employee_report_links",
        "employee_reports",
        "employee_report_decisions",
        "training_acknowledgements",
        "incidents",
        "incident_updates",
        "suppliers",
        "supplier_versions",
        "supplier_documents",
        "supplier_reviews",
        "law_change_reviews",
        "internal_audits",
        "internal_audit_versions",
        "internal_audit_findings",
        "internal_audit_reports",
        "internal_audit_followups",
        "audit_rehearsals",
        "audit_rehearsal_questions",
        "client_questionnaires",
        "client_questions",
        "client_answers",
        "ai_settings",
        "ai_requests",
        "continuity_services",
        "continuity_service_versions",
        "continuity_approvals",
        "continuity_tests",
        "control_regressions",
        "risk_analyses",
        "risk_asset_revisions",
        "risk_threat_revisions",
        "risks",
        "risk_versions",
        "risk_evaluations",
        "risk_appetites",
        "objectives",
        "objective_versions",
        "objective_measurements",
        "committees",
        "committee_versions",
        "meetings",
        "meeting_versions",
        "meeting_approvals",
        "meeting_decisions",
        "privacy_profiles",
        "processing_activities",
        "processing_activity_versions",
        "privacy_reviews",
        "impact_screenings",
        "impact_assessments",
        "impact_decisions",
        "privacy_requests",
        "privacy_request_updates",
        "incident_breaches",
        "supplier_processing",
        "form_rows",
        "form_row_versions",
        "authority_reports",
        "authority_report_versions",
        "supplier_questionnaires",
        "supplier_questionnaire_versions",
        "supplier_assessments",
        "supplier_responses",
        "supplier_evaluations",
        "supplier_followups",
        "supplier_followup_updates",
        "api_tokens",
        "api_ingestions",
        "api_token_usage",
        "assessment_proposals",
        "notification_preferences",
        "notification_deliveries",
        "webhook_endpoints",  # ADR-012 amendment 13
        "webhook_deliveries",  # ADR-012 amendment 13
        "chat_destinations",  # ADR-012 amendment 14
        "chat_deliveries",  # ADR-012 amendment 14
        "chat_acknowledgements",  # ADR-012 amendment 14
        "evidence_requests",  # ADR-012 amendment 18
        "evidence_request_answers",  # ADR-012 amendment 18
        "trust_pages",  # ADR-012 amendment 18
        "support_threads",
        "support_messages",
        "subscriptions",  # billing: read-only for atesta_app, set by the operator
        "billing_profiles",  # billing: read-only for atesta_app, set by the operator
    }
)
APPEND_ONLY = frozenset(
    {
        "audit_events",
        "chat_acknowledgements",
        "support_threads",
        "support_messages",
        "score_snapshots",
        "evidence",
        "evidence_controls",
        "evidence_statements",
        "evidence_file_scans",
        "evidence_renewals",
        "scan_check_results",
        "findings",
        "control_reviews",
        "framework_scopes",
        "requirement_assessments",
        "assessment_reviews",
        "requirement_assignments",
        "corrective_actions",
        "corrective_action_updates",
        "record_owners",
        "record_links",
        "assets",
        "asset_versions",
        "asset_reviews",
        "ai_systems",
        "ai_system_versions",
        "ai_system_assessments",
        "framework_goals",
        "audit_samples",
        "audit_questions",
        "audit_question_messages",
        "start_answers",
        "organization_brands",
        "access_review_entries",
        "access_review_decisions",
        "access_removals",
        "account_readings",
        "policies",
        "policy_approvals",
        "policy_texts",
        "policy_retirements",
        "training_attempts",
        "employee_reports",
        "employee_report_decisions",
        "training_acknowledgements",
        "incidents",
        "incident_updates",
        "suppliers",
        "supplier_versions",
        "supplier_reviews",
        "law_change_reviews",
        "internal_audits",
        "internal_audit_versions",
        "internal_audit_reports",
        "internal_audit_followups",
        "audit_rehearsals",
        "client_answers",
        "ai_settings",
        "continuity_services",
        "continuity_service_versions",
        "continuity_approvals",
        "continuity_tests",
        "risk_asset_revisions",
        "risk_threat_revisions",
        "risks",
        "risk_versions",
        "risk_evaluations",
        "risk_appetites",
        "objectives",
        "objective_versions",
        "objective_measurements",
        "committees",
        "committee_versions",
        "meetings",
        "meeting_versions",
        "meeting_approvals",
        "privacy_profiles",
        "processing_activities",
        "processing_activity_versions",
        "privacy_reviews",
        "impact_screenings",
        "impact_assessments",
        "impact_decisions",
        "privacy_requests",
        "privacy_request_updates",
        "incident_breaches",
        "supplier_processing",
        "form_rows",
        "form_row_versions",
        "authority_reports",
        "authority_report_versions",
        "supplier_questionnaires",
        "supplier_questionnaire_versions",
        "supplier_responses",
        "supplier_evaluations",
        "supplier_followups",
        "supplier_followup_updates",
        "evidence_request_answers",
        "api_ingestions",
    }
)
# ADR-012 amendment 9: insert-only until a row reaches this age in days, then atesta_app may
# delete it. A restrictive DELETE policy named `retention` holds the limit in the database.
RETENTION_DAYS = {"api_token_usage": 90}
# ADR-012, account-reading spec: rows that change while they are current and that atesta_app may
# delete only 24 months after the account was last seen. The same policy name holds the limit.
AGED_OUT = frozenset({"system_accounts", "account_changes"})
GLOBAL_IDENTITY = frozenset({"users"})
# ADR-012 amendments 3 and 8: no RLS, no organization_id foreign key, no privilege for
# atesta_app. Receipts are written only by the erasure command, as atesta_owner; the other three
# by the operator service as atesta_operator. All outlive the organization they record.
OPERATOR_OWN = frozenset({"operator_staff", "operator_audit_events", "erasure_requests"})
# erasure_certificates holds the addresses of an erased organization's owners until their
# certificate is sent: only atesta_owner, the erasure command, has any privilege on it (#719).
OPERATOR = frozenset({"erasure_receipts", "erasure_certificates"}) | OPERATOR_OWN
OPERATOR_APPEND_ONLY = frozenset({"erasure_receipts", "operator_audit_events"})
# ADR-012 amendment 8: the closed list of columns atesta_operator may read, through column grants.
# Every other table and column gives it nothing. Changing it needs that amendment and both
# snapshots changed in the same reviewed pull request.
OPERATOR_READ: dict[str, frozenset[str]] = {
    name: frozenset(columns.split())
    for name, columns in {
        "organizations": "id name created_at trial_ends_at trial_extended_at"
        " closure_requested_at"
        " closure_origin suspended_at suspension_reason",
        "subscriptions": "organization_id plan addons note updated_at",
        "billing_profiles": "organization_id legal_name tax_id address_line1 address_line2"
        " postal_code city region country contact_email updated_at",
        "memberships": "organization_id role",
        "invitations": "organization_id expires_at accepted_at revoked_at",
        "connections": "organization_id provider status",
        "scans": "organization_id status queued_at finished_at",
        "api_tokens": "organization_id expires_at revoked_at",
        "api_token_usage": "organization_id at",
        "audit_events": "organization_id action occurred_at",
        "erasure_receipts": "id organization_id closure_requested_at erased_at row_counts",
        # ADR-017 amendment 1: what customers write to the team, and never who wrote it.
        "support_threads": "id organization_id page error_code opened_at",
        "support_messages": "id organization_id thread_id turn body written_at",
        "service_incidents": "id part severity started_at",
        "service_incident_updates": "id incident_id state body written_at",
    }.items()
}
# ADR-012 amendment 12: the service notice outbox. No RLS, ids and a kind only: atesta_operator
# inserts (no read), and the worker, as atesta_app, reads it and marks rows sent.
OUTBOX = frozenset({"service_notices"})
# ADR-012 amendment 17: how the service is, public and about no customer. No RLS. atesta_app only
# reads; atesta_operator reads and adds.
SERVICE_STATUS = frozenset({"service_incidents", "service_incident_updates"})
CATALOG = frozenset(
    {"frameworks", "requirements", "controls", "checks", "control_checks", "mappings"}
)
# Procrastinate 3.10.0 (ADR-012 amendment 2): no organization_id, no RLS, job arguments are ids.
QUEUE = frozenset(
    {
        "procrastinate_jobs",
        "procrastinate_events",
        "procrastinate_periodic_defers",
        "procrastinate_workers",
    }
)


def class_sets(extra_tenant: frozenset[str] = frozenset()) -> dict[str, frozenset[str]]:
    return {
        "root": frozenset({TENANT_ROOT}),
        "migrations": frozenset({MIGRATIONS}),
        "tenant": TENANT | extra_tenant,
        "identity": GLOBAL_IDENTITY,
        "catalog": CATALOG,
        "queue": QUEUE,
        "operator": OPERATOR,
        "outbox": OUTBOX,
        "service_status": SERVICE_STATUS,
    }


def duplicated(extra_tenant: frozenset[str] = frozenset()) -> list[str]:
    """Tables registered in more than one class: each must be in exactly one."""
    counts = Counter(name for names in class_sets(extra_tenant).values() for name in names)
    return sorted(name for name, count in counts.items() if count > 1)


def table_classes(extra_tenant: frozenset[str] = frozenset()) -> dict[str, str]:
    return {name: c for c, names in class_sets(extra_tenant).items() for name in names}
