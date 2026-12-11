"""Add SQLite protection against duplicate active released sessions.

Revision ID: 20261211_0003
Revises: 20261211_0002
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211_0003"
down_revision = "20261211_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_active_lab_session_release",
        "lab_sessions",
        ["user_id", "lab_id", "release_id"],
        unique=True,
        sqlite_where=sa.text("status = 'active' AND release_id IS NOT NULL"),
    )


def downgrade() -> None:
    raise RuntimeError(
        "Phase 2 migration is intentionally forward-only. "
        "Active-session uniqueness must not be removed while lifecycle operations are in use."
    )
