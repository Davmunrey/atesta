"""Every route of the API, not a sample: tenant isolation and the auditor rules hold on all of them.

identity-auth spec: org routes answer 404 to a non-member (no org enumeration), and a request
without credentials gets 401. rbac spec: an auditor's write is refused in require_member "whatever
the endpoint", and expired access is refused for every request. The routes come from the OpenAPI
document, so a route added later is swept without editing this file.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from atesta_api.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from .conftest import auth
from .test_members import org_with
from .test_rbac import _add

# Routes that authenticate with an API key (api-keys-v2 spec). Adding one is a reviewed change.
TOKEN_ROUTES = {
    ("GET", "/api/v1/key"),
    ("POST", "/api/v1/ingest/evidence"),
    ("GET", "/api/v1/frameworks"),
    ("GET", "/api/v1/frameworks/{framework_key}/measures"),
    ("GET", "/api/v1/frameworks/{framework_key}/measures/{code}"),
    ("GET", "/api/v1/gaps"),
    ("GET", "/api/v1/due"),
    ("GET", "/api/v1/incidents"),
    ("GET", "/api/v1/incidents/situations"),
    ("GET", "/api/v1/incidents/{incident_id}"),
    ("POST", "/api/v1/frameworks/{framework_key}/measures/{code}/proposals"),
    ("POST", "/api/v1/incidents"),
    ("POST", "/api/v1/incidents/{incident_id}/updates"),
    ("POST", "/api/v1/training-campaigns"),
    ("POST", "/api/v1/access-reviews"),
    ("GET", "/api/v1/controls/{control_key}/evidence/pages/{page}"),
    ("GET", "/api/v1/access-reviews"),
    ("GET", "/api/v1/access-reviews/{review_id}"),
    ("GET", "/api/v1/policies"),
    ("GET", "/api/v1/training-campaigns"),
    ("GET", "/api/v1/reports/monthly/{month}"),
    ("GET", "/api/v1/frameworks/{framework_key}/applicability"),
    ("GET", "/api/v1/frameworks/{framework_key}/maturity"),
    ("GET", "/api/v1/frameworks/{framework_key}/history"),
    ("GET", "/api/v1/scans"),
    ("GET", "/api/v1/scans/{scan_id}"),
    ("GET", "/api/v1/scans/{scan_id}/findings/pages/{page}"),
    ("GET", "/api/v1/activity"),
    ("GET", "/api/v1/activity/after/{event_id}"),
    ("GET", "/api/v1/activity/before/{event_id}"),
}
# Organization routes a key can also use, each through a token route of its own (api-integrators
# spec). What is in neither this set nor PERSON_ONLY fails the test below: a new route is decided.
ORG = "/api/v1/orgs/{org_id}"
OPEN_TO_KEYS = {
    ("GET", f"{ORG}/activity"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/register"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/register/history"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/applicability"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/maturity"),
    ("GET", f"{ORG}/readiness"),
    ("GET", f"{ORG}/report"),
    ("GET", f"{ORG}/routines/due"),
    ("GET", f"{ORG}/policies"),
    ("GET", f"{ORG}/access-reviews"),
    ("GET", f"{ORG}/access-reviews/{{review_id}}"),
    ("POST", f"{ORG}/access-reviews"),
    ("GET", f"{ORG}/training-campaigns"),
    ("POST", f"{ORG}/training-campaigns"),
    ("GET", f"{ORG}/incidents"),
    ("GET", f"{ORG}/incidents/situations"),
    ("GET", f"{ORG}/incidents/{{incident_id}}"),
    ("POST", f"{ORG}/incidents"),
    ("POST", f"{ORG}/incidents/{{incident_id}}/updates"),
    ("GET", f"{ORG}/controls/{{control_key}}/evidence"),
    ("POST", f"{ORG}/controls/{{control_key}}/evidence"),
    ("GET", f"{ORG}/scans"),
    ("GET", f"{ORG}/scans/{{scan_id}}"),
    ("GET", f"{ORG}/scans/{{scan_id}}/findings"),
}
# No scope opens these: a person decides, or grants access, or takes a whole copy, or it is a
# screen of the app with no data of its own.
PERSON_ONLY = {
    # names, emails and roles read from the connected systems, and what a person says of them
    ("GET", f"{ORG}/account-systems"),
    ("GET", f"{ORG}/account-systems/{{connection_id}}/accounts"),
    ("POST", f"{ORG}/account-systems/{{connection_id}}/access-review"),
    ("GET", f"{ORG}/account-changes"),
    ("POST", f"{ORG}/account-changes/confirm"),
    ("POST", f"{ORG}/account-changes/{{change_id}}/unexpected"),
    # a customer's read-only key and the applications it can connect (#741)
    ("GET", f"{ORG}/connectors"),
    ("GET", f"{ORG}/connectors/{{connector_key}}"),
    ("POST", f"{ORG}/connectors/{{connector_key}}/connections"),
    ("PUT", f"{ORG}/connections/{{connection_id}}/key"),
    # who may enter is an owner's decision (#846)
    ("PUT", f"{ORG}/company-sign-in"),
    # an owner's pause (#719)
    ("POST", f"{ORG}/pause"),
    ("DELETE", f"{ORG}/pause"),
    ("POST", f"{ORG}/trial/extension"),  # an owner's 7 more days (#720)
    # a person's conversation with the Grulla team (#718)
    ("GET", f"{ORG}/support"),
    ("POST", f"{ORG}/support"),
    ("POST", f"{ORG}/support/{{thread_id}}/messages"),
    ("POST", f"{ORG}/support/{{thread_id}}/solution"),
    # who works here and what each has in their name (#715)
    ("GET", f"{ORG}/members/{{user_id}}/work"),
    ("POST", f"{ORG}/members/{{user_id}}/departure"),
    # deciding
    ("POST", f"{ORG}/frameworks/{{framework_key}}/register/{{requirement_code}}"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/register/{{requirement_code}}/assignment"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/scope"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/scope"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/exclusions"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/goal"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/assessment-reviews"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/assessment-reviews"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/proposals/{{proposal_id}}/confirm"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/proposals/{{proposal_id}}/reject"),
    ("POST", f"{ORG}/controls/{{control_key}}/reviews"),
    ("GET", f"{ORG}/controls/{{control_key}}/reviews"),
    ("POST", f"{ORG}/access-reviews/{{review_id}}/decisions"),
    ("POST", f"{ORG}/access-reviews/{{review_id}}/close"),
    ("POST", f"{ORG}/access-reviews/{{review_id}}/removals"),
    ("POST", f"{ORG}/policies"),
    ("POST", f"{ORG}/policies/{{policy_id}}/approvals"),
    # a policy's text: a person writes, approves and retires it, and keys get no document (#584)
    ("GET", f"{ORG}/policy-templates"),
    ("GET", f"{ORG}/retired-policies"),
    ("GET", f"{ORG}/policies/{{policy_id}}"),
    ("GET", f"{ORG}/policies/{{policy_id}}/texts/{{number}}"),
    ("POST", f"{ORG}/policies/{{policy_id}}/texts"),
    ("POST", f"{ORG}/policies/{{policy_id}}/retirement"),
    ("GET", f"{ORG}/training-campaigns/{{campaign_id}}"),  # names and emails of who confirmed
    ("POST", f"{ORG}/training-campaigns/{{campaign_id}}/close"),
    # who works here, what they completed and what they report (employee-training spec)
    ("GET", f"{ORG}/training-guides"),
    ("GET", f"{ORG}/training-people"),
    ("POST", f"{ORG}/training-people"),
    ("DELETE", f"{ORG}/training-people/{{person_id}}"),
    ("GET", f"{ORG}/employee-reports"),
    ("POST", f"{ORG}/employee-reports/link"),
    ("DELETE", f"{ORG}/employee-reports/link"),
    ("POST", f"{ORG}/employee-reports/{{report_id}}/incident"),
    ("POST", f"{ORG}/employee-reports/{{report_id}}/dismissal"),
    ("GET", f"{ORG}/incidents/exchanges"),
    ("GET", f"{ORG}/incidents/criteria"),
    ("POST", f"{ORG}/incidents/{{incident_id}}/ratings"),
    # suppliers, corrective actions and crosswalks: no scope yet, each needs its own
    ("GET", f"{ORG}/frameworks/{{framework_key}}/corrective-actions"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/crosswalks"),
    ("GET", f"{ORG}/my-work/corrective-actions"),
    ("GET", f"{ORG}/suppliers"),
    ("GET", f"{ORG}/suppliers/{{supplier_id}}"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/assignments"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/corrective-actions"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/corrective-actions/{{action_id}}/close"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/corrective-actions/{{action_id}}/plan"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/corrective-actions/{{action_id}}/reopen"),
    ("POST", f"{ORG}/suppliers"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/documents"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/documents/{{document_id}}/withdraw"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/reviews"),
    ("PUT", f"{ORG}/suppliers/{{supplier_id}}"),
    # supplier assessments: a supplier's own answers and contact, for a person to judge
    ("GET", f"{ORG}/supplier-assessments/{{assessment_id}}"),
    ("GET", f"{ORG}/supplier-questionnaires"),
    ("GET", f"{ORG}/supplier-questionnaires/{{questionnaire_id}}"),
    ("GET", f"{ORG}/suppliers/{{supplier_id}}/assessments"),
    ("GET", f"{ORG}/suppliers/{{supplier_id}}/followups"),
    ("POST", f"{ORG}/supplier-assessments/{{assessment_id}}/cancel"),
    ("POST", f"{ORG}/supplier-assessments/{{assessment_id}}/evaluations"),
    ("POST", f"{ORG}/supplier-assessments/{{assessment_id}}/link"),
    ("POST", f"{ORG}/supplier-assessments/{{assessment_id}}/risk"),
    ("POST", f"{ORG}/supplier-questionnaires"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/assessments"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/followups"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/followups/{{followup_id}}/close"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/followups/{{followup_id}}/plan"),
    ("POST", f"{ORG}/suppliers/{{supplier_id}}/followups/{{followup_id}}/reopen"),
    ("PUT", f"{ORG}/supplier-questionnaires/{{questionnaire_id}}"),
    # evidence asked for through a link: a stranger's own words, for a person to judge (#654)
    ("GET", f"{ORG}/evidence-requests"),
    ("POST", f"{ORG}/controls/{{control_key}}/evidence-requests"),
    ("POST", f"{ORG}/evidence-requests/{{request_id}}/accept"),
    ("POST", f"{ORG}/evidence-requests/{{request_id}}/discard"),
    ("POST", f"{ORG}/evidence-requests/{{request_id}}/link"),
    # what the organization makes public: a person decides (#737)
    ("GET", f"{ORG}/trust-page"),
    ("PUT", f"{ORG}/trust-page"),
    ("POST", f"{ORG}/trust-page/address"),
    ("POST", f"{ORG}/trust-page/publish"),
    ("POST", f"{ORG}/trust-page/withdraw"),
    # the plan (work-plan spec): people give work to people
    ("GET", f"{ORG}/plan"),
    ("GET", f"{ORG}/tasks"),
    ("GET", f"{ORG}/tasks/{{task_id}}"),
    ("POST", f"{ORG}/record-owners"),
    ("GET", f"{ORG}/record-links/{{kind}}/{{record_id}}"),
    ("POST", f"{ORG}/record-links"),
    ("GET", f"{ORG}/ai-rules"),
    ("GET", f"{ORG}/ai-systems"),
    ("GET", f"{ORG}/ai-systems/{{system_id}}"),
    ("POST", f"{ORG}/ai-systems"),
    ("PUT", f"{ORG}/ai-systems/{{system_id}}"),
    ("POST", f"{ORG}/ai-systems/{{system_id}}/assessments"),
    ("GET", f"{ORG}/assets"),
    ("GET", f"{ORG}/assets/{{asset_id}}"),
    ("POST", f"{ORG}/assets"),
    ("PUT", f"{ORG}/assets/{{asset_id}}"),
    ("POST", f"{ORG}/assets/bring-in"),
    ("POST", f"{ORG}/assets/reviews"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/assets/from-inventory"),
    ("GET", f"{ORG}/task-proposals"),
    ("POST", f"{ORG}/task-proposals"),
    ("POST", f"{ORG}/task-proposals/dismissals"),
    ("POST", f"{ORG}/tasks"),
    ("POST", f"{ORG}/tasks/{{task_id}}/close"),
    ("POST", f"{ORG}/tasks/{{task_id}}/plan"),
    ("POST", f"{ORG}/tasks/{{task_id}}/reopen"),
    # internal audits and continuity: no scope yet, as suppliers
    # an external audit: where the organization is weak, and what its people state about a
    # nonconformity (external-audits spec)
    ("GET", f"{ORG}/internal-audits/{{audit_id}}/preparation"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/findings/{{finding_id}}/cause"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/findings/{{finding_id}}/check"),
    # an audit rehearsal: where the organization is weak, answered by its people (#688)
    ("GET", f"{ORG}/audit-rehearsals"),
    ("GET", f"{ORG}/audit-rehearsals/{{rehearsal_id}}"),
    ("GET", f"{ORG}/audit-rehearsals/{{rehearsal_id}}/document"),
    ("POST", f"{ORG}/audit-rehearsals"),
    ("POST", f"{ORG}/audit-rehearsals/{{rehearsal_id}}/questions/{{question_id}}/action"),
    ("POST", f"{ORG}/audit-rehearsals/{{rehearsal_id}}/questions/{{question_id}}/answer"),
    # clients' questionnaires: what a person is about to tell a client (#727)
    # AI drafts: an owner's decision, and text a person asked for and reads (ai-drafts spec)
    ("GET", f"{ORG}/ai"),
    ("PUT", f"{ORG}/ai"),
    ("POST", f"{ORG}/policies/{{policy_id}}/ai-draft"),
    (
        "POST",
        f"{ORG}/client-questionnaires/{{questionnaire_id}}/questions/{{question_id}}/ai-draft",
    ),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/ai-points"),
    ("GET", f"{ORG}/client-questionnaires"),
    ("GET", f"{ORG}/client-questionnaires/{{questionnaire_id}}"),
    ("POST", f"{ORG}/client-questionnaires"),
    ("POST", f"{ORG}/client-questionnaires/pasted"),
    ("POST", f"{ORG}/client-questionnaires/read"),
    ("POST", f"{ORG}/client-questionnaires/{{questionnaire_id}}/answers/reuse"),
    ("POST", f"{ORG}/client-questionnaires/{{questionnaire_id}}/file"),
    ("POST", f"{ORG}/client-questionnaires/{{questionnaire_id}}/questions/{{question_id}}/answer"),
    ("POST", f"{ORG}/client-questionnaires/{{questionnaire_id}}/questions/{{question_id}}/topic"),
    ("POST", f"{ORG}/client-questionnaires/{{questionnaire_id}}/status"),
    ("PUT", f"{ORG}/client-questionnaires/{{questionnaire_id}}"),
    ("GET", f"{ORG}/continuity"),
    ("GET", f"{ORG}/continuity/{{service_id}}"),
    ("GET", f"{ORG}/internal-audits"),
    ("GET", f"{ORG}/internal-audits/{{audit_id}}"),
    ("POST", f"{ORG}/continuity"),
    ("POST", f"{ORG}/continuity/{{service_id}}/approvals"),
    ("POST", f"{ORG}/continuity/{{service_id}}/tests"),
    ("POST", f"{ORG}/internal-audits"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/conclude"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/findings"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/findings/{{finding_id}}/action"),
    ("POST", f"{ORG}/internal-audits/{{audit_id}}/findings/{{finding_id}}/withdraw"),
    ("PUT", f"{ORG}/continuity/{{service_id}}"),
    ("PUT", f"{ORG}/internal-audits/{{audit_id}}"),
    # document reading: a person checks each proposal (#627, #628)
    ("POST", f"{ORG}/document-readings"),
    # regulatory changes: no scope yet, as suppliers
    ("GET", f"{ORG}/law-changes"),
    ("POST", f"{ORG}/law-changes/{{change_id}}/reviews"),
    # risk analyses and the risk register: no scope yet, as suppliers
    ("GET", f"{ORG}/risk-analyses"),
    ("GET", f"{ORG}/risk-analyses/{{analysis_id}}"),
    ("GET", f"{ORG}/risk-analyses/{{analysis_id}}/export.csv"),
    ("GET", f"{ORG}/risk-method"),
    ("POST", f"{ORG}/risk-analyses"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/acceptance"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/assets"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/assets/{{asset_id}}/remove"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/threats"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/threats/remove"),
    ("GET", f"{ORG}/risk-appetite"),
    ("GET", f"{ORG}/risks"),
    ("GET", f"{ORG}/risks/export.csv"),
    ("GET", f"{ORG}/risks/summary"),
    ("GET", f"{ORG}/risks/{{risk_id}}"),
    ("POST", f"{ORG}/risk-appetite"),
    ("POST", f"{ORG}/risks"),
    ("POST", f"{ORG}/risks/{{risk_id}}/actions"),
    ("POST", f"{ORG}/risks/{{risk_id}}/actions/{{action_id}}/close"),
    ("POST", f"{ORG}/risks/{{risk_id}}/actions/{{action_id}}/plan"),
    ("POST", f"{ORG}/risks/{{risk_id}}/actions/{{action_id}}/reopen"),
    ("POST", f"{ORG}/risks/{{risk_id}}/close"),
    ("POST", f"{ORG}/risks/{{risk_id}}/evaluations"),
    ("POST", f"{ORG}/risks/{{risk_id}}/reopen"),
    ("PUT", f"{ORG}/risks/{{risk_id}}"),
    # governance: management decides, and minutes name people
    ("GET", f"{ORG}/objectives"),
    ("GET", f"{ORG}/objectives/{{objective_id}}"),
    ("POST", f"{ORG}/objectives"),
    ("PUT", f"{ORG}/objectives/{{objective_id}}"),
    ("POST", f"{ORG}/objectives/{{objective_id}}/measurements"),
    ("POST", f"{ORG}/objectives/{{objective_id}}/close"),
    ("POST", f"{ORG}/objectives/{{objective_id}}/reopen"),
    ("GET", f"{ORG}/committees"),
    ("POST", f"{ORG}/committees"),
    ("PUT", f"{ORG}/committees/{{committee_id}}"),
    ("GET", f"{ORG}/meetings"),
    ("GET", f"{ORG}/meetings/{{meeting_id}}"),
    ("POST", f"{ORG}/meetings"),
    ("PUT", f"{ORG}/meetings/{{meeting_id}}"),
    ("POST", f"{ORG}/meetings/{{meeting_id}}/decisions"),
    ("POST", f"{ORG}/meetings/{{meeting_id}}/decisions/{{decision_id}}/withdraw"),
    ("POST", f"{ORG}/meetings/{{meeting_id}}/decisions/{{decision_id}}/action"),
    ("POST", f"{ORG}/meetings/{{meeting_id}}/approve"),
    # privacy registers: a person decides, and the entries are about people who asked
    ("GET", f"{ORG}/privacy/rules"),
    ("GET", f"{ORG}/privacy/register"),
    ("GET", f"{ORG}/privacy/register.csv"),
    ("PUT", f"{ORG}/privacy/profile"),
    ("POST", f"{ORG}/privacy/activities"),
    ("GET", f"{ORG}/privacy/activities/{{activity_id}}"),
    ("PUT", f"{ORG}/privacy/activities/{{activity_id}}"),
    ("POST", f"{ORG}/privacy/reviews"),
    ("GET", f"{ORG}/privacy/activities/{{activity_id}}/impact"),
    ("POST", f"{ORG}/privacy/activities/{{activity_id}}/impact/screenings"),
    ("POST", f"{ORG}/privacy/activities/{{activity_id}}/impact/assessments"),
    ("POST", f"{ORG}/privacy/activities/{{activity_id}}/impact/decisions"),
    ("GET", f"{ORG}/privacy/requests"),
    ("POST", f"{ORG}/privacy/requests"),
    ("GET", f"{ORG}/privacy/requests/{{request_id}}"),
    ("POST", f"{ORG}/privacy/requests/{{request_id}}/entries"),
    ("GET", f"{ORG}/suppliers/{{supplier_id}}/processing"),
    ("PUT", f"{ORG}/suppliers/{{supplier_id}}/processing"),
    ("GET", f"{ORG}/incidents/{{incident_id}}/breach"),
    ("PUT", f"{ORG}/incidents/{{incident_id}}/breach"),
    # official forms: no scope yet, as the suppliers they are filled in from
    ("GET", f"{ORG}/frameworks/{{framework_key}}/form"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/form/rows"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/form/rows"),
    ("PUT", f"{ORG}/frameworks/{{framework_key}}/form/rows/{{row_id}}"),
    ("DELETE", f"{ORG}/frameworks/{{framework_key}}/form/rows/{{row_id}}"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/form/bring-in"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/form/package"),
    # reports for an authority: no scope yet, as official forms
    ("GET", f"{ORG}/authority-reports"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/reports"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/reports/records"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/reports/records/{{report_id}}"),
    ("PUT", f"{ORG}/frameworks/{{framework_key}}/reports/records/{{report_id}}"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/reports/records/{{report_id}}/workbook"),
    # spreadsheet import: a person reads the preview and confirms each row
    ("GET", f"{ORG}/frameworks/{{framework_key}}/import/template.xlsx"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/import/preview"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/import/apply"),
    ("GET", f"{ORG}/suppliers/import/template.xlsx"),
    ("POST", f"{ORG}/suppliers/import/preview"),
    ("POST", f"{ORG}/suppliers/import/apply"),
    # evidence uploaded by hand from services without a connector (manual-evidence-guides spec)
    ("GET", f"{ORG}/evidence-by-hand"),
    ("DELETE", f"{ORG}/evidence-by-hand/{{service_key}}/{{document_id}}"),
    # guided start and the consultancy's brand (guided-start, consultancy-brand specs)
    ("DELETE", f"{ORG}/brand"),
    ("GET", f"{ORG}/brand"),
    ("GET", f"{ORG}/start"),
    ("POST", f"{ORG}/start/answers"),
    ("POST", f"{ORG}/start/frameworks"),
    ("PUT", f"{ORG}/brand"),
    ("GET", f"{ORG}/risk-analyses/{{analysis_id}}/assets/import/template.xlsx"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/assets/import/preview"),
    ("POST", f"{ORG}/risk-analyses/{{analysis_id}}/assets/import/apply"),
    # access
    ("GET", f"{ORG}/members"),
    ("PATCH", f"{ORG}/members/{{user_id}}"),
    ("DELETE", f"{ORG}/members/{{user_id}}"),
    ("GET", f"{ORG}/invitations"),
    ("POST", f"{ORG}/invitations"),
    ("DELETE", f"{ORG}/invitations/{{invitation_id}}"),
    ("GET", f"{ORG}/api-tokens"),
    ("POST", f"{ORG}/api-tokens"),
    ("DELETE", f"{ORG}/api-tokens/{{token_id}}"),
    ("GET", f"{ORG}/api-tokens/{{token_id}}/usage"),
    ("GET", f"{ORG}/agent-clients"),
    ("POST", f"{ORG}/agent-grants"),
    ("GET", f"{ORG}/webhooks"),
    ("POST", f"{ORG}/webhooks"),
    ("DELETE", f"{ORG}/webhooks/{{webhook_id}}"),
    ("POST", f"{ORG}/webhooks/{{webhook_id}}/secret"),
    ("POST", f"{ORG}/webhooks/{{webhook_id}}/resume"),
    ("POST", f"{ORG}/webhooks/{{webhook_id}}/test"),
    ("GET", f"{ORG}/webhooks/{{webhook_id}}/deliveries"),
    ("POST", f"{ORG}/webhooks/{{webhook_id}}/deliveries/{{delivery_id}}/resend"),
    # the auditor's conversation with the organization
    ("GET", f"{ORG}/audit-questions"),
    ("GET", f"{ORG}/audit-questions/samples"),
    ("POST", f"{ORG}/audit-questions/samples"),
    ("POST", f"{ORG}/audit-questions"),
    ("POST", f"{ORG}/audit-questions/{{question_id}}/messages"),
    ("POST", f"{ORG}/audit-questions/{{question_id}}/accept"),
    ("GET", f"{ORG}/chat"),
    ("POST", f"{ORG}/chat/slack/authorize"),
    ("POST", f"{ORG}/chat/slack"),
    ("POST", f"{ORG}/chat/links"),
    ("PUT", f"{ORG}/chat/{{destination_id}}"),
    ("DELETE", f"{ORG}/chat/{{destination_id}}"),
    ("POST", f"{ORG}/chat/{{destination_id}}/test"),
    ("GET", f"{ORG}/chat/{{destination_id}}/deliveries"),
    # customer systems
    ("GET", f"{ORG}/connections"),
    ("POST", f"{ORG}/connections"),
    ("GET", f"{ORG}/connections/{{connection_id}}"),
    ("DELETE", f"{ORG}/connections/{{connection_id}}"),
    ("PUT", f"{ORG}/connections/{{connection_id}}/google"),
    ("POST", f"{ORG}/connections/{{connection_id}}/m365/signin"),
    ("POST", f"{ORG}/connections/{{connection_id}}/scans"),
    ("POST", f"{ORG}/connections/{{connection_id}}/verify"),
    # whole copies and files
    ("GET", f"{ORG}/export"),
    ("GET", f"{ORG}/export/files"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/dossier"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/dossier/copies"),
    ("POST", f"{ORG}/frameworks/{{framework_key}}/dossier/copies"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/dossier/package"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/incidents.xml"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/applicability.csv"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/maturity.csv"),
    ("GET", f"{ORG}/evidence/{{evidence_id}}/file"),
    ("POST", f"{ORG}/controls/{{control_key}}/evidence/files"),
    # the organization itself, and a person's own choices and screens
    ("POST", f"{ORG}/closure"),
    ("DELETE", f"{ORG}/closure"),
    ("PUT", f"{ORG}/locale"),
    ("GET", f"{ORG}/trial"),
    ("GET", f"{ORG}/billing-profile"),
    ("GET", f"{ORG}/notifications/preferences"),
    ("PUT", f"{ORG}/notifications/preferences"),
    ("GET", f"{ORG}/overview"),
    ("GET", f"{ORG}/my-work"),
    ("GET", f"{ORG}/search"),
    ("GET", f"{ORG}/record-use"),
    ("GET", f"{ORG}/frameworks/{{framework_key}}/trend"),
}
# Reached without a session: sign-in, the health check, and the routes that authenticate with
# their own secret (training link, API key, unsubscribe link). Adding one is a reviewed change
# to this list.
PUBLIC = {
    ("GET", "/health"),
    ("GET", "/auth/login"),
    ("GET", "/auth/callback"),
    ("GET", "/auth/logout"),
    # Which company sign-ins there are, and their return address (company-sign-in spec).
    ("GET", "/auth/providers"),
    ("GET", "/auth/callback/{provider}"),
    ("GET", "/api/v1/dossier-copy-keys"),  # public keys, about no customer (#726)
    ("GET", "/api/v1/status"),  # how the service is, about no customer (#721)
    ("POST", "/api/v1/training/link"),
    # What an invitation's link offers, before signing in (ADR-012 amendment 17).
    ("POST", "/api/v1/invitations/link"),
    ("POST", "/api/v1/training/acknowledge"),
    ("POST", "/api/v1/supplier-assessment/answers"),
    ("POST", "/api/v1/supplier-assessment/link"),
    # Evidence asked for through a link, and a published trust page (ADR-012 amendment 18).
    ("POST", "/api/v1/evidence-request/answer"),
    ("POST", "/api/v1/evidence-request/link"),
    ("GET", "/api/v1/trust/{address}"),
    # What anyone who works there reports: a sealed token, ADR-012 amendment 20 (employee-training).
    ("POST", "/api/v1/employee-reports"),
    ("POST", "/api/v1/employee-reports/link"),
    # RFC 8058 one-click unsubscribe: a sealed token, ADR-012 amendment 7 (notifications spec).
    ("POST", "/api/v1/unsubscribe"),
    # Signed by Slack or Microsoft, with a value Grulla sealed (chat-notices spec, amendment 14).
    ("POST", "/api/v1/chat/slack/actions"),
    ("POST", "/api/v1/chat/slack/commands"),
    ("POST", "/api/v1/chat/slack/events"),
    ("POST", "/api/v1/chat/teams/activities"),
    *TOKEN_ROUTES,
}
# What an auditor may write: the questions about a measure (auditor-questions spec) and to the
# Grulla team (customer-experience spec). Adding one is a
# reviewed change to this list.
DIALOGUE = {
    ("POST", "/api/v1/orgs/{org_id}/audit-questions"),
    ("POST", "/api/v1/orgs/{org_id}/audit-questions/samples"),
    ("POST", "/api/v1/orgs/{org_id}/audit-questions/{question_id}/messages"),
    ("POST", "/api/v1/orgs/{org_id}/audit-questions/{question_id}/accept"),
    ("POST", "/api/v1/orgs/{org_id}/support"),
    ("POST", "/api/v1/orgs/{org_id}/support/{thread_id}/messages"),
    ("POST", "/api/v1/orgs/{org_id}/support/{thread_id}/solution"),
}
WRITES = {"POST", "PUT", "PATCH", "DELETE"}


def _routes() -> list[tuple[str, str]]:
    paths = create_app().openapi()["paths"]
    return sorted((method.upper(), path) for path, ops in paths.items() for method in ops)


ROUTES = _routes()
ORG_ROUTES = [r for r in ROUTES if "{org_id}" in r[1]]


def _url(path: str, org: str) -> str:
    """Fill the path: the org under test, and placeholder values for the rest."""

    def value(match: re.Match[str]) -> str:
        name = match.group(1)
        if name == "org_id":
            return org
        if name in ("page", "month"):
            return {"page": "1", "month": "2026-01"}[name]
        return str(uuid.uuid4()) if name.endswith("_id") else "x.sweep"

    return re.sub(r"\{([a-z_]+)\}", value, path)


def _call(client: TestClient, method: str, url: str, headers: dict[str, str]) -> tuple[int, str]:
    body = {} if method in WRITES and method != "DELETE" else None
    response = client.request(method, url, json=body, headers=headers)
    detail = response.json().get("detail") if response.content else None
    code = detail.get("code", "") if isinstance(detail, dict) else ""
    return response.status_code, code


def test_the_sweep_sees_every_route() -> None:
    assert len(ORG_ROUTES) > 50
    assert {r for r in ROUTES if "{org_id}" not in r[1]} >= PUBLIC


def test_routes_without_a_session_are_the_reviewed_public_list() -> None:
    paths = create_app().openapi()["paths"]
    open_routes = {
        (method.upper(), path)
        for path, ops in paths.items()
        for method, op in ops.items()
        if not op.get("security")
    }
    assert open_routes == PUBLIC


@pytest.mark.parametrize(("method", "path"), sorted(set(ROUTES) - PUBLIC))
def test_every_other_route_refuses_a_caller_without_credentials(
    client: TestClient, method: str, path: str
) -> None:
    status, code = _call(client, method, _url(path, str(uuid.uuid4())), {})
    assert (status, code) == (401, "auth.invalid_token")


@pytest.mark.parametrize(("method", "path"), sorted(TOKEN_ROUTES))
def test_every_token_route_refuses_a_caller_without_a_key(
    client: TestClient, superuser: Engine, method: str, path: str
) -> None:
    """A person's session is not a key, and no key is no access (api-keys-v2 spec)."""
    _, subs = org_with(client, superuser)
    for headers in ({}, auth(subs["owner"]), {"Authorization": "Bearer grulla_" + "x" * 43}):
        status, code = _call(client, method, _url(path, str(uuid.uuid4())), headers)
        assert (status, code) == (401, "identity.api_token_invalid"), headers


def test_token_routes_name_no_organization() -> None:
    """A key reaches only its own organization: no token route can even name another one."""
    assert all("{org_id}" not in path for _, path in TOKEN_ROUTES)


def test_every_org_route_is_open_to_keys_or_kept_for_a_person_on_purpose() -> None:
    assert not OPEN_TO_KEYS & PERSON_ONLY
    assert set(ORG_ROUTES) == OPEN_TO_KEYS | PERSON_ONLY


def test_every_org_route_answers_404_to_a_member_of_another_organization(
    client: TestClient, superuser: Engine
) -> None:
    _, subs = org_with(client, superuser)
    target, _ = org_with(client, superuser)
    wrong = {
        (method, path): _call(client, method, _url(path, target), auth(subs["owner"]))
        for method, path in ORG_ROUTES
    }
    assert {k: v for k, v in wrong.items() if v != (404, "identity.not_found")} == {}


def test_every_org_write_refuses_an_auditor(client: TestClient, superuser: Engine) -> None:
    org, _ = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", datetime.now(UTC) + timedelta(days=30))
    writes = [(m, p) for m, p in ORG_ROUTES if m in WRITES]
    assert writes
    wrong = {
        (method, path): _call(client, method, _url(path, org), auth(auditor))
        for method, path in writes
    }
    allowed = {k for k, v in wrong.items() if v != (403, "identity.forbidden")}
    assert allowed == DIALOGUE


def test_every_org_route_refuses_expired_access(client: TestClient, superuser: Engine) -> None:
    org, _ = org_with(client, superuser)
    auditor = _add(superuser, client, org, "auditor", datetime.now(UTC) - timedelta(minutes=1))
    wrong = {
        (method, path): _call(client, method, _url(path, org), auth(auditor))
        for method, path in ORG_ROUTES
    }
    assert {k: v for k, v in wrong.items() if v != (403, "identity.access_expired")} == {}


def test_the_contract_names_each_token_routes_permission() -> None:
    """The public API reference (#334) is built from these: tag api-keys and x-grulla-scope."""
    paths = create_app().openapi()["paths"]
    tagged = {
        (method.upper(), path)
        for path, ops in paths.items()
        for method, op in ops.items()
        if "api-keys" in op.get("tags", [])
    }
    assert tagged == TOKEN_ROUTES
    scopes = {(m, p): paths[p][m.lower()].get("x-grulla-scope") for m, p in TOKEN_ROUTES}
    assert scopes.pop(("GET", "/api/v1/key")) is None
    assert set(scopes.values()) == {
        "compliance:read",
        "incidents:read",
        "evidence:write",
        "assessment:propose",
        "routines:write",
        "evidence:read",
        "routines:read",
        "reports:read",
        "scans:read",
        "activity:read",
    }
    assert scopes[("POST", "/api/v1/ingest/evidence")] == "evidence:write"
