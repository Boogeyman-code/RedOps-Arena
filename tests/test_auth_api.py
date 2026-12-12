from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy.orm import sessionmaker

from backend.models.auth_session import AuthSession
from backend.models.user import User
from backend.security import verify_password


def get_csrf_token(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_homepage_and_static_assets(client):
    homepage = client.get("/")
    stylesheet = client.get("/static/css/style.css")
    script = client.get("/static/js/script.js")

    assert homepage.status_code == 200
    assert "RedOps Arena" in homepage.text
    assert stylesheet.status_code == 200
    assert "auth-dialog" in stylesheet.text
    assert script.status_code == 200
    assert "/api/auth/me" in script.text


def test_security_headers_and_readiness(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def register(client, username="new_student", email="new_student@example.com"):
    csrf_token = get_csrf_token(client)
    return client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf_token},
        json={
            "username": username,
            "email": email,
            "password": "test-student-password-123"
        }
    )


def test_registration_creates_student_with_argon2_hash(client, db_session):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["username"] == "new_student"
    assert body["user"]["role"] == "student"
    assert "password_hash" not in body["user"]
    assert client.get("/api/auth/me").json()["id"] == body["user"]["id"]

    user = db_session.get(User, body["user"]["id"])
    assert user is not None
    assert user.password_hash.startswith("$argon2")
    assert verify_password(user.password_hash, "test-student-password-123")


def test_registration_requires_csrf_and_rejects_duplicate_account(client):
    csrf_token = get_csrf_token(client)
    payload = {
        "username": "duplicate_student",
        "email": "duplicate_student@example.com",
        "password": "test-student-password-123"
    }
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 403

    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf_token},
        json=payload
    )
    assert response.status_code == 201

    csrf_token = response.json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf_token},
        json=payload
    )
    assert response.status_code == 409


def test_login_logout_and_session_revocation(client):
    registration = register(client)
    assert registration.status_code == 201
    csrf_token = registration.json()["csrf_token"]

    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf_token},
        json={
            "identifier": "NEW_STUDENT",
            "password": "test-student-password-123"
        }
    )
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "new_student"
    assert "httponly" in response.headers["set-cookie"].lower()

    csrf_token = response.json()["csrf_token"]
    response = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf_token}
    )
    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_invalid_login_does_not_authenticate(client):
    csrf_token = get_csrf_token(client)
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf_token},
        json={"identifier": "missing", "password": "incorrect"}
    )
    assert response.status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_environment_gated_admin_bootstrap(monkeypatch, test_engine, db_session):
    from backend import cli

    monkeypatch.delenv("REDOPS_ALLOW_ADMIN_BOOTSTRAP", raising=False)
    with pytest.raises(SystemExit, match="REDOPS_ALLOW_ADMIN_BOOTSTRAP"):
        cli.bootstrap_admin()

    monkeypatch.setenv("REDOPS_ALLOW_ADMIN_BOOTSTRAP", "true")
    monkeypatch.setenv("REDOPS_BOOTSTRAP_ADMIN_USERNAME", "bootstrap_admin")
    monkeypatch.setenv("REDOPS_BOOTSTRAP_ADMIN_EMAIL", "bootstrap@example.com")
    monkeypatch.setenv("REDOPS_BOOTSTRAP_ADMIN_PASSWORD", "test-bootstrap-password-123")
    testing_session_factory = sessionmaker(bind=test_engine)
    monkeypatch.setattr(cli, "SessionLocal", testing_session_factory)

    cli.bootstrap_admin()

    admin = db_session.query(User).filter_by(username="bootstrap_admin").one()
    assert admin.role == "admin"
    assert verify_password(admin.password_hash, "test-bootstrap-password-123")


def test_environment_gated_password_reset_rehashes_and_revokes_sessions(
    monkeypatch,
    test_engine,
    db_session
):
    from backend import cli

    user = User(
        username="legacy_student",
        email="legacy_student@example.com",
        password_hash="legacy-format-hash",
        role="student"
    )
    db_session.add(user)
    db_session.flush()
    session = AuthSession(
        user_id=user.id,
        token_hash="a" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1)
    )
    db_session.add(session)
    db_session.commit()
    original_user_id = user.id

    monkeypatch.setenv("REDOPS_ALLOW_PASSWORD_RESET", "true")
    monkeypatch.setenv("REDOPS_PASSWORD_RESET_USERNAME", "LEGACY_STUDENT")
    monkeypatch.setenv("REDOPS_PASSWORD_RESET_PASSWORD", "new-student-password-123")
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=test_engine))

    cli.reset_user_password()

    db_session.expire_all()
    updated_user = db_session.get(User, original_user_id)
    updated_session = db_session.get(AuthSession, session.id)
    assert updated_user is not None
    assert updated_user.username == "legacy_student"
    assert updated_user.role == "student"
    assert verify_password(updated_user.password_hash, "new-student-password-123")
    assert updated_session is not None
    assert updated_session.revoked_at is not None


def test_password_reset_requires_explicit_environment_gate(monkeypatch):
    from backend import cli

    monkeypatch.delenv("REDOPS_ALLOW_PASSWORD_RESET", raising=False)
    with pytest.raises(SystemExit, match="REDOPS_ALLOW_PASSWORD_RESET"):
        cli.reset_user_password()


def test_auth_session_cleanup_removes_only_expired_or_revoked_sessions(
    monkeypatch,
    test_engine,
    db_session
):
    from backend import cli

    user = User(
        username="cleanup_student",
        email="cleanup_student@example.com",
        password_hash="legacy-format-hash",
        role="student"
    )
    db_session.add(user)
    db_session.flush()
    now = datetime.now(timezone.utc)
    sessions = [
        AuthSession(
            user_id=user.id,
            token_hash="b" * 64,
            expires_at=now + timedelta(hours=1)
        ),
        AuthSession(
            user_id=user.id,
            token_hash="c" * 64,
            expires_at=now - timedelta(hours=1)
        ),
        AuthSession(
            user_id=user.id,
            token_hash="d" * 64,
            expires_at=now + timedelta(hours=1),
            revoked_at=now
        )
    ]
    db_session.add_all(sessions)
    db_session.commit()
    active_session_id = sessions[0].id
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=test_engine))

    cli.cleanup_auth_sessions()

    db_session.expire_all()
    remaining = db_session.query(AuthSession).all()
    assert [item.id for item in remaining] == [active_session_id]
