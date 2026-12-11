"""Add atomic session lease extension count.

Revision ID: 20261211_0004
Revises: 20261211_0003
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211_0004"
down_revision = "20261211_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lab_environments",
        sa.Column(
            "lease_extension_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    with op.batch_alter_table("lab_environments") as batch_op:
        batch_op.create_check_constraint(
            "ck_lab_environment_extension_count",
            "lease_extension_count >= 0",
        )


def downgrade() -> None:
    raise RuntimeError(
        "Phase 3 migration is intentionally forward-only. "
        "Lease extension state must not be destructively removed."
    )
