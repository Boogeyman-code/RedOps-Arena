from fastapi.testclient import TestClient
from pathlib import Path
import json

from backend.app import app
from backend.models.user import User
from backend.security import hash_password


def create_test_lab_payload(slug="api-sqli-practice"):
    return {
        "slug": slug,
        "title": "SQL Injection Practice",
        "description": "A beginner SQL injection training exercise.",
        "category": "Web VAPT",
        "difficulty": "beginner"
    }


def create_admin_client(client, db_session):
    password = "test-admin-password-123"
    admin = User(
        username="api_admin",
        email="api_admin@example.com",
        password_hash=hash_password(password),
        role="admin"
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    csrf_token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf_token},
        json={"identifier": admin.username, "password": password}
    )
    assert response.status_code == 200
    return client, response.json()["csrf_token"]


def register_student(client, username, email):
    csrf_token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf_token},
        json={
            "username": username,
            "email": email,
            "password": "test-student-password-123"
        }
    )
    assert response.status_code == 201
    return response.json()


def test_lab_creation_and_management(client, db_session):
    admin_client, csrf_token = create_admin_client(client, db_session)
    payload = create_test_lab_payload()

    response = admin_client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": csrf_token},
        json=payload
    )
    assert response.status_code == 201
    lab_data = response.json()
    assert lab_data["slug"] == payload["slug"]
    assert lab_data["title"] == payload["title"]
    assert lab_data["status"] == "draft"
    lab_id = lab_data["id"]

    response = admin_client.get(f"/api/labs/{lab_id}")
    assert response.status_code == 200
    assert response.json()["id"] == lab_id

    response = admin_client.get(
        "/api/labs/",
        params={"status_filter": "published"}
    )
    assert response.status_code == 200
    assert all(lab["status"] == "published" for lab in response.json())

    response = admin_client.patch(
        f"/api/labs/{lab_id}/status",
        headers={"X-CSRF-Token": csrf_token},
        json={"status": "published"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "published"

    response = admin_client.get(
        "/api/labs/",
        params={"status_filter": "published"}
    )
    assert response.status_code == 200
    assert any(lab["id"] == lab_id for lab in response.json())


def test_student_lab_session_workflow(client, db_session):
    admin_client, admin_csrf = create_admin_client(client, db_session)
    create_response = admin_client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": admin_csrf},
        json=create_test_lab_payload("api-session-practice")
    )
    assert create_response.status_code == 201
    lab_id = create_response.json()["id"]

    with TestClient(app) as student_client, TestClient(app) as other_client:
        student = register_student(
            student_client,
            "api_student",
            "api_student@example.com"
        )
        other_student = register_student(
            other_client,
            "api_other_student",
            "api_other_student@example.com"
        )
        student_csrf = student["csrf_token"]
        other_csrf = other_student["csrf_token"]

        response = student_client.post(
            f"/api/labs/{lab_id}/start",
            headers={"X-CSRF-Token": student_csrf}
        )
        assert response.status_code == 409

        response = admin_client.patch(
            f"/api/labs/{lab_id}/status",
            headers={"X-CSRF-Token": admin_csrf},
            json={"status": "published"}
        )
        assert response.status_code == 200

        response = student_client.post(
            f"/api/labs/{lab_id}/start",
            params={"user_id": other_student["user"]["id"]},
            headers={"X-CSRF-Token": student_csrf}
        )
        assert response.status_code == 201
        session_id = response.json()["id"]
        assert response.json()["status"] == "active"
        assert response.json()["user_id"] == student["user"]["id"]

        response = student_client.post(
            f"/api/labs/sessions/{session_id}/submit",
            headers={"X-CSRF-Token": student_csrf},
            json={
                "content": "I identified a possible SQL injection vulnerability.",
                "evidence": "test-evidence.txt"
            }
        )
        assert response.status_code == 201
        assert response.json()["content"].startswith("I identified")

        response = other_client.post(
            f"/api/labs/sessions/{session_id}/submit",
            headers={"X-CSRF-Token": other_csrf},
            json={"content": "Unauthorized submission"}
        )
        assert response.status_code == 404

        response = student_client.post(
            f"/api/labs/sessions/{session_id}/complete",
            headers={"X-CSRF-Token": student_csrf}
        )
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = student_client.post(
            f"/api/labs/sessions/{session_id}/submit",
            headers={"X-CSRF-Token": student_csrf},
            json={"content": "Late submission"}
        )
        assert response.status_code == 409


def test_release_catalogue_import_publish_archive_and_visibility(client, db_session):
    admin_client, admin_csrf = create_admin_client(client, db_session)

    response = admin_client.post(
        "/api/labs/releases/import/catalogue",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert response.status_code == 201
    releases = response.json()
    assert len(releases) == 5
    assert all(release["lifecycle_status"] == "draft" for release in releases)

    draft_id = next(
        release["id"]
        for release in releases
        if release["release_version"] == "1.0.0"
    )

    draft_detail = admin_client.get(f"/api/labs/releases/{draft_id}")
    assert draft_detail.status_code == 200
    assert draft_detail.json()["lifecycle_status"] == "draft"

    publish_response = admin_client.post(
        f"/api/labs/releases/{draft_id}/publish",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert publish_response.status_code == 200
    assert publish_response.json()["lifecycle_status"] == "published"

    with TestClient(app) as student_client:
        student = register_student(
            student_client,
            "release_student",
            "release_student@example.com",
        )
        student_csrf = student["csrf_token"]

        learner_list = student_client.get("/api/labs/releases")
        assert learner_list.status_code == 200
        assert len(learner_list.json()) == 1
        assert learner_list.json()[0]["lifecycle_status"] == "published"

        learner_detail = student_client.get(f"/api/labs/releases/{draft_id}")
        assert learner_detail.status_code == 200
        assert "manifest_digest" not in learner_detail.json()
        assert "objectives" in learner_detail.json()
        assert "validator_id" not in learner_detail.json()

        denied_import = student_client.post(
            "/api/labs/releases/import/catalogue",
            headers={"X-CSRF-Token": student_csrf},
        )
        assert denied_import.status_code == 403

    archive_response = admin_client.post(
        f"/api/labs/releases/{draft_id}/archive",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert archive_response.status_code == 200
    assert archive_response.json()["lifecycle_status"] == "archived"


def test_session_history_assessment_and_admin_metrics(client, db_session):
    admin_client, admin_csrf = create_admin_client(client, db_session)

    create_response = admin_client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": admin_csrf},
        json=create_test_lab_payload("progress-api-lab"),
    )
    assert create_response.status_code == 201
    lab_id = create_response.json()["id"]

    publish_response = admin_client.patch(
        f"/api/labs/{lab_id}/status",
        headers={"X-CSRF-Token": admin_csrf},
        json={"status": "published"},
    )
    assert publish_response.status_code == 200

    with TestClient(app) as student_client:
        student = register_student(
            student_client,
            "progress_student",
            "progress_student@example.com",
        )
        session_response = student_client.post(
            f"/api/labs/{lab_id}/start",
            headers={"X-CSRF-Token": student["csrf_token"]},
        )
        assert session_response.status_code == 201
        session_id = session_response.json()["id"]

        history = student_client.get("/api/labs/sessions")
        assert history.status_code == 200
        assert any(session["id"] == session_id for session in history.json())

        assessment = student_client.get(
            f"/api/labs/sessions/{session_id}/assessment"
        )
        assert assessment.status_code == 200
        assert assessment.json()["session_id"] == session_id

    metrics = admin_client.get("/api/labs/admin/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["students"] >= 1

    sessions = admin_client.get("/api/labs/admin/sessions")
    assert sessions.status_code == 200
    assert any(session["id"] == session_id for session in sessions.json())

    users = admin_client.get("/api/auth/users")
    assert users.status_code == 200
    assert any(user["username"] == "progress_student" for user in users.json())


def test_students_cannot_manage_labs(client):
    student = register_student(
        client,
        "regular_student",
        "regular_student@example.com"
    )
    response = client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": student["csrf_token"]},
        json=create_test_lab_payload("student-managed-lab")
    )
    assert response.status_code == 403


def test_lab_api_error_handling(client, db_session):
    admin_client, csrf_token = create_admin_client(client, db_session)

    response = admin_client.get("/api/labs/99999")
    assert response.status_code == 404

    response = admin_client.patch(
        "/api/labs/99999/status",
        headers={"X-CSRF-Token": csrf_token},
        json={"status": "published"}
    )
    assert response.status_code == 404

    response = admin_client.post(
        "/api/labs/sessions/99999/complete",
        headers={"X-CSRF-Token": csrf_token}
    )
    assert response.status_code == 404

    response = admin_client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": csrf_token},
        json={"slug": "x", "title": "x", "description": "short"}
    )
    assert response.status_code == 422

    response = admin_client.patch(
        "/api/labs/1/status",
        headers={"X-CSRF-Token": csrf_token},
        json={"status": "invalid"}
    )
    assert response.status_code == 422
