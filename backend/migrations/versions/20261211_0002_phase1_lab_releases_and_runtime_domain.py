"""Phase 1 additive Web VAPT release and runtime domain tables.

Revision ID: 20261211_0002
Revises: 20261211_0001
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211_0002"
down_revision = "20261211_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lab_releases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lab_id", sa.Integer(), sa.ForeignKey("labs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_version", sa.String(length=64), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("manifest_snapshot", sa.Text(), nullable=False),
        sa.Column("experience_mode", sa.String(length=32), nullable=False),
        sa.Column("public_access", sa.String(length=32), nullable=False, server_default="authenticated"),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("lab_id", "release_version", name="uq_lab_release_version"),
        sa.UniqueConstraint("manifest_digest", name="uq_lab_release_manifest_digest"),
        sa.CheckConstraint("lifecycle_status in ('draft','published','archived')", name="ck_lab_release_status"),
    )
    op.create_index("ix_lab_releases_lab_id", "lab_releases", ["lab_id"], unique=False)
    op.create_index("ix_lab_releases_manifest_digest", "lab_releases", ["manifest_digest"], unique=False)
    op.create_index("ix_lab_releases_experience_mode", "lab_releases", ["experience_mode"], unique=False)
    op.create_index("ix_lab_releases_lifecycle_status", "lab_releases", ["lifecycle_status"], unique=False)

    with op.batch_alter_table("lab_sessions", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column(
                "release_id",
                sa.Integer(),
                sa.ForeignKey(
                    "lab_releases.id",
                    name="fk_lab_sessions_release_id",
                    ondelete="RESTRICT",
                ),
                nullable=True,
            )
        )
    op.create_index("ix_lab_sessions_release_id", "lab_sessions", ["release_id"], unique=False)

    op.create_table(
        "lab_target_specs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("release_id", sa.Integer(), sa.ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_key", sa.String(length=64), nullable=False),
        sa.Column("image_reference", sa.String(length=512), nullable=False),
        sa.Column("image_digest", sa.String(length=71), nullable=False),
        sa.Column("internal_port", sa.Integer(), nullable=False),
        sa.Column("health_check", sa.JSON(), nullable=False),
        sa.Column("startup_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("release_id", "service_key", name="uq_lab_target_service"),
        sa.CheckConstraint("internal_port between 1 and 65535", name="ck_lab_target_port"),
    )
    op.create_index("ix_lab_target_specs_release_id", "lab_target_specs", ["release_id"], unique=False)

    op.create_table(
        "lab_scope_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("release_id", sa.Integer(), sa.ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_key", sa.String(length=64), nullable=False),
        sa.Column("host_alias", sa.String(length=255), nullable=False),
        sa.Column("ports", sa.JSON(), nullable=False),
        sa.Column("allowed_paths", sa.JSON(), nullable=False),
        sa.UniqueConstraint("release_id", "service_key", "host_alias", name="uq_lab_scope_asset"),
    )
    op.create_index("ix_lab_scope_entries_release_id", "lab_scope_entries", ["release_id"], unique=False)

    op.create_table(
        "lab_objectives",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("release_id", sa.Integer(), sa.ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("objective_key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("visibility", sa.String(length=16), nullable=False, server_default="visible"),
        sa.Column("validator_id", sa.String(length=128), nullable=False),
        sa.Column("validator_version", sa.String(length=32), nullable=False),
        sa.Column("validator_config", sa.JSON(), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("release_id", "objective_key", name="uq_lab_objective_key"),
        sa.CheckConstraint("points >= 0", name="ck_lab_objective_points"),
    )
    op.create_index("ix_lab_objectives_release_id", "lab_objectives", ["release_id"], unique=False)

    op.create_table(
        "lab_hints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("release_id", sa.Integer(), sa.ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("objective_id", sa.Integer(), sa.ForeignKey("lab_objectives.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hint_key", sa.String(length=64), nullable=False),
        sa.Column("tier", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("cost_points", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("release_id", "hint_key", name="uq_lab_hint_key"),
        sa.UniqueConstraint("objective_id", "tier", name="uq_lab_hint_objective_tier"),
        sa.CheckConstraint("tier between 1 and 5", name="ck_lab_hint_tier"),
    )
    op.create_index("ix_lab_hints_release_id", "lab_hints", ["release_id"], unique=False)
    op.create_index("ix_lab_hints_objective_id", "lab_hints", ["objective_id"], unique=False)

    op.create_table(
        "lab_environments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_id", sa.String(length=128), nullable=True),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="not_created"),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("readiness_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("destroyed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("session_id", name="uq_lab_environment_session"),
    )
    op.create_index("ix_lab_environments_session_id", "lab_environments", ["session_id"], unique=True)
    op.create_index("ix_lab_environments_lifecycle_status", "lab_environments", ["lifecycle_status"], unique=False)

    op.create_table(
        "lab_operations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment_id", sa.Integer(), sa.ForeignKey("lab_environments.id", ondelete="CASCADE"), nullable=True),
        sa.Column("operation_type", sa.String(length=32), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("leased_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sanitized_error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("idempotency_key", name="uq_lab_operation_idempotency"),
        sa.CheckConstraint("operation_type in ('provision','start','stop','reset','destroy','health_check')", name="ck_lab_operation_type"),
        sa.CheckConstraint("retry_count >= 0", name="ck_lab_operation_retry"),
    )
    op.create_index("ix_lab_operations_session_id", "lab_operations", ["session_id"], unique=False)
    op.create_index("ix_lab_operations_environment_id", "lab_operations", ["environment_id"], unique=False)
    op.create_index("ix_lab_operations_lifecycle_status", "lab_operations", ["lifecycle_status"], unique=False)

    op.create_table(
        "lab_objective_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("objective_id", sa.Integer(), sa.ForeignKey("lab_objectives.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("validator_result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("session_id", "objective_id", "attempt", name="uq_lab_objective_progress_attempt"),
        sa.CheckConstraint("attempt >= 1", name="ck_lab_objective_attempt"),
    )
    op.create_index("ix_lab_objective_progress_session_id", "lab_objective_progress", ["session_id"], unique=False)
    op.create_index("ix_lab_objective_progress_objective_id", "lab_objective_progress", ["objective_id"], unique=False)
    op.create_index("ix_lab_objective_progress_lifecycle_status", "lab_objective_progress", ["lifecycle_status"], unique=False)

    op.create_table(
        "lab_findings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("lab_submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("affected_asset", sa.String(length=255), nullable=True),
        sa.Column("impact", sa.Text(), nullable=True),
        sa.Column("remediation", sa.Text(), nullable=True),
        sa.Column("evaluation_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("severity in ('informational','low','medium','high','critical')", name="ck_lab_finding_severity"),
    )
    op.create_index("ix_lab_findings_session_id", "lab_findings", ["session_id"], unique=False)
    op.create_index("ix_lab_findings_submission_id", "lab_findings", ["submission_id"], unique=False)
    op.create_index("ix_lab_findings_evaluation_status", "lab_findings", ["evaluation_status"], unique=False)

    op.create_table(
        "lab_evidence",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.Integer(), sa.ForeignKey("lab_findings.id", ondelete="CASCADE"), nullable=True),
        sa.Column("evidence_type", sa.String(length=32), nullable=False),
        sa.Column("private_storage_key", sa.String(length=512), nullable=False),
        sa.Column("sha256_digest", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_lab_evidence_session_id", "lab_evidence", ["session_id"], unique=False)
    op.create_index("ix_lab_evidence_finding_id", "lab_evidence", ["finding_id"], unique=False)

    op.create_table(
        "lab_session_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment_id", sa.Integer(), sa.ForeignKey("lab_environments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("event_payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_lab_session_events_session_id", "lab_session_events", ["session_id"], unique=False)
    op.create_index("ix_lab_session_events_environment_id", "lab_session_events", ["environment_id"], unique=False)
    op.create_index("ix_lab_session_events_event_type", "lab_session_events", ["event_type"], unique=False)


def downgrade() -> None:
    raise RuntimeError(
        "Phase 1 migration is intentionally forward-only. "
        "Archived releases and historical session references must not be destructively downgraded."
    )
