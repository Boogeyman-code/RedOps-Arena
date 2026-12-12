import hashlib
import hmac
import importlib.util
import base64
from pathlib import Path
import shutil
import sqlite3
import tempfile

from alembic import command
from alembic.config import Config

import pytest
from fastapi.testclient import TestClient

from backend.config import settings
from backend.lab_engine.manifest import LabManifest
from backend.lab_engine.services.lab_service import (
    create_draft_release,
    delete_lab_evidence,
    learner_visible_release,
    publish_release,
    submit_lab_challenge,
    submit_lab_evidence,
    submit_lab_finding,
)
from backend.models.lab import Lab, LabEvidence, LabFinding, LabSession
from backend.models.user import User
from backend.security import hash_password


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LAB_ROOT = PROJECT_ROOT / "labs" / "web"


def load_app(directory_name: str):
    app_path = LAB_ROOT / directory_name / "app.py"
    spec = importlib.util.spec_from_file_location(
        f"phase5_{directory_name.replace('-', '_')}",
        app_path,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.app


@pytest.mark.parametrize(
    "directory_name",
    [
        "sql-injection",
        "reflected-stored-xss",
        "idor-access-control",
        "auth-session",
        "file-upload",
    ],
)
def test_phase5_manifest_is_strict_and_valid(directory_name):
    manifest_path = LAB_ROOT / directory_name / "manifest.json"
    import json

    manifest = LabManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    assert manifest.education.instructions
    assert manifest.objectives
    assert manifest.resource_limits.egress_allowed is False
    assert manifest.registered_validators[0].validator_id == "session_flag"


def test_phase5_catalog_loads_exactly_five_labs():
    import sys

    sys.path.insert(0, str(PROJECT_ROOT))
    from labs.web.catalog import load_phase5_catalog

    catalog = load_phase5_catalog()
    assert len(catalog) == 5
    assert len({manifest.lab.slug for manifest in catalog}) == 5


def test_phase5_sql_injection_app_is_reproducible():
    app = load_app("sql-injection")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        normal = client.get("/products", params={"search": "Laptop"})
        assert normal.status_code == 200
        assert b"Laptop" in normal.content
        altered = client.get("/products", params={"search": "' OR 1=1 --"})
        assert altered.status_code == 200


def test_phase5_xss_app_reflected_and_stored():
    app = load_app("reflected-stored-xss")
    with TestClient(app) as client:
        reflected = client.get("/search", params={"q": "<svg onload=alert(1)>"})
        assert b"<svg onload=alert(1)>" in reflected.content
        submitted = client.post(
            "/comments",
            data={"comment": "<script>alert(1)</script>"},
        )
        assert b"<script>alert(1)</script>" in submitted.content


def test_phase5_idor_app_requires_no_token_and_exposes_objects():
    app = load_app("idor-access-control")
    with TestClient(app) as client:
        assert client.get("/api/users/1").status_code == 200
        assert client.get("/api/orders/102").status_code == 200
        assert client.get("/api/orders/999").status_code == 404


def test_phase5_auth_app_login_reset_and_cookie():
    app = load_app("auth-session")
    with TestClient(app) as client:
        login = client.post(
            "/login",
            json={"username": "alice", "password": "password"},
        )
        assert login.status_code == 200
        assert "lab_session" in login.cookies
        reset = client.post(
            "/reset/request",
            json={"username": "alice"},
        )
        assert reset.status_code == 200
        assert reset.json()["code"] == "123456"
        confirm = client.post(
            "/reset/confirm",
            json={
                "username": "alice",
                "code": "123456",
                "new_password": "changed",
            },
        )
        assert confirm.status_code == 200


def test_phase5_upload_app_accepts_and_serves_test_file():
    app = load_app("file-upload")
    with TestClient(app) as client:
        upload = client.post(
            "/upload",
            files={"file": ("test.txt", b"hello lab", "text/plain")},
        )
        assert upload.status_code == 200
        assert upload.json()["name"] == "test.txt"
        download = client.get("/files/test.txt")
        assert download.status_code == 200


def create_phase5_release(db_session, slug="phase5-sql-injection"):
    lab = Lab(
        slug=slug,
        title="Phase 5 Test Lab",
        description="A realistic deliberately vulnerable test lab.",
        status="draft",
    )
    db_session.add(lab)
    db_session.commit()
    db_session.refresh(lab)
    manifest_path = LAB_ROOT / "sql-injection" / "manifest.json"
    import json

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["lab"]["slug"] = slug
    release = create_draft_release(db_session, lab.id, manifest)
    lab.status = "published"
    db_session.commit()
    return lab, publish_release(db_session, release.id)


def test_phase5_evidence_owner_validation_and_private_storage(db_session):
    user = User(
        username="phase5_owner",
        email="phase5_owner@example.com",
        password_hash="test-only-placeholder",
    )
    other = User(
        username="phase5_other",
        email="phase5_other@example.com",
        password_hash="test-only-placeholder",
    )
    db_session.add_all([user, other])
    db_session.commit()
    lab, release = create_phase5_release(db_session)
    session = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(session)
    db_session.commit()

    finding = submit_lab_finding(
        db_session,
        user.id,
        session.id,
        "SQL Injection",
        "The product search altered the SQL query.",
        "high",
        affected_asset="/products",
        impact="Unauthorized result disclosure",
        remediation="Use parameterized SQL.",
        reproduction_steps="Send a quoted search expression.",
    )
    evidence = submit_lab_evidence(
        db_session,
        user.id,
        session.id,
        "http_request",
        "GET /products?search=%27+OR+1%3D1+-- HTTP/1.1",
        "text/plain",
        finding.id,
    )
    assert evidence.private_storage_key.startswith("private/sessions/")
    assert evidence.sha256_digest == hashlib.sha256(
        evidence.content_text.encode("utf-8")
    ).hexdigest()

    with pytest.raises(Exception):
        submit_lab_evidence(
            db_session,
            other.id,
            session.id,
            "text",
            "Unauthorized",
        )

    with pytest.raises(ValueError, match="control"):
        submit_lab_evidence(
            db_session,
            user.id,
            session.id,
            "text",
            "bad\x00evidence",
        )

    with pytest.raises(ValueError, match="64 KiB"):
        submit_lab_evidence(
            db_session,
            user.id,
            session.id,
            "text",
            "A" * 65537,
        )


def test_phase5_binary_evidence_storage_and_delete(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "evidence_dir", tmp_path)
    user = User(
        username="phase5_file_owner",
        email="phase5_file_owner@example.com",
        password_hash="test-only-placeholder",
    )
    db_session.add(user)
    db_session.commit()
    lab, release = create_phase5_release(db_session)
    session = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(session)
    db_session.commit()

    payload = b"\x89PNG\r\n\x1a\nbinary-evidence"
    evidence = submit_lab_evidence(
        db_session,
        user.id,
        session.id,
        "file",
        base64.b64encode(payload).decode("ascii"),
        "image/png",
    )
    storage_path = tmp_path / Path(*evidence.private_storage_key.split("/"))
    assert storage_path.read_bytes() == payload
    assert evidence.sha256_digest == hashlib.sha256(payload).hexdigest()
    assert evidence.byte_size == len(payload)

    delete_lab_evidence(
        db_session,
        user.id,
        session.id,
        evidence.id,
    )
    assert not storage_path.exists()
    assert db_session.get(LabEvidence, evidence.id) is None


def test_phase5_session_flag_validation_and_hidden_data(db_session):
    user = User(
        username="phase5_flag_user",
        email="phase5_flag@example.com",
        password_hash="test-only-placeholder",
    )
    db_session.add(user)
    db_session.commit()
    lab, release = create_phase5_release(db_session)
    session = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(session)
    db_session.commit()

    payload = f"redops:sqli:{session.id}".encode("utf-8")
    expected = "REDOPS-" + hmac.new(
        settings.secret_key.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()[:20].upper()
    progress = submit_lab_challenge(
        db_session,
        user.id,
        session.id,
        "demonstrate_sqli",
        expected,
    )
    assert progress.lifecycle_status == "pass"
    assert progress.score == 100

    wrong = submit_lab_challenge(
        db_session,
        user.id,
        session.id,
        "demonstrate_sqli",
        "REDOPS-WRONG-FLAG",
    )
    assert wrong.lifecycle_status == "fail"

    learner = learner_visible_release(release)
    assert "education" in learner
    assert "session_flag" not in str(learner)
    assert "validator_id" not in str(learner)


def test_phase5_evidence_and_challenge_api_owner_bound(client, db_session):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    register = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={
            "username": "phase5_api_user",
            "email": "phase5_api@example.com",
            "password": "phase5-api-password",
        },
    )
    assert register.status_code == 201
    user_id = register.json()["user"]["id"]

    user = db_session.get(User, user_id)
    lab, release = create_phase5_release(
        db_session,
        slug="phase5-api-sql-injection",
    )
    session = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(session)
    db_session.commit()
    db_session.refresh(session)

    csrf = register.json()["csrf_token"]
    finding = client.post(
        f"/api/labs/sessions/{session.id}/findings",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "SQL Injection finding",
            "description": "The product search parameter alters SQL behavior.",
            "severity": "high",
            "affected_asset": "/products",
            "impact": "Unauthorized database result disclosure",
            "remediation": "Use bound parameters.",
            "reproduction_steps": "Alter the search expression.",
        },
    )
    assert finding.status_code == 201
    finding_id = finding.json()["id"]

    evidence = client.post(
        f"/api/labs/sessions/{session.id}/evidence",
        headers={"X-CSRF-Token": csrf},
        json={
            "finding_id": finding_id,
            "evidence_type": "http_request",
            "content": "GET /products?search=%27+OR+1%3D1+-- HTTP/1.1",
            "content_type": "text/plain",
        },
    )
    assert evidence.status_code == 201
    assert "private_storage_key" not in evidence.json()
    assert "content_text" not in evidence.json()

    payload = f"redops:sqli:{session.id}".encode("utf-8")
    flag = "REDOPS-" + hmac.new(
        settings.secret_key.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()[:20].upper()
    challenge = client.post(
        f"/api/labs/sessions/{session.id}/objectives/demonstrate_sqli/challenge",
        headers={"X-CSRF-Token": csrf},
        json={"flag": flag},
    )
    assert challenge.status_code == 200
    assert challenge.json()["status"] == "pass"

    list_response = client.get(
        f"/api/labs/sessions/{session.id}/findings"
    )
    assert list_response.status_code == 200
    assert list_response.json()[0]["id"] == finding_id


def test_phase5_migration_preserves_disposable_database():
    import tempfile

    project_root = PROJECT_ROOT
    original_database = project_root / "database" / "redops.db"
    original_hash = hashlib.sha256(original_database.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "phase5-migration.db"
        shutil.copy2(original_database, disposable)

        connection = sqlite3.connect(disposable)
        before_users = connection.execute(
            "SELECT * FROM users ORDER BY id"
        ).fetchall()
        before_labs = connection.execute(
            "SELECT * FROM labs ORDER BY id"
        ).fetchall()
        before_sessions = connection.execute(
            "SELECT * FROM lab_sessions ORDER BY id"
        ).fetchall()
        before_submissions = connection.execute(
            "SELECT * FROM lab_submissions ORDER BY id"
        ).fetchall()
        connection.close()

        old_database_url = settings.database_url
        settings.database_url = f"sqlite:///{disposable.as_posix()}"
        try:
            config = Config(str(project_root / "alembic.ini"))
            command.upgrade(config, "head")
        finally:
            settings.database_url = old_database_url

        connection = sqlite3.connect(disposable)
        after_users = connection.execute(
            "SELECT * FROM users ORDER BY id"
        ).fetchall()
        after_labs = connection.execute(
            "SELECT * FROM labs ORDER BY id"
        ).fetchall()
        after_sessions = connection.execute(
            "SELECT * FROM lab_sessions ORDER BY id"
        ).fetchall()
        after_submissions = connection.execute(
            "SELECT * FROM lab_submissions ORDER BY id"
        ).fetchall()
        evidence_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(lab_evidence)").fetchall()
        }
        finding_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(lab_findings)").fetchall()
        }
        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        connection.close()

        assert after_users == before_users
        assert after_labs == before_labs
        assert after_submissions == before_submissions
        for before_row, after_row in zip(before_sessions, after_sessions):
            assert before_row == after_row[:len(before_row)]
        assert "content_text" in evidence_columns
        assert "reproduction_steps" in finding_columns
        assert foreign_key_violations == []

    assert hashlib.sha256(original_database.read_bytes()).hexdigest() == original_hash
