"""Safely baseline existing tables and add server-side authentication sessions.

Revision ID: 20261211_0001
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20261211_0001"
down_revision = None
branch_labels = None
depends_on = None


def _create_if_missing(name: str, *columns: sa.Column) -> None:
    if name not in inspect(op.get_bind()).get_table_names():
        op.create_table(name, *columns)


def _verify_existing_columns(name: str, expected: set[str]) -> None:
    inspector = inspect(op.get_bind())
    if name not in inspector.get_table_names():
        return
    actual = {column["name"] for column in inspector.get_columns(name)}
    missing = expected - actual
    if missing:
        missing_names = ", ".join(sorted(missing))
        raise RuntimeError(
            f"Existing table '{name}' is missing expected columns: {missing_names}. "
            "No automatic alteration was attempted."
        )


def upgrade() -> None:
    _create_if_missing(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False, unique=True),
        sa.Column("email", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False, server_default=sa.text("'student'")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    _verify_existing_columns(
        "users",
        {"id", "username", "email", "password_hash", "role", "created_at"},
    )

    _create_if_missing(
        "labs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(), nullable=False, unique=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("difficulty", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    _verify_existing_columns(
        "labs",
        {"id", "slug", "title", "description", "category", "difficulty", "status", "created_at"},
    )

    _create_if_missing(
        "lab_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("lab_id", sa.Integer(), sa.ForeignKey("labs.id"), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default=sa.text("'active'")),
        sa.Column("started_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("completed_at", sa.DateTime()),
    )
    _verify_existing_columns(
        "lab_sessions",
        {"id", "user_id", "lab_id", "status", "started_at", "completed_at"},
    )

    _create_if_missing(
        "lab_submissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("lab_sessions.id"), nullable=False),
        sa.Column("submission_type", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text()),
        sa.Column("is_correct", sa.Boolean()),
        sa.Column("feedback", sa.Text()),
        sa.Column("submitted_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    _verify_existing_columns(
        "lab_submissions",
        {"id", "session_id", "submission_type", "content", "evidence", "is_correct", "feedback", "submitted_at"},
    )

    _create_if_missing(
        "auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime()),
    )
    _verify_existing_columns(
        "auth_sessions",
        {"id", "user_id", "token_hash", "created_at", "expires_at", "revoked_at"},
    )

    existing_indexes = {
        (index["name"], index["column_names"][0])
        for index in inspect(op.get_bind()).get_indexes("auth_sessions")
        if index["column_names"]
    }
    for index_name, column_name in (
        ("ix_auth_sessions_user_id", "user_id"),
        ("ix_auth_sessions_token_hash", "token_hash"),
        ("ix_auth_sessions_expires_at", "expires_at"),
    ):
        if (index_name, column_name) not in existing_indexes:
            op.create_index(index_name, "auth_sessions", [column_name], unique=column_name == "token_hash")


def downgrade() -> None:
    raise RuntimeError(
        "This baseline migration is intentionally non-destructive. "
        "Use a reviewed forward migration; do not drop existing user or lab data."
    )
