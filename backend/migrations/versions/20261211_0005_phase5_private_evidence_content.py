"""Add private text evidence content for Phase 5 labs.

Revision ID: 20261211_0005
Revises: 20261211_0004
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211_0005"
down_revision = "20261211_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lab_evidence",
        sa.Column("content_text", sa.Text(), nullable=True),
    )
    op.add_column(
        "lab_findings",
        sa.Column("reproduction_steps", sa.Text(), nullable=True),
    )
    with op.batch_alter_table("lab_evidence") as batch_op:
        batch_op.create_check_constraint(
            "ck_lab_evidence_byte_size",
            "byte_size >= 0",
        )


def downgrade() -> None:
    raise RuntimeError(
        "Phase 5 migration is intentionally forward-only. "
        "Private evidence content must not be destructively removed."
    )
