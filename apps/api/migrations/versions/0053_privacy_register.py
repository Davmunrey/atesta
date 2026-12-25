"""Privacy: record of processing, assessments, requests and breaches (privacy-register spec).

Every table is append-only for the application: SELECT and INSERT. A change is a new row and the
latest one is the current state. Two unique partial indexes keep one extension and one answer per
request.

Revision ID: 0053
Revises: 0052
"""

import rls_v1
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

TABLES = (
    "privacy_profiles",
    "privacy_reviews",
    "processing_activities",
    "impact_assessments",
    "impact_screenings",
    "incident_breaches",
    "privacy_requests",
    "processing_activity_versions",
    "impact_decisions",
    "privacy_request_updates",
    "supplier_processing",
)


def upgrade() -> None:
    op.create_table(
        "privacy_profiles",
        sa.Column("controller", sa.Text(), nullable=False),
        sa.Column("contact", sa.Text(), nullable=False),
        sa.Column("representative", sa.Text(), server_default="", nullable=False),
        sa.Column("officer", sa.Text(), server_default="", nullable=False),
        sa.Column("officer_contact", sa.Text(), server_default="", nullable=False),
        sa.Column("review_months", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(contact)) BETWEEN 1 AND 500",
            name=op.f("ck_privacy_profiles_contact_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(controller)) BETWEEN 1 AND 200",
            name=op.f("ck_privacy_profiles_controller_length"),
        ),
        sa.CheckConstraint(
            "length(officer) <= 200", name=op.f("ck_privacy_profiles_officer_length")
        ),
        sa.CheckConstraint(
            "length(officer_contact) <= 320",
            name=op.f("ck_privacy_profiles_officer_contact_length"),
        ),
        sa.CheckConstraint(
            "length(representative) <= 500", name=op.f("ck_privacy_profiles_representative_length")
        ),
        sa.CheckConstraint(
            "review_months BETWEEN 1 AND 36", name=op.f("ck_privacy_profiles_review_months")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_privacy_profiles_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_privacy_profiles")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_privacy_profiles_organization_id_id")
        ),
    )
    op.create_index(
        "ix_privacy_profiles_latest",
        "privacy_profiles",
        ["organization_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_privacy_profiles_organization_id"),
        "privacy_profiles",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "privacy_reviews",
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("length(notes) <= 2000", name=op.f("ck_privacy_reviews_notes_length")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_privacy_reviews_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_privacy_reviews")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_privacy_reviews_organization_id_id")
        ),
    )
    op.create_index(
        "ix_privacy_reviews_latest",
        "privacy_reviews",
        ["organization_id", "reviewed_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_privacy_reviews_organization_id"),
        "privacy_reviews",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "processing_activities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_processing_activities_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_processing_activities")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_processing_activities_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_processing_activities_organization_id"),
        "processing_activities",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "impact_assessments",
        sa.Column("activity_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("necessity", sa.Text(), nullable=False),
        sa.Column("risks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("officer_advice", sa.Text(), server_default="", nullable=False),
        sa.Column("people_views", sa.Text(), server_default="", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(risks) = 'array' AND jsonb_array_length(risks) BETWEEN 1 AND 50",
            name=op.f("ck_impact_assessments_risks"),
        ),
        sa.CheckConstraint(
            "length(btrim(description)) BETWEEN 1 AND 5000",
            name=op.f("ck_impact_assessments_description_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(necessity)) BETWEEN 1 AND 5000",
            name=op.f("ck_impact_assessments_necessity_length"),
        ),
        sa.CheckConstraint(
            "length(officer_advice) <= 2000",
            name=op.f("ck_impact_assessments_officer_advice_length"),
        ),
        sa.CheckConstraint(
            "length(people_views) <= 2000", name=op.f("ck_impact_assessments_people_views_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "activity_id"],
            ["processing_activities.organization_id", "processing_activities.id"],
            name=op.f("fk_impact_assessments_organization_id_activity_id_processing_activities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_impact_assessments_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_assessments")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_impact_assessments_organization_id_id")
        ),
    )
    op.create_index(
        "ix_impact_assessments_latest",
        "impact_assessments",
        ["organization_id", "activity_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_impact_assessments_organization_id"),
        "impact_assessments",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "impact_screenings",
        sa.Column("activity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "criteria",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("needed", sa.Boolean(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "length(btrim(reasoning)) BETWEEN 1 AND 2000",
            name=op.f("ck_impact_screenings_reasoning_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "activity_id"],
            ["processing_activities.organization_id", "processing_activities.id"],
            name=op.f("fk_impact_screenings_organization_id_activity_id_processing_activities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_impact_screenings_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_screenings")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_impact_screenings_organization_id_id")
        ),
    )
    op.create_index(
        "ix_impact_screenings_latest",
        "impact_screenings",
        ["organization_id", "activity_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_impact_screenings_organization_id"),
        "impact_screenings",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "incident_breaches",
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("aware_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("nature", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("facts", sa.Text(), nullable=False),
        sa.Column("people", sa.Text(), server_default="", nullable=False),
        sa.Column("people_count", sa.Integer(), nullable=True),
        sa.Column("data", sa.Text(), server_default="", nullable=False),
        sa.Column("records_count", sa.Integer(), nullable=True),
        sa.Column("consequences", sa.Text(), server_default="", nullable=False),
        sa.Column("measures", sa.Text(), server_default="", nullable=False),
        sa.Column("risk", sa.Text(), nullable=True),
        sa.Column("risk_reasoning", sa.Text(), server_default="", nullable=False),
        sa.Column("controller_told_on", sa.Date(), nullable=True),
        sa.Column("people_told_on", sa.Date(), nullable=True),
        sa.Column("not_told_reason", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "cardinality(nature) > 0 AND"
            " nature <@ ARRAY['confidentiality', 'integrity', 'availability']::text[]",
            name=op.f("ck_incident_breaches_nature"),
        ),
        sa.CheckConstraint(
            "risk IN ('unlikely', 'likely', 'high')", name=op.f("ck_incident_breaches_risk")
        ),
        sa.CheckConstraint(
            "risk IS NULL OR btrim(risk_reasoning) <> ''",
            name=op.f("ck_incident_breaches_risk_has_reasons"),
        ),
        sa.CheckConstraint(
            "role IN ('controller', 'processor')", name=op.f("ck_incident_breaches_role")
        ),
        sa.CheckConstraint(
            "length(btrim(facts)) BETWEEN 1 AND 2000",
            name=op.f("ck_incident_breaches_facts_length"),
        ),
        sa.CheckConstraint(
            "length(consequences) <= 2000", name=op.f("ck_incident_breaches_consequences_length")
        ),
        sa.CheckConstraint("length(data) <= 1000", name=op.f("ck_incident_breaches_data_length")),
        sa.CheckConstraint(
            "length(measures) <= 2000", name=op.f("ck_incident_breaches_measures_length")
        ),
        sa.CheckConstraint(
            "length(people) <= 1000", name=op.f("ck_incident_breaches_people_length")
        ),
        sa.CheckConstraint(
            "length(risk_reasoning) <= 2000",
            name=op.f("ck_incident_breaches_risk_reasoning_length"),
        ),
        sa.CheckConstraint(
            "people_count >= 0 AND records_count >= 0", name=op.f("ck_incident_breaches_counts")
        ),
        sa.CheckConstraint(
            "people_told_on IS NULL OR not_told_reason IS NULL",
            name=op.f("ck_incident_breaches_told_or_excepted"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"],
            name=op.f("fk_incident_breaches_organization_id_incident_id_incidents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_incident_breaches_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incident_breaches")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_incident_breaches_organization_id_id")
        ),
    )
    op.create_index(
        "ix_incident_breaches_latest",
        "incident_breaches",
        ["organization_id", "incident_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_incident_breaches_organization_id"),
        "incident_breaches",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "privacy_requests",
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("right", sa.Text(), nullable=False),
        sa.Column("received_on", sa.Date(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("channel", sa.Text(), server_default="", nullable=False),
        sa.Column("activity_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "due_on >= received_on", name=op.f("ck_privacy_requests_dates_in_order")
        ),
        sa.CheckConstraint(
            "length(btrim(reference)) BETWEEN 1 AND 100",
            name=op.f("ck_privacy_requests_reference_length"),
        ),
        sa.CheckConstraint(
            "length(channel) <= 200", name=op.f("ck_privacy_requests_channel_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "activity_id"],
            ["processing_activities.organization_id", "processing_activities.id"],
            name=op.f("fk_privacy_requests_organization_id_activity_id_processing_activities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_privacy_requests_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_privacy_requests")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_privacy_requests_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_privacy_requests_organization_id"),
        "privacy_requests",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_privacy_requests_received",
        "privacy_requests",
        ["organization_id", "received_on"],
        unique=False,
    )
    op.create_table(
        "processing_activity_versions",
        sa.Column("activity_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("others", sa.Text(), server_default="", nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("people", sa.Text(), server_default="", nullable=False),
        sa.Column("data", sa.Text(), server_default="", nullable=False),
        sa.Column("special_data", sa.Boolean(), nullable=False),
        sa.Column("criminal_data", sa.Boolean(), nullable=False),
        sa.Column("legal_basis", sa.Text(), nullable=True),
        sa.Column("basis_detail", sa.Text(), server_default="", nullable=False),
        sa.Column("special_basis", sa.Text(), nullable=True),
        sa.Column("recipients", sa.Text(), server_default="", nullable=False),
        sa.Column("transfers", sa.Text(), server_default="", nullable=False),
        sa.Column("safeguard", sa.Text(), nullable=True),
        sa.Column("retention", sa.Text(), server_default="", nullable=False),
        sa.Column("security", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "supplier_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "role = 'controller' OR btrim(others) <> ''",
            name=op.f("ck_processing_activity_versions_others_when_needed"),
        ),
        sa.CheckConstraint(
            "role = 'processor' OR legal_basis IS NOT NULL",
            name=op.f("ck_processing_activity_versions_basis_when_needed"),
        ),
        sa.CheckConstraint(
            "role IN ('controller', 'joint', 'processor')",
            name=op.f("ck_processing_activity_versions_role"),
        ),
        sa.CheckConstraint(
            "length(basis_detail) <= 1000",
            name=op.f("ck_processing_activity_versions_basis_detail_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 200",
            name=op.f("ck_processing_activity_versions_name_length"),
        ),
        sa.CheckConstraint(
            "length(btrim(purpose)) BETWEEN 1 AND 2000",
            name=op.f("ck_processing_activity_versions_purpose_length"),
        ),
        sa.CheckConstraint(
            "length(data) <= 2000", name=op.f("ck_processing_activity_versions_data_length")
        ),
        sa.CheckConstraint(
            "length(others) <= 1000", name=op.f("ck_processing_activity_versions_others_length")
        ),
        sa.CheckConstraint(
            "length(people) <= 1000", name=op.f("ck_processing_activity_versions_people_length")
        ),
        sa.CheckConstraint(
            "length(recipients) <= 2000",
            name=op.f("ck_processing_activity_versions_recipients_length"),
        ),
        sa.CheckConstraint(
            "length(retention) <= 1000",
            name=op.f("ck_processing_activity_versions_retention_length"),
        ),
        sa.CheckConstraint(
            "length(security) <= 2000", name=op.f("ck_processing_activity_versions_security_length")
        ),
        sa.CheckConstraint(
            "length(transfers) <= 1000",
            name=op.f("ck_processing_activity_versions_transfers_length"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "activity_id"],
            ["processing_activities.organization_id", "processing_activities.id"],
            name=op.f(
                "fk_processing_activity_versions_organization_id_activity_id_processing_activities"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_processing_activity_versions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_processing_activity_versions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_processing_activity_versions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_processing_activity_versions_latest",
        "processing_activity_versions",
        ["organization_id", "activity_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_processing_activity_versions_organization_id"),
        "processing_activity_versions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "impact_decisions",
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("decided_on", sa.Date(), nullable=False),
        sa.Column("next_review_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('proceed', 'consult', 'stop')", name=op.f("ck_impact_decisions_outcome")
        ),
        sa.CheckConstraint(
            "length(btrim(reasoning)) BETWEEN 1 AND 2000",
            name=op.f("ck_impact_decisions_reasoning_length"),
        ),
        sa.CheckConstraint(
            "next_review_on IS NULL OR next_review_on > decided_on",
            name=op.f("ck_impact_decisions_dates_in_order"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["impact_assessments.organization_id", "impact_assessments.id"],
            name=op.f("fk_impact_decisions_organization_id_assessment_id_impact_assessments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_impact_decisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_decisions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_impact_decisions_organization_id_id")
        ),
    )
    op.create_index(
        "ix_impact_decisions_latest",
        "impact_decisions",
        ["organization_id", "assessment_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_impact_decisions_organization_id"),
        "impact_decisions",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "privacy_request_updates",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("happened_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(kind = 'answered') = (outcome IS NOT NULL)",
            name=op.f("ck_privacy_request_updates_answer_has_outcome"),
        ),
        sa.CheckConstraint(
            "(kind = 'extended') = (due_on IS NOT NULL)",
            name=op.f("ck_privacy_request_updates_extension_has_due"),
        ),
        sa.CheckConstraint(
            "btrim(note) <> '' OR kind IN ('identity_asked', 'identity_confirmed')"
            " OR outcome = 'granted'",
            name=op.f("ck_privacy_request_updates_note_when_needed"),
        ),
        sa.CheckConstraint(
            "kind IN ('note', 'identity_asked', 'identity_confirmed', 'extended', 'answered')",
            name=op.f("ck_privacy_request_updates_kind"),
        ),
        sa.CheckConstraint(
            "outcome IN ('granted', 'partial', 'refused', 'no_data', 'forwarded')",
            name=op.f("ck_privacy_request_updates_outcome"),
        ),
        sa.CheckConstraint(
            "length(note) <= 2000", name=op.f("ck_privacy_request_updates_note_length")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "request_id"],
            ["privacy_requests.organization_id", "privacy_requests.id"],
            name=op.f("fk_privacy_request_updates_organization_id_request_id_privacy_requests"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_privacy_request_updates_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_privacy_request_updates")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_privacy_request_updates_organization_id_id")
        ),
    )
    op.create_index(
        op.f("ix_privacy_request_updates_organization_id"),
        "privacy_request_updates",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_privacy_request_updates_request",
        "privacy_request_updates",
        ["organization_id", "request_id"],
        unique=False,
    )
    op.create_index(
        "uq_privacy_request_updates_once",
        "privacy_request_updates",
        ["organization_id", "request_id", "kind"],
        unique=True,
        postgresql_where=sa.text("kind IN ('extended', 'answered')"),
    )
    op.create_table(
        "supplier_processing",
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column(
            "terms",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("subcontracting", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "role = 'processor' OR (cardinality(terms) = 0 AND subcontracting IS NULL)",
            name=op.f("ck_supplier_processing_terms_for_processors"),
        ),
        sa.CheckConstraint(
            "role IN ('processor', 'controller', 'joint')", name=op.f("ck_supplier_processing_role")
        ),
        sa.CheckConstraint(
            "subcontracting IN ('specific', 'general', 'none')",
            name=op.f("ck_supplier_processing_subcontracting"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["supplier_documents.organization_id", "supplier_documents.id"],
            name=op.f("fk_supplier_processing_organization_id_document_id_supplier_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_supplier_processing_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_supplier_processing_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_processing")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_supplier_processing_organization_id_id")
        ),
    )
    op.create_index(
        "ix_supplier_processing_latest",
        "supplier_processing",
        ["organization_id", "supplier_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_processing_organization_id"),
        "supplier_processing",
        ["organization_id"],
        unique=False,
    )
    for table in TABLES:
        for statement in rls_v1.tenant_rls(table):
            op.execute(statement)
        op.execute(rls_v1.grant(table, "SELECT", "INSERT"))  # append-only


def downgrade() -> None:
    raise NotImplementedError("Forward-only migrations: roll back with a new migration")
