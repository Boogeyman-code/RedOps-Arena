"""Repair the lab_sessions release reference and active-session index.

Revision ID: 20261212_0006
Revises: 20261211_0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20261212_0006"
down_revision = "20261211_0005"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> dict[str, dict]:
    inspector = inspect(op.get_bind())
    return {
        column["name"]: column
        for column in inspector.get_columns(table_name)
    }


def _foreign_keys(table_name: str) -> list[dict]:
    return inspect(op.get_bind()).get_foreign_keys(table_name)


def _indexes(table_name: str) -> dict[str, dict]:
    return {
        index["name"]: index
        for index in inspect(op.get_bind()).get_indexes(table_name)
        if index.get("name")
    }


def _release_foreign_key_is_correct(foreign_keys: list[dict]) -> bool:
    for foreign_key in foreign_keys:
        constrained = foreign_key.get("constrained_columns") or []
        referred = foreign_key.get("referred_columns") or []
        if constrained == ["release_id"] and referred == ["id"]:
            if foreign_key.get("referred_table") != "lab_releases":
                return False
            ondelete = (foreign_key.get("options") or {}).get("ondelete")
            if str(ondelete).upper() != "RESTRICT":
                return False
            name = foreign_key.get("name")
            if name not in (None, "fk_lab_sessions_release_id"):
                raise RuntimeError(
                    "Unexpected foreign-key name on lab_sessions.release_id. "
                    "Safe repair was not attempted."
                )
            return True
    return False


def _unexpected_release_foreign_key(foreign_keys: list[dict]) -> bool:
    for foreign_key in foreign_keys:
        constrained = foreign_key.get("constrained_columns") or []
        if "release_id" in constrained:
            return True
    return False


def _index_definition_is_release(index: dict) -> bool:
    if not index:
        return False
    return (
        list(index["column_names"]) == ["release_id"]
        and bool(index.get("unique")) is False
    )


def _index_sql(index_name: str) -> str | None:
    row = op.get_bind().execute(
        sa.text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'index' AND name = :name"
        ),
        {"name": index_name},
    ).fetchone()
    return row[0] if row else None


def _active_index_is_correct(index: dict) -> bool:
    if not index:
        return False
    if bool(index.get("unique")) is not True:
        raise RuntimeError(
            "Existing uq_active_lab_session_release index is not unique. "
            "Safe repair was not attempted."
        )
    if list(index.get("column_names") or []) != ["user_id", "lab_id", "release_id"]:
        raise RuntimeError(
            "Existing uq_active_lab_session_release index has unexpected columns. "
            "Safe repair was not attempted."
        )
    sql = _index_sql("uq_active_lab_session_release")
    if not sql:
        raise RuntimeError(
            "Could not verify uq_active_lab_session_release definition. "
            "Safe repair was not attempted."
        )
    normalized = " ".join(sql.upper().split())
    required = (
        "CREATE UNIQUE INDEX UQ_ACTIVE_LAB_SESSION_RELEASE "
        "ON LAB_SESSIONS (USER_ID, LAB_ID, RELEASE_ID)"
        " WHERE STATUS = 'ACTIVE' AND RELEASE_ID IS NOT NULL"
    )
    if normalized != required:
        raise RuntimeError(
            "Existing uq_active_lab_session_release index has an unexpected "
            "partial-index definition. Safe repair was not attempted."
        )
    return True


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect != "sqlite":
        raise RuntimeError(
            "Migration 20261212_0006 is a guarded SQLite repair migration."
        )

    inspector = inspect(bind)
    if "lab_sessions" not in inspector.get_table_names():
        raise RuntimeError(
            "Cannot repair lab_sessions: table is missing."
        )
    if "lab_releases" not in inspector.get_table_names():
        raise RuntimeError(
            "Cannot repair lab_sessions.release_id: lab_releases table is missing."
        )

    columns = _columns("lab_sessions")
    release_id = columns.get("release_id")
    foreign_keys = _foreign_keys("lab_sessions")

    if release_id is not None:
        column_type = str(release_id["type"]).upper()
        if "INT" not in column_type:
            raise RuntimeError(
                "Existing lab_sessions.release_id has an unexpected type. "
                "Safe repair was not attempted."
            )
        if release_id["nullable"] is not True:
            raise RuntimeError(
                "Existing lab_sessions.release_id is not nullable. "
                "Historical sessions require NULL release_id support."
            )

    correct_foreign_key = _release_foreign_key_is_correct(foreign_keys)
    unexpected_foreign_key = _unexpected_release_foreign_key(foreign_keys)

    if release_id is None:
        if unexpected_foreign_key:
            raise RuntimeError(
                "lab_sessions has a release_id foreign key but no release_id column. "
                "Safe repair was not attempted."
            )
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
    elif not correct_foreign_key:
        if unexpected_foreign_key:
            raise RuntimeError(
                "lab_sessions.release_id has an unexpected foreign key. "
                "Safe repair was not attempted."
            )
        with op.batch_alter_table("lab_sessions", recreate="always") as batch_op:
            batch_op.create_foreign_key(
                "fk_lab_sessions_release_id",
                "lab_releases",
                ["release_id"],
                ["id"],
                ondelete="RESTRICT",
            )

    indexes = _indexes("lab_sessions")

    release_index = indexes.get("ix_lab_sessions_release_id")
    if release_index is not None:
        if not _index_definition_is_release(release_index):
            raise RuntimeError(
                "Existing ix_lab_sessions_release_id index has an unexpected "
                "definition. Safe repair was not attempted."
            )
    else:
        op.create_index(
            "ix_lab_sessions_release_id",
            "lab_sessions",
            ["release_id"],
            unique=False,
        )

    active_index = indexes.get("uq_active_lab_session_release")
    if active_index is not None:
        _active_index_is_correct(active_index)
    else:
        op.create_index(
            "uq_active_lab_session_release",
            "lab_sessions",
            ["user_id", "lab_id", "release_id"],
            unique=True,
            sqlite_where=sa.text(
                "status = 'active' AND release_id IS NOT NULL"
            ),
        )

def downgrade() -> None:
    raise RuntimeError(
        "Migration 20261212_0006 is intentionally forward-only. "
        "Do not remove historical lab session release compatibility."
    )
