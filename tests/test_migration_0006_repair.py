import hashlib
import shutil
import sqlite3
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
import importlib
from sqlalchemy import create_engine
import pytest

from backend.config import settings


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_DATABASE = PROJECT_ROOT / "database" / "redops.db"


def _snapshot(connection: sqlite3.Connection) -> dict[str, list[tuple]]:
    return {
        table: connection.execute(
            f'SELECT * FROM "{table}" ORDER BY id'
        ).fetchall()
        for table in ("users", "labs", "lab_sessions", "lab_submissions")
    }


def _upgrade_disposable(copy_path: Path) -> None:
    old_database_url = settings.database_url
    settings.database_url = f"sqlite:///{copy_path.as_posix()}"
    try:
        config = Config(str(PROJECT_ROOT / "alembic.ini"))
        command.upgrade(config, "20261212_0006")
    finally:
        settings.database_url = old_database_url


def test_0006_repairs_disposable_copy_and_preserves_rows():
    original_hash = hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "migration-0006.db"
        shutil.copy2(ORIGINAL_DATABASE, disposable)

        connection = sqlite3.connect(disposable)
        before = _snapshot(connection)
        revision_before = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchall()
        session_columns_before = {
            row[1] for row in connection.execute(
                "PRAGMA table_info(lab_sessions)"
            ).fetchall()
        }
        connection.close()

        assert revision_before == [("20261211_0005",)]
        assert "release_id" not in session_columns_before

        _upgrade_disposable(disposable)

        connection = sqlite3.connect(disposable)
        after = _snapshot(connection)
        session_columns = {
            row[1]: row
            for row in connection.execute(
                "PRAGMA table_info(lab_sessions)"
            ).fetchall()
        }

        assert "release_id" in session_columns
        release_column = session_columns["release_id"]
        assert release_column[2].upper() == "INTEGER"
        assert release_column[3] == 0

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(lab_sessions)"
        ).fetchall()
        release_foreign_keys = [
            foreign_key
            for foreign_key in foreign_keys
            if foreign_key[3] == "release_id"
        ]
        assert len(release_foreign_keys) == 1
        release_foreign_key = release_foreign_keys[0]
        assert release_foreign_key[2] == "lab_releases"
        assert release_foreign_key[4] == "id"
        assert release_foreign_key[6] == "RESTRICT"

        indexes = {
            row[1]: row
            for row in connection.execute(
                "PRAGMA index_list(lab_sessions)"
            ).fetchall()
        }
        assert "ix_lab_sessions_release_id" in indexes
        assert indexes["ix_lab_sessions_release_id"][2] == 0

        assert "uq_active_lab_session_release" in indexes
        assert indexes["uq_active_lab_session_release"][2] == 1
        active_index_sql = connection.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'index' "
            "AND name = 'uq_active_lab_session_release'"
        ).fetchone()[0]
        normalized = " ".join(active_index_sql.upper().split())
        assert normalized == (
            "CREATE UNIQUE INDEX UQ_ACTIVE_LAB_SESSION_RELEASE "
            "ON LAB_SESSIONS (USER_ID, LAB_ID, RELEASE_ID)"
            " WHERE STATUS = 'ACTIVE' AND RELEASE_ID IS NOT NULL"
        )

        active_index_columns = connection.execute(
            "PRAGMA index_info(uq_active_lab_session_release)"
        ).fetchall()
        assert [row[2] for row in active_index_columns] == [
            "user_id",
            "lab_id",
            "release_id",
        ]

        release_index_columns = connection.execute(
            "PRAGMA index_info(ix_lab_sessions_release_id)"
        ).fetchall()
        assert [row[2] for row in release_index_columns] == ["release_id"]

        revision_after = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchall()
        assert revision_after == [("20261212_0006",)]

        assert after["users"] == before["users"]
        assert after["labs"] == before["labs"]
        assert after["lab_submissions"] == before["lab_submissions"]
        assert len(before["lab_sessions"]) == 4
        assert len(after["lab_sessions"]) == 4
        for before_row, after_row in zip(
            before["lab_sessions"],
            after["lab_sessions"],
        ):
            assert before_row == after_row[:len(before_row)]

        release_positions = [
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(lab_sessions)"
            ).fetchall()
        ]
        release_position = release_positions.index("release_id")
        assert all(
            row[release_position] is None
            for row in after["lab_sessions"]
        )

        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
        connection.close()

    assert hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest() == original_hash


def test_0006_is_noop_when_repair_elements_already_exist():
    original_hash = hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "migration-0006-idempotent.db"
        shutil.copy2(ORIGINAL_DATABASE, disposable)

        _upgrade_disposable(disposable)

        connection = sqlite3.connect(disposable)
        before = _snapshot(connection)
        revision = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchall()
        connection.close()
        assert revision == [("20261212_0006",)]

        old_database_url = settings.database_url
        settings.database_url = f"sqlite:///{disposable.as_posix()}"
        try:
            config = Config(str(PROJECT_ROOT / "alembic.ini"))
            command.upgrade(config, "head")
        finally:
            settings.database_url = old_database_url

        connection = sqlite3.connect(disposable)
        after = _snapshot(connection)
        assert after == before
        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
        connection.close()

    assert hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest() == original_hash


def test_0006_upgrade_function_is_noop_when_called_again():
    original_hash = hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "migration-0006-direct.db"
        shutil.copy2(ORIGINAL_DATABASE, disposable)
        _upgrade_disposable(disposable)

        engine = create_engine(f"sqlite:///{disposable.as_posix()}")
        sa_connection = engine.connect()
        raw_before_connection = sqlite3.connect(disposable)
        before = _snapshot(raw_before_connection)
        raw_before_connection.close()
        context = MigrationContext.configure(sa_connection)
        operations = Operations(context)

        migration = importlib.import_module(
            "backend.migrations.versions."
            "20261212_0006_repair_lab_session_schema"
        )
        migration.op = operations
        migration.upgrade()

        raw_connection = sqlite3.connect(disposable)
        after = _snapshot(raw_connection)
        assert after == before
        assert raw_connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
        assert raw_connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert (
            "20261212_0006"
            == raw_connection.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()[0]
        )
        raw_connection.close()
        sa_connection.close()
        engine.dispose()

    assert hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest() == original_hash


def test_0006_refuses_mismatched_active_session_index():
    original_hash = hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "migration-0006-mismatch.db"
        shutil.copy2(ORIGINAL_DATABASE, disposable)
        _upgrade_disposable(disposable)

        connection = sqlite3.connect(disposable)
        connection.execute(
            "DROP INDEX uq_active_lab_session_release"
        )
        connection.execute(
            "CREATE INDEX uq_active_lab_session_release "
            "ON lab_sessions (lab_id) "
            "WHERE status = 'active' AND release_id IS NULL"
        )
        connection.commit()
        connection.close()

        engine = create_engine(f"sqlite:///{disposable.as_posix()}")
        sa_connection = engine.connect()
        context = MigrationContext.configure(sa_connection)
        operations = Operations(context)
        migration = importlib.import_module(
            "backend.migrations.versions."
            "20261212_0006_repair_lab_session_schema"
        )
        migration.op = operations

        try:
            with pytest.raises(RuntimeError, match="not unique"):
                migration.upgrade()
        finally:
            sa_connection.close()
            engine.dispose()

    assert hashlib.sha256(ORIGINAL_DATABASE.read_bytes()).hexdigest() == original_hash
