"""Tenant isolation under RLS (tenant-data-layer spec, test plan)."""

import uuid

import pytest
from atesta_api.platform.context import TenantContext
from atesta_api.platform.tenancy import set_tenant_context
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .conftest import ORG_A, ORG_B

SETTINGS = (
    "app.subject",
    "app.user_id",
    "app.organization_id",
    "app.invitation_token_sha256",
    "app.training_token_sha256",
    "app.assessment_token_sha256",
    "app.api_token_sha256",
    "app.evidence_request_token_sha256",
    "app.trust_address",
)


def rls_tables(session: Session) -> list[str]:
    rows = session.execute(
        text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity"
        )
    )
    return sorted(r[0] for r in rows)


def count(session: Session, table: str) -> int:
    assert table.isidentifier()
    return int(session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())  # noqa: S608  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text - fixed table names, no user input


def test_context_sees_only_its_tenant(db_rollback: Session) -> None:
    set_tenant_context(db_rollback, TenantContext(organization_id=ORG_A))
    assert db_rollback.execute(text("SELECT v FROM probe")).scalars().all() == ["a"]
    assert db_rollback.execute(text("SELECT id FROM organizations")).scalars().all() == [ORG_A]


def test_insert_for_other_tenant_fails_with_check(db_rollback: Session) -> None:
    set_tenant_context(db_rollback, TenantContext(organization_id=ORG_A))
    with pytest.raises(DBAPIError, match="row-level security"):
        db_rollback.execute(
            text("INSERT INTO probe VALUES (:i, :o, 'x')"), {"i": uuid.uuid4(), "o": ORG_B}
        )


def test_update_delete_of_other_tenant_touch_nothing(db_rollback: Session) -> None:
    set_tenant_context(db_rollback, TenantContext(organization_id=ORG_A))
    upd = db_rollback.execute(
        text("UPDATE probe SET v = 'z' WHERE organization_id = :o"), {"o": ORG_B}
    )
    dele = db_rollback.execute(text("DELETE FROM probe WHERE organization_id = :o"), {"o": ORG_B})
    assert (upd.rowcount, dele.rowcount) == (0, 0)  # type: ignore[attr-defined]


def test_truncate_is_denied(db_rollback: Session) -> None:
    set_tenant_context(db_rollback, TenantContext(organization_id=ORG_A))
    with pytest.raises(DBAPIError, match="permission denied"):
        db_rollback.execute(text("TRUNCATE probe"))


def test_composite_fk_rejects_other_tenant_parent_like_random_id(
    db_rollback: Session, probe: dict[uuid.UUID, uuid.UUID]
) -> None:
    set_tenant_context(db_rollback, TenantContext(organization_id=ORG_A))
    errors = []
    for parent in (uuid.uuid4(), probe[ORG_B]):
        with pytest.raises(DBAPIError) as exc, db_rollback.begin_nested():
            db_rollback.execute(
                text("INSERT INTO probe_child VALUES (:o, :p)"), {"o": ORG_A, "p": parent}
            )
        errors.append(str(exc.value.orig).splitlines()[0])
    assert errors[0] == errors[1]
    assert "foreign key" in errors[0]
    db_rollback.execute(
        text("INSERT INTO probe_child VALUES (:o, :p)"), {"o": ORG_A, "p": probe[ORG_A]}
    )


SEED = """
INSERT INTO frameworks (key, name, version, jurisdiction, source, license_notes, status)
  VALUES ('fw_rls', 'R', '1', 'EU', 'src', 't', 'released');
INSERT INTO controls (key, title_es, title_en, description_es, description_en)
  VALUES ('ctl.rls', 't', 't', 'd', 'd');
"""
PER_ORG = """
INSERT INTO users (id, cognito_sub, email, email_verified) VALUES (:u, :sub, :email, true);
INSERT INTO memberships VALUES (:o, :u, 'owner');
INSERT INTO invitations (id, organization_id, email, role, token_sha256, invited_by, expires_at)
  VALUES (gen_random_uuid(), :o, 'x@example.com', 'member', :tok, :u, now() + interval '1 day');
INSERT INTO audit_events (id, organization_id, action, target_type, target_id)
  VALUES (gen_random_uuid(), :o, 'rls.seed', 'probe', 'x');
INSERT INTO evidence (id, organization_id, kind, title, source_type, created_by, collected_at)
  VALUES (:e, :o, 'attestation', 't', 'user', :u, now());
INSERT INTO evidence_controls VALUES (:e, 'ctl.rls', :o);
INSERT INTO evidence_statements (organization_id, evidence_id, submission_id,
  payload_hash, statement)
  VALUES (:o, :e, gen_random_uuid(), repeat('a', 64), 'Synthetic statement');
WITH d AS (INSERT INTO evidence (id, organization_id, kind, title, storage_key, sha256,
  media_type, size_bytes, source_type, created_by, collected_at)
  VALUES (gen_random_uuid(), :o, 'document', 't', :o || '/evidence/f/a.pdf', repeat('b', 64),
  'application/pdf', 1, 'upload', :u, now()) RETURNING id)
INSERT INTO evidence_file_scans (organization_id, evidence_id, status)
  SELECT :o, id, 'threats_found' FROM d;
INSERT INTO evidence_renewals (id, organization_id, service, document, recorded_by)
  VALUES (gen_random_uuid(), :o, 'vendor', 'people', :u);
INSERT INTO score_snapshots (id, organization_id, framework_key, framework_version,
  catalog_version, scan_id, passed, failed, manual, not_applicable, requirement_results)
  VALUES (gen_random_uuid(), :o, 'fw_rls', '1', 'r1', gen_random_uuid(), 0, 0, 0, 0, '{}');
INSERT INTO connections (id, organization_id, provider, status, display_name, created_by)
  VALUES (gen_random_uuid(), :o, 'm365', 'pending_setup', 'rls', :u);
INSERT INTO scans (id, organization_id, connection_id, provider, trigger, status, engine,
  engine_version) VALUES (:s, :o, gen_random_uuid(), 'm365', 'user', 'queued', 'prowler', '5.52.0');
WITH r AS (INSERT INTO account_readings (id, organization_id, connection_id, scan_id, read_at,
  total) VALUES (gen_random_uuid(), :o, gen_random_uuid(), :s, now(), 1)
  RETURNING id, connection_id),
a AS (INSERT INTO system_accounts (id, organization_id, connection_id, external_id, name, email,
  roles, first_seen_at, last_seen_at) SELECT gen_random_uuid(), :o, connection_id, '1', 'n', '',
  '{}', now(), now() FROM r RETURNING id)
INSERT INTO account_changes (id, organization_id, connection_id, account_id, reading_id, kind,
  roles, detected_at) SELECT gen_random_uuid(), :o, r.connection_id, a.id, r.id, 'joined', '{}',
  now() FROM r, a;
INSERT INTO scan_check_results (organization_id, scan_id, engine, check_id, status, reason)
  VALUES (:o, :s, 'prowler', 'entra_rls', 'not_evaluated', 'no_findings');
INSERT INTO findings (id, organization_id, scan_id, engine, check_id, status, severity, service,
  resource_type, resource_uid, resource_name, region, message) VALUES (gen_random_uuid(), :o, :s,
  'prowler', 'entra_rls', 'fail', 'high', 'entra', 'User', 'u-1', 'n', 'global', 'm');
INSERT INTO control_regressions (id, organization_id, control_key, scan_id)
  VALUES (gen_random_uuid(), :o, 'rls', :s);
INSERT INTO control_reviews (id, organization_id, control_key, status, rationale, valid_until,
  reviewed_by) VALUES (gen_random_uuid(), :o, 'ctl.rls', 'pass', 'r', current_date + 1, :u);
INSERT INTO framework_scopes (id, organization_id, framework_key, axis_values, decided_by)
  VALUES (gen_random_uuid(), :o, 'fw_rls', '{}', :u);
INSERT INTO requirement_assessments (id, organization_id, framework_key, requirement_code,
  applicability, implementation, regularly_reviewed, recorded_by) VALUES (gen_random_uuid(), :o,
  'fw_rls', 'r1', 'applies', 'implemented', true, :u);
INSERT INTO assessment_reviews (id, organization_id, framework_key, reviewer_name, reviewer_role,
  reviewed_on, conclusions, recorded_by) VALUES (gen_random_uuid(), :o, 'fw_rls', 'n', 'r',
  current_date, 'c', :u);
INSERT INTO framework_goals (id, organization_id, framework_key, followed, set_by)
  VALUES (gen_random_uuid(), :o, 'fw_rls', true, :u);
INSERT INTO start_answers (id, organization_id, question, options, answered_by)
  VALUES (gen_random_uuid(), :o, 'q', '{a}', :u);
INSERT INTO organization_brands (id, organization_id, name, contact, set_by)
  VALUES (gen_random_uuid(), :o, 'Consultora', '', :u);
INSERT INTO requirement_assignments (id, organization_id, framework_key, requirement_code,
  owner_user_id, assigned_by) VALUES (gen_random_uuid(), :o, 'fw_rls', 'r1', :u, :u);
WITH a AS (INSERT INTO corrective_actions (id, organization_id, framework_key, title, created_by)
  VALUES (gen_random_uuid(), :o, 'fw_rls', 't', :u) RETURNING id)
INSERT INTO corrective_action_updates (id, organization_id, action_id, status, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'open', :u FROM a;
INSERT INTO record_owners (id, organization_id, record_kind, record_id, set_by)
  VALUES (gen_random_uuid(), :o, 'policy', gen_random_uuid(), :u);
INSERT INTO audit_samples (id, organization_id, framework_key, title, reason, drawn, population,
  created_by) VALUES (gen_random_uuid(), :o, 'fw_rls', 't', 'r', false, '[]', :u);
WITH q AS (INSERT INTO audit_questions (id, organization_id, framework_key, requirement_code,
  asked_by) VALUES (gen_random_uuid(), :o, 'fw_rls', 'r1', :u) RETURNING id)
INSERT INTO audit_question_messages (id, organization_id, question_id, turn, body, written_by)
  SELECT gen_random_uuid(), :o, id, 'question', 'b', :u FROM q;
WITH s AS (INSERT INTO support_threads (id, organization_id, opened_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id)
INSERT INTO support_messages (id, organization_id, thread_id, turn, body, written_by)
  SELECT gen_random_uuid(), :o, id, 'question', 'b', :u FROM s;
WITH r AS (INSERT INTO access_reviews (id, organization_id, title, system, created_by)
  VALUES (gen_random_uuid(), :o, 't', 's', :u) RETURNING id),
e AS (INSERT INTO access_review_entries (id, organization_id, review_id, account)
  SELECT gen_random_uuid(), :o, id, 'a' FROM r RETURNING id)
INSERT INTO access_review_decisions (id, organization_id, entry_id, decision, decided_by)
  SELECT gen_random_uuid(), :o, id, 'keep', :u FROM e;
INSERT INTO access_removals (id, organization_id, entry_id, outcome, done_on, note, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'removed', current_date, 'n', :u FROM access_review_entries
  WHERE organization_id = :o;
WITH p AS (INSERT INTO policies (id, organization_id, title, location_url, review_months,
  created_by)
  VALUES (gen_random_uuid(), :o, 't', 'https://example.com/p', 12, :u) RETURNING id)
INSERT INTO policy_approvals (id, organization_id, policy_id, version, approver_name, approved_on,
  recorded_by) SELECT gen_random_uuid(), :o, id, '1', 'n', current_date, :u FROM p;
INSERT INTO policy_texts (id, organization_id, policy_id, number, body, sha256, written_by)
  SELECT gen_random_uuid(), :o, id, 1, 'b', repeat('a', 64), :u FROM policies
  WHERE organization_id = :o;
INSERT INTO policy_retirements (organization_id, policy_id, reason, retired_by)
  SELECT :o, id, 'r', :u FROM policies WHERE organization_id = :o;
WITH c AS (INSERT INTO training_campaigns (id, organization_id, title, material_url, closes_on,
  token_sha256, created_by)
  VALUES (gen_random_uuid(), :o, 't', 'https://example.com/t', current_date, :tok, :u)
  RETURNING id)
INSERT INTO training_acknowledgements (id, organization_id, campaign_id, full_name, email)
  SELECT gen_random_uuid(), :o, id, 'n', 'n@example.com' FROM c;
WITH p AS (INSERT INTO training_people (id, organization_id, full_name, email, added_by)
  VALUES (gen_random_uuid(), :o, 'n', 'n@example.com', :u) RETURNING id)
INSERT INTO training_recipients (id, organization_id, campaign_id, person_id)
  SELECT gen_random_uuid(), :o, c.id, p.id FROM training_campaigns c, p
  WHERE c.organization_id = :o;
INSERT INTO training_attempts
  (id, organization_id, campaign_id, email, correct, total, passed, own_link)
  SELECT gen_random_uuid(), :o, id, 'n@example.com', 1, 4, false, false FROM training_campaigns
  WHERE organization_id = :o;
WITH l AS (INSERT INTO employee_report_links (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id)
INSERT INTO employee_reports (id, organization_id, link_id, what, noticed_at)
  SELECT gen_random_uuid(), :o, id, 'w', now() FROM l;
INSERT INTO employee_report_decisions (organization_id, report_id, note, decided_by)
  SELECT :o, id, 'n', :u FROM employee_reports WHERE organization_id = :o;
WITH i AS (INSERT INTO incidents (id, organization_id, title, aware_at, significant,
  personal_data, created_by) VALUES (gen_random_uuid(), :o, 't', now(), true, false, :u)
  RETURNING id)
INSERT INTO incident_updates (id, organization_id, incident_id, kind, note, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'note', 'n', :u FROM i;
WITH s AS (INSERT INTO suppliers (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO supplier_versions (id, organization_id, supplier_id, name, service, criticality,
  cloud, personal_data, review_months, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 's', 'low', false, false, 12, :u FROM s),
d AS (INSERT INTO supplier_documents (id, organization_id, supplier_id, kind, title, starts_on,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'contract', 't', current_date, :u FROM s)
INSERT INTO supplier_reviews (id, organization_id, supplier_id, reviewed_on, outcome, impact,
  recorded_by) SELECT gen_random_uuid(), :o, id, current_date, 'acceptable', 'i', :u FROM s;
INSERT INTO law_change_reviews (id, organization_id, change_id, outcome, recorded_by)
  VALUES (gen_random_uuid(), :o, gen_random_uuid(), 'no_action', :u);
WITH a AS (INSERT INTO internal_audits (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO internal_audit_versions (id, organization_id, audit_id, title, scope, criteria,
  planned_on, recorded_by)
  SELECT gen_random_uuid(), :o, id, 't', 's', 'c', current_date, :u FROM a),
f AS (INSERT INTO internal_audit_findings (id, organization_id, audit_id, kind, title, detail,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'minor', 't', 'd', :u FROM a RETURNING id),
w AS (INSERT INTO internal_audit_followups (id, organization_id, finding_id, kind, note,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'cause', 'n', :u FROM f)
INSERT INTO internal_audit_reports (id, organization_id, audit_id, finished_on, auditor,
  independence, conclusion, recorded_by)
  SELECT gen_random_uuid(), :o, id, current_date, 'a', 'i', 'c', :u FROM a;
WITH r AS (INSERT INTO audit_rehearsals (id, organization_id, framework_key, framework_version,
  seed, sample, started_by)
  VALUES (gen_random_uuid(), :o, 'f', '1', gen_random_uuid(), '[]', :u) RETURNING id)
INSERT INTO audit_rehearsal_questions (id, organization_id, rehearsal_id, position, kind, detail)
  SELECT gen_random_uuid(), :o, id, 0, 'unanswered', '{}' FROM r;
WITH c AS (INSERT INTO client_questionnaires (id, organization_id, client, title, lang, created_by)
  VALUES (gen_random_uuid(), :o, 'c', 't', 'es', :u) RETURNING id),
q AS (INSERT INTO client_questions (id, organization_id, questionnaire_id, position, text)
  SELECT gen_random_uuid(), :o, id, 0, 'q' FROM c RETURNING id)
INSERT INTO client_answers (id, organization_id, question_id, value, answered_by)
  SELECT gen_random_uuid(), :o, id, 'yes', :u FROM q;
INSERT INTO ai_settings (id, organization_id, enabled, provider, set_by)
  VALUES (gen_random_uuid(), :o, true, 'p', :u);
INSERT INTO ai_requests (id, organization_id, purpose, target_id, prompt_version, model,
  passage_keys, state, cost_micros, requested_by)
  VALUES (gen_random_uuid(), :o, 'policy', gen_random_uuid(), 'v', 'm', '{}', 'started', 1, :u);
WITH s AS (INSERT INTO continuity_services (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO continuity_service_versions (id, organization_id, service_id, name, purpose,
  impact_4h, impact_1d, impact_3d, impact_1w, tolerated_minutes, rto_minutes, rpo_minutes, leader,
  plan, review_months, test_months, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 'p', 'low', 'low', 'low', 'low', 60, 60, 60, 'l', 'p',
  12, 12, :u FROM s RETURNING id, service_id),
a AS (INSERT INTO continuity_approvals (id, organization_id, service_id, version_id,
  approver_name, approved_on, recorded_by)
  SELECT gen_random_uuid(), :o, service_id, id, 'a', current_date, :u FROM v)
INSERT INTO continuity_tests (id, organization_id, service_id, version_id, tested_on, kind,
  scenario, outcome, recorded_by)
  SELECT gen_random_uuid(), :o, service_id, id, current_date, 'desk', 's', 'worked', :u FROM v;
INSERT INTO supplier_processing (id, organization_id, supplier_id, role, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'processor', :u FROM suppliers WHERE organization_id = :o;
INSERT INTO incident_breaches (id, organization_id, incident_id, role, nature, facts, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'controller', '{integrity}', 'f', :u FROM incidents
  WHERE organization_id = :o;
INSERT INTO privacy_profiles (id, organization_id, controller, contact, review_months, recorded_by)
  VALUES (gen_random_uuid(), :o, 'n', 'c', 12, :u);
INSERT INTO privacy_reviews (id, organization_id, reviewed_on, recorded_by)
  VALUES (gen_random_uuid(), :o, current_date, :u);
WITH a AS (INSERT INTO processing_activities (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO processing_activity_versions (id, organization_id, activity_id, name, role,
  purpose, people, data, legal_basis, special_data, criminal_data, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 'controller', 'p', 'p', 'd', 'b', false, false, :u FROM a),
s AS (INSERT INTO impact_screenings (id, organization_id, activity_id, needed, reasoning,
  recorded_by) SELECT gen_random_uuid(), :o, id, true, 'r', :u FROM a),
t AS (INSERT INTO impact_assessments (id, organization_id, activity_id, description, necessity,
  risks, recorded_by) SELECT gen_random_uuid(), :o, id, 'd', 'n', '[{}]', :u FROM a RETURNING id)
INSERT INTO impact_decisions (id, organization_id, assessment_id, outcome, reasoning, decided_on,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'proceed', 'r', current_date, :u FROM t;
WITH r AS (INSERT INTO privacy_requests (id, organization_id, reference, "right", received_on,
  due_on, recorded_by)
  VALUES (gen_random_uuid(), :o, 'r', 'access', current_date, current_date, :u) RETURNING id)
INSERT INTO privacy_request_updates (id, organization_id, request_id, kind, happened_on, note,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'note', current_date, 'n', :u FROM r;
WITH f AS (INSERT INTO form_rows (id, organization_id, framework_key, table_code, created_by)
  VALUES (gen_random_uuid(), :o, 'f', 't', :u) RETURNING id)
INSERT INTO form_row_versions (id, organization_id, row_id, cells, recorded_by)
  SELECT gen_random_uuid(), :o, id, '{}', :u FROM f;
WITH r AS (INSERT INTO authority_reports (id, organization_id, framework_key, report_code,
  created_by) VALUES (gen_random_uuid(), :o, 'f', 'r', :u) RETURNING id)
INSERT INTO authority_report_versions (id, organization_id, report_id, number, answers, recorded_by)
  SELECT gen_random_uuid(), :o, id, 1, '{}', :u FROM r;
WITH q AS (INSERT INTO supplier_questionnaires (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO supplier_questionnaire_versions (id, organization_id, questionnaire_id, title,
  questions, retired, recorded_by) SELECT gen_random_uuid(), :o, id, 't', '[{}]', false, :u FROM q
  RETURNING id),
s AS (SELECT id FROM suppliers WHERE organization_id = :o LIMIT 1),
a AS (INSERT INTO supplier_assessments (id, organization_id, supplier_id, version_id,
  token_sha256, answer_by, created_by)
  SELECT gen_random_uuid(), :o, s.id, v.id, :tok, current_date, :u FROM s, v RETURNING id),
r AS (INSERT INTO supplier_responses (id, organization_id, assessment_id, full_name, email,
  answers) SELECT gen_random_uuid(), :o, id, 'n', 'n@example.com', '[]' FROM a),
w AS (SELECT id FROM supplier_reviews WHERE organization_id = :o LIMIT 1),
e AS (INSERT INTO supplier_evaluations (id, organization_id, assessment_id, review_id,
  corrections, method_version, criticality, personal_data, exposure, gap_percent, gap_level,
  raised_by_essential, score, level, contributions, recorded_by)
  SELECT gen_random_uuid(), :o, a.id, w.id, '[]', 1, 'low', false, 1, 0, 1, false, 1, 'low', '[]',
  :u FROM a, w),
f AS (INSERT INTO supplier_followups (id, organization_id, supplier_id, title, created_by)
  SELECT gen_random_uuid(), :o, id, 't', :u FROM s RETURNING id)
INSERT INTO supplier_followup_updates (id, organization_id, followup_id, status, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'open', :u FROM f;
WITH k AS (INSERT INTO api_tokens (id, organization_id, name, prefix, token_sha256, created_by,
  expires_at)
  VALUES (gen_random_uuid(), :o, 'n', 'atesta_xxxxx', :tok, :u, now() + interval '1 day')
  RETURNING id),
v AS (INSERT INTO evidence (id, organization_id, kind, title, source_type, source_id, created_by,
  collected_at) SELECT gen_random_uuid(), :o, 'attestation', 't', 'api', id, :u, now() FROM k
  RETURNING id, (SELECT id FROM k) AS token_id)
INSERT INTO api_ingestions (id, organization_id, token_id, evidence_id, source)
  SELECT gen_random_uuid(), :o, token_id, id, 'ci' FROM v;
INSERT INTO assessment_proposals (id, organization_id, framework_key, requirement_code,
  applicability, implementation, regularly_reviewed, rationale, token_id, proposed_by)
  SELECT gen_random_uuid(), :o, 'f', 'c', 'applies', 'implemented', true, 'r', id, :u
  FROM api_tokens WHERE organization_id = :o;
INSERT INTO api_token_usage (id, organization_id, token_id, method, route)
  SELECT gen_random_uuid(), :o, id, 'GET', '/api/v1/key' FROM api_tokens WHERE organization_id = :o;
INSERT INTO subscriptions (organization_id, plan) VALUES (:o, 'under_20');
INSERT INTO billing_profiles (organization_id, legal_name) VALUES (:o, 'Legal');
INSERT INTO notification_preferences (organization_id, user_id, kind, enabled)
  VALUES (:o, :u, 'weekly_summary', false);
INSERT INTO notification_deliveries (id, organization_id, user_id, kind, dedupe_key)
  VALUES (gen_random_uuid(), :o, :u, 'due_digest', 'rls');
WITH w AS (INSERT INTO webhook_endpoints (id, organization_id, url, description, events,
  created_by) VALUES (gen_random_uuid(), :o, 'https://rls.example.com/', 'd', '{scan.failed}', :u)
  RETURNING id)
INSERT INTO webhook_deliveries (id, organization_id, endpoint_id, event_id, event_type,
  object_type, object_id, occurred_at) SELECT gen_random_uuid(), :o, id, gen_random_uuid(),
  'scan.failed', 'scan', 'x', now() FROM w;
WITH a AS (INSERT INTO risk_analyses (id, organization_id, title, method, created_by)
  VALUES (gen_random_uuid(), :o, 't', 'm', :u) RETURNING id),
x AS (INSERT INTO risk_asset_revisions (id, organization_id, analysis_id, asset_id, revision, name,
  asset_type, values, depends_on, recorded_by)
  SELECT gen_random_uuid(), :o, id, gen_random_uuid(), 1, 'n', 'S', '{}', '[]', :u FROM a)
INSERT INTO risk_threat_revisions (id, organization_id, analysis_id, asset_id, threat, revision,
  likelihood, degradation, control_keys, recorded_by)
  SELECT gen_random_uuid(), :o, id, gen_random_uuid(), 'A.1', 1, 'B', '{}', '[]', :u FROM a;
WITH r AS (INSERT INTO risks (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO risk_versions (id, organization_id, risk_id, title, category, status, recorded_by)
  SELECT gen_random_uuid(), :o, id, 't', 'legal', 'open', :u FROM r)
INSERT INTO risk_evaluations (id, organization_id, risk_id, method, impact, likelihood,
  residual_impact, residual_likelihood, treatment, evaluated_on, review_on, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'm', 'A', 'A', 'B', 'B', 'avoid', current_date,
    current_date + 1, :u FROM r;
INSERT INTO risk_appetites (id, organization_id, method, limits, approver_name, approved_on,
  recorded_by) VALUES (gen_random_uuid(), :o, 'm', '{}', 'n', current_date, :u);
WITH c AS (INSERT INTO chat_destinations (id, organization_id, platform, scope, workspace_id,
  workspace_name, conversation_id, label, kinds, created_by) VALUES (gen_random_uuid(), :o,
  'slack', 'channel', 'T1', 'w', 'C1', '#c', '{due_digest}', :u) RETURNING id),
d AS (INSERT INTO chat_deliveries (id, organization_id, destination_id, kind, dedupe_key)
  SELECT gen_random_uuid(), :o, id, 'due_digest', 'rls' FROM c RETURNING id)
INSERT INTO chat_acknowledgements (id, organization_id, delivery_id, user_id)
  SELECT gen_random_uuid(), :o, id, :u FROM d;
WITH o AS (INSERT INTO objectives (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO objective_versions (id, organization_id, objective_id, title, indicator, unit,
  source, direction, target, due_on, recorded_by)
  SELECT gen_random_uuid(), :o, id, 't', 'i', '%', 'manual', 'at_least', 1, current_date, :u FROM o)
INSERT INTO objective_measurements (id, organization_id, objective_id, value, measured_on,
  recorded_by) SELECT gen_random_uuid(), :o, id, 1, current_date, :u FROM o;
WITH c AS (INSERT INTO committees (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
w AS (INSERT INTO committee_versions (id, organization_id, committee_id, name, members, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 'm', :u FROM c),
m AS (INSERT INTO meetings (id, organization_id, kind, created_by)
  VALUES (gen_random_uuid(), :o, 'meeting', :u) RETURNING id),
v AS (INSERT INTO meeting_versions (id, organization_id, meeting_id, committee_id, title, held_on,
  recorded_by) SELECT gen_random_uuid(), :o, m.id, c.id, 't', current_date, :u FROM m, c),
d AS (INSERT INTO meeting_decisions (id, organization_id, meeting_id, title, recorded_by)
  SELECT gen_random_uuid(), :o, id, 't', :u FROM m)
INSERT INTO meeting_approvals (id, organization_id, meeting_id, approver_name, approved_on,
  recorded_by) SELECT gen_random_uuid(), :o, id, 'n', current_date, :u FROM m;
WITH a AS (INSERT INTO assets (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id)
INSERT INTO asset_versions (id, organization_id, asset_id, name, asset_type, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 'HW', :u FROM a;
INSERT INTO asset_reviews (id, organization_id, reviewer_name, reviewed_on, in_use, unowned,
  recorded_by) VALUES (gen_random_uuid(), :o, 'n', current_date, 1, 0, :u);
WITH s AS (INSERT INTO ai_systems (id, organization_id, created_by)
  VALUES (gen_random_uuid(), :o, :u) RETURNING id),
v AS (INSERT INTO ai_system_versions (id, organization_id, system_id, name, purpose, recorded_by)
  SELECT gen_random_uuid(), :o, id, 'n', 'p', :u FROM s RETURNING id, system_id)
INSERT INTO ai_system_assessments (id, organization_id, system_id, version_id, effects, outcome,
  reasoning, decided_on, recorded_by)
  SELECT gen_random_uuid(), :o, system_id, id, 'e', 'proceed', 'r', current_date, :u FROM v;
INSERT INTO record_links (id, organization_id, from_kind, from_id, to_kind, to_id, recorded_by)
  VALUES (gen_random_uuid(), :o, 'continuity', gen_random_uuid(), 'supplier', gen_random_uuid(),
  :u);
WITH r AS (INSERT INTO evidence_requests (id, organization_id, control_key, title, expires_on,
  token_sha256, created_by) VALUES (gen_random_uuid(), :o, 'c', 't', current_date, :tok, :u)
  RETURNING id)
INSERT INTO evidence_request_answers (id, organization_id, request_id, full_name, email, statement)
  SELECT gen_random_uuid(), :o, id, 'n', 'n@example.com', 's' FROM r;
INSERT INTO trust_pages (organization_id, address, published, frameworks, certificates, policies,
  controls, version, updated_by, updated_at)
  VALUES (:o, left(:tok, 22), true, '[]', '[]', '[]', '[]', 1, :u, now());
INSERT INTO probe_child VALUES (:o, :p);
"""


def test_every_rls_table_fails_closed_and_shows_one_tenant(
    superuser: Engine, probe: dict[uuid.UUID, uuid.UUID]
) -> None:
    """Self-seeded, rolled back: a row in every RLS table for both orgs, so an open policy on
    any table (even one other tests leave empty) fails here, whatever the test order."""
    with superuser.connect() as conn:
        tx = conn.begin()
        try:
            conn.exec_driver_sql(SEED)
            for org, tag in ((ORG_A, "a"), (ORG_B, "b")):
                params = {
                    "o": org,
                    "u": uuid.uuid4(),
                    "sub": f"rls-{tag}-{uuid.uuid4()}",
                    "email": f"rls-{tag}@example.com",
                    "tok": uuid.uuid4().hex * 2,
                    "e": uuid.uuid4(),
                    "s": uuid.uuid4(),
                    "p": probe[org],
                }
                for statement in PER_ORG.strip().split(";\n"):
                    conn.execute(text(statement), params)
            session = Session(bind=conn)
            tables = rls_tables(session)
            assert {
                "organizations",
                "audit_events",
                "memberships",
                "invitations",
                "users",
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
                "control_regressions",
                "probe",
                "probe_child",
            } <= set(tables)
            empty = [t for t in tables if count(session, t) == 0]
            assert empty == [], "seed every RLS table, or this test proves nothing for it"
            conn.exec_driver_sql("SET LOCAL ROLE atesta_app")
            assert {t: count(session, t) for t in tables} == dict.fromkeys(tables, 0)
            set_tenant_context(session, TenantContext(organization_id=ORG_A))
            for table in (t for t in tables if t not in ("organizations", "users")):
                orgs = (
                    session.execute(
                        text(f"SELECT DISTINCT organization_id FROM {table}")  # noqa: S608  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text - fixed table names, no user input
                    )
                    .scalars()
                    .all()
                )
                assert orgs == [ORG_A], table
        finally:
            tx.rollback()


def test_no_context_returns_zero_rows_everywhere(db_rollback: Session) -> None:
    tables = rls_tables(db_rollback)
    assert {"organizations", "audit_events", "probe", "probe_child"} <= set(tables)
    assert {t: count(db_rollback, t) for t in tables} == dict.fromkeys(tables, 0)


def test_pooled_connection_never_carries_a_tenant(db_commit: sessionmaker[Session]) -> None:
    with db_commit() as first:
        set_tenant_context(first, TenantContext(subject="s", organization_id=ORG_A))
        pid = first.execute(text("SELECT pg_backend_pid()")).scalar_one()
        assert count(first, "probe") == 1
        first.commit()
    with db_commit() as second:
        assert second.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
        values = [
            second.execute(text("SELECT current_setting(:n, true)"), {"n": n}).scalar_one()
            for n in SETTINGS
        ]
        assert all(v in (None, "") for v in values)
        assert all(count(second, t) == 0 for t in rls_tables(second))
