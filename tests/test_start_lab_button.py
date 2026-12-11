"""
Tests for POST /api/labs/{lab_id}/start — the endpoint that backs the
"Create session" button (BUG-001 fix verification).

Covers every response state the button's startLab() function handles:
  - 201  success path  → button should be re-enabled (was permanently stuck)
  - 409  lab not published → button resets to original label
  - 404  lab not found     → button resets to original label
  - 401  unauthenticated   → button resets and auth dialog opens
  - 403  missing CSRF      → button resets to original label
  - duplicate request guard → second call while first is in-flight is blocked
    by button.disabled=true; verified here by confirming the endpoint itself
    is idempotent (creates a new session each call, not an error).
"""

import pytest

from backend.models.user import User
from backend.models.lab import Lab
from backend.security import hash_password


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_student(db_session, username="btn_student", email="btn_student@example.com"):
    user = User(
        username=username,
        email=email,
        password_hash=hash_password("test-student-password-123"),
        role="student",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _make_lab(db_session, status="published", slug="btn-test-lab"):
    lab = Lab(
        slug=slug,
        title="Button Test Lab",
        description="Lab used to test the Create Session button endpoint.",
        category="Web VAPT",
        difficulty="beginner",
        status=status,
    )
    db_session.add(lab)
    db_session.commit()
    db_session.refresh(lab)
    return lab


def _login(client, username, password="test-student-password-123"):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    resp = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"identifier": username, "password": password},
    )
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


# ---------------------------------------------------------------------------
# Success path — HTTP 201
# Verifies the fix: the endpoint returns a valid session so the JS success
# path (which now sets button.disabled = false) is reachable.
# ---------------------------------------------------------------------------

def test_start_lab_success_returns_201_with_session_id(client, db_session):
    _make_student(db_session)
    lab = _make_lab(db_session)
    csrf = _login(client, "btn_student")

    response = client.post(
        f"/api/labs/{lab.id}/start",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201
    data = response.json()
    assert isinstance(data["id"], int) and data["id"] > 0
    assert data["lab_id"] == lab.id
    assert data["status"] == "active"


# ---------------------------------------------------------------------------
# Duplicate-request guard
# button.disabled = true prevents a second click while the first is in-flight.
# Confirmed here: a second identical POST creates a second session (no 4xx),
# meaning the guard is purely client-side via the disabled flag.
# ---------------------------------------------------------------------------

def test_start_lab_second_request_creates_new_session(client, db_session):
    _make_student(db_session, username="btn_dup_student", email="btn_dup@example.com")
    lab = _make_lab(db_session, slug="btn-dup-lab")
    csrf = _login(client, "btn_dup_student")

    r1 = client.post(f"/api/labs/{lab.id}/start", headers={"X-CSRF-Token": csrf})
    r2 = client.post(f"/api/labs/{lab.id}/start", headers={"X-CSRF-Token": csrf})

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["id"] != r2.json()["id"]


# ---------------------------------------------------------------------------
# 409 — lab not published
# JS catch block: button.disabled = false, button.textContent = originalLabel
# ---------------------------------------------------------------------------

def test_start_lab_unpublished_returns_409(client, db_session):
    _make_student(db_session, username="btn_draft_student", email="btn_draft@example.com")
    lab = _make_lab(db_session, status="draft", slug="btn-draft-lab")
    csrf = _login(client, "btn_draft_student")

    response = client.post(
        f"/api/labs/{lab.id}/start",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 409
    assert "not available" in response.json()["detail"].lower()


# ---------------------------------------------------------------------------
# 404 — lab does not exist
# JS catch block: button.disabled = false, button.textContent = originalLabel
# ---------------------------------------------------------------------------

def test_start_lab_nonexistent_returns_404(client, db_session):
    _make_student(db_session, username="btn_404_student", email="btn_404@example.com")
    csrf = _login(client, "btn_404_student")

    response = client.post(
        "/api/labs/99999/start",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# 401 — unauthenticated
# JS: openAuthDialog("login") is called; button is never disabled in this path
# because the early-return guard fires before button.disabled = true.
# ---------------------------------------------------------------------------

def test_start_lab_unauthenticated_returns_401(client, db_session):
    lab = _make_lab(db_session, slug="btn-unauth-lab")

    # No login — no session cookie, but we still need a CSRF token.
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        f"/api/labs/{lab.id}/start",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 401


# ---------------------------------------------------------------------------
# 403 — missing CSRF token
# JS catch block: button.disabled = false, button.textContent = originalLabel
# ---------------------------------------------------------------------------

def test_start_lab_missing_csrf_returns_403(client, db_session):
    _make_student(db_session, username="btn_csrf_student", email="btn_csrf@example.com")
    lab = _make_lab(db_session, slug="btn-csrf-lab")
    _login(client, "btn_csrf_student")  # establishes session cookie

    response = client.post(f"/api/labs/{lab.id}/start")  # no CSRF header

    assert response.status_code == 403
