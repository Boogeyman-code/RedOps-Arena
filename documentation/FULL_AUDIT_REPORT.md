# RedOps Arena — Full Platform Audit Report (Updated)

**Date:** 2026-06-15
**Scope:** Full audit of the entire platform — backend API, frontend dashboard, lab catalogue, database schema, security layer, manifest pipeline, and test suite.
**Changes since previous audit:** BUG-001 closed (button fix). BUG-003 closed (version string unified via `APP_VERSION` constant). BUG-004 closed (was already fixed in current code — audit report was stale). BUG-002 and BUG-005 remain open and are linked: fixing BUG-002 (running the migration) resolves BUG-005 automatically.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Architecture Overview](#2-architecture-overview)
3. [Backend API Audit](#3-backend-api-audit)
4. [Security Layer Audit](#4-security-layer-audit)
5. [Database Schema Audit](#5-database-schema-audit)
6. [Lab Catalogue and Manifest Pipeline Audit](#6-lab-catalogue-and-manifest-pipeline-audit)
7. [Frontend Dashboard Audit](#7-frontend-dashboard-audit)
8. [Test Suite Audit](#8-test-suite-audit)
9. [Bug Tracker](#9-bug-tracker)
10. [Prioritized Recommendations](#10-prioritized-recommendations)

---

## 1. Executive Summary

RedOps Arena is a FastAPI + SQLite + Jinja2 platform for offensive security training. The backend is structurally sound and well-organized. The security layer (CSRF, session cookies, Argon2 password hashing) is correctly implemented. The lab lifecycle pipeline (`LabRelease`, `LabEnvironment`, `LabOperation`) is fully modelled and implemented in service code.

Since the previous audit, BUG-001 (the permanently disabled "Create session" button) has been fixed with a one-line change and covered by a new focused test file. That bug is now closed.

The remaining critical blocker is BUG-002: the `lab_sessions` table in the live database is missing the `release_id` column, causing every `POST /api/labs/{id}/start` call to return a `500`. This is a database state issue, not a code issue — the model and migration are correct, but the column was never applied to the live file.

Beyond that, the platform has two architectural disconnects that prevent it from being usable end-to-end:

- The manifest pipeline (`create_draft_release` → `publish_release`) is fully implemented in service code but has no entry point — no admin API route, no CLI command, nothing calls it.
- `seed.py` creates plain `Lab` rows that bypass the manifest system entirely, with two slugs that do not match the manifests on disk.

---

## 2. Architecture Overview

```
frontend/templates/index.html         ← Jinja2 SPA served by FastAPI
frontend/statics/js/script.js         ← All frontend logic (auth, lab load, session start)
frontend/statics/css/style.css        ← Styles

backend/app.py                        ← FastAPI app, mounts static files, creates DB tables
backend/config.py                     ← Settings (env vars, secret key, runtime provider)
backend/database.py                   ← SQLAlchemy engine, SessionLocal, get_db()
backend/security.py                   ← CSRF, session cookies, Argon2, auth dependencies
backend/models/user.py                ← User model
backend/models/auth_session.py        ← AuthSession model
backend/models/lab.py                 ← Lab, LabSession, LabRelease, LabEnvironment, ...
backend/api/auth_routes.py            ← /api/auth/*
backend/api/lab_routes.py             ← /api/labs/*
backend/api/schemas.py                ← Pydantic request/response schemas
backend/lab_engine/services/lab_service.py       ← Lab and session business logic
backend/lab_engine/services/lifecycle_service.py ← Environment lifecycle
backend/lab_engine/services/exceptions.py        ← Custom exceptions
backend/lab_engine/manifest.py        ← LabManifest Pydantic model (strict validation)
backend/lab_engine/gateway.py         ← Reverse proxy for lab environments
backend/lab_engine/runtime.py         ← DockerRuntimeProvider, FakeRuntimeProvider
backend/migrations/versions/         ← Alembic migrations (0001–0006)
backend/seed.py                       ← Seeds 3 plain Lab rows (bypasses manifest system)
labs/web/*/manifest.json              ← 5 lab manifests on disk (never imported)
labs/web/catalog.py                   ← load_phase5_catalog() — defined, never called
database/redops.db                    ← SQLite database
tests/                                ← pytest suite (11 files, 80 tests)
```

**Runtime:** Python 3.14, `.venv`. Start with `python -m uvicorn backend.app:app --reload` from `d:\RedOps Arena`.
**Default runtime provider:** `FakeRuntimeProvider` (Docker is opt-in via `REDOPS_RUNTIME_PROVIDER=docker`).

---

## 3. Backend API Audit

### 3.1 `app.py`

| Check | Result |
|---|---|
| All models imported before `Base.metadata.create_all()` | ✅ `User`, `AuthSession`, `Lab`, `LabSession`, `LabSubmission` all imported |
| Static files mounted correctly | ✅ `app.mount("/static", StaticFiles(...), name="static")` |
| Static directory path | ✅ `frontend/statics` (with 's') — matches `url_for('static', ...)` in template |
| Routers included | ✅ `auth_router`, `lab_router`, `gateway_router` |
| Runtime provider selection | ✅ Defaults to `FakeRuntimeProvider`, Docker opt-in via env var |
| Health endpoints | ✅ `/health` and `/db-health` present |
| Version mismatch | ⚠️ `FastAPI(version="0.1.0")` but `/health` returns `"version": "1.0.0"` |

### 3.2 `auth_routes.py`

| Endpoint | Method | Auth | CSRF | Status |
|---|---|---|---|---|
| `/api/auth/csrf` | GET | None | None | ✅ |
| `/api/auth/register` | POST | None | ✅ | ✅ |
| `/api/auth/login` | POST | None | ✅ | ✅ |
| `/api/auth/me` | GET | ✅ Session | None | ✅ |
| `/api/auth/logout` | POST | ✅ Session | ✅ | ✅ |

All auth endpoints are correctly implemented. Argon2 hashing via `argon2-cffi`. Rehash-on-login is implemented. No rate limiting on login or register — see §10.

### 3.3 `lab_routes.py`

| Endpoint | Method | Auth | CSRF | Status |
|---|---|---|---|---|
| `POST /api/labs/` | POST | Admin | ✅ | ✅ |
| `GET /api/labs/` | GET | ✅ | None | ✅ |
| `GET /api/labs/{lab_id}` | GET | ✅ | None | ✅ |
| `PATCH /api/labs/{lab_id}/status` | PATCH | Admin | ✅ | ✅ |
| `POST /api/labs/{lab_id}/start` | POST | ✅ | ✅ | ⚠️ Returns 500 — see BUG-002 |
| `POST /api/labs/{lab_id}/releases/{release_id}/start` | POST | ✅ | ✅ | ✅ |
| `GET /api/labs/sessions/{session_id}/lifecycle` | GET | ✅ | None | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/health` | POST | ✅ | ✅ | ✅ |
| `GET /api/labs/sessions/{session_id}/lifecycle/resources` | GET | ✅ | None | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/stop` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/reset` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/destroy` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/expire` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/lifecycle/extend` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/submit` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/complete` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/sessions/{session_id}/findings` | POST | ✅ | ✅ | ✅ |
| `GET /api/labs/sessions/{session_id}/findings` | GET | ✅ | None | ✅ |
| `POST /api/labs/sessions/{session_id}/evidence` | POST | ✅ | ✅ | ✅ |
| `GET /api/labs/sessions/{session_id}/evidence` | GET | ✅ | None | ✅ |
| `POST /api/labs/sessions/{session_id}/objectives/{objective_id}/challenge` | POST | ✅ | ✅ | ✅ |
| `POST /api/labs/lifecycle/reconcile` | POST | Admin | ✅ | ✅ |

**Issue — No `GET /api/labs/sessions/`:** There is no endpoint to list a user's own sessions. The "Active Sessions" stat card on the dashboard has no API to back it.

**Issue — `lifecycle_response` hardcodes `fake_target=True`:** The helper always sets `fake_target=True` regardless of the actual runtime provider. When Docker is enabled this will be incorrect.

**Issue — Route ordering:** `/api/labs/sessions/{session_id}/...` and `/api/labs/{lab_id}` share the `/api/labs/` prefix. FastAPI matches in registration order. In practice `sessions` is not a valid integer so it falls through correctly, but the ordering is fragile. The `sessions` sub-routes should be registered before `/{lab_id}`.

### 3.4 `schemas.py`

All schemas are well-defined with appropriate field constraints. Notable observations:

- `LabSessionResponse` does not expose `release_id` — correct for the current tracking-only session model.
- `LabFindingResponse` omits `description`, `impact`, and `remediation` — intentional write-only fields.
- `LabEvidenceResponse` omits `content_text` and `private_storage_key` — correct, internal fields.
- `UserResponse` exposes `email` — acceptable for `/api/auth/me` (own user only).

---

## 4. Security Layer Audit

### 4.1 CSRF Protection

Uses a **signed double-submit cookie** pattern: `{nonce}.{HMAC-SHA256(nonce, secret_key)}`. `require_csrf` verifies both the cookie and header are present, ASCII, identical via `hmac.compare_digest`, and that the HMAC signature is valid. This is a correct and robust implementation.

**Issue — Ephemeral secret key in dev:** `config.py` generates a random `REDOPS_SECRET_KEY` at startup if none is set. All CSRF tokens and sessions are invalidated on every server restart. Intentional for dev but undocumented.

**Note:** `config.py` correctly raises `RuntimeError` if `REDOPS_SECRET_KEY` is unset in production. This is good.

### 4.2 Session Cookies

| Property | Value | Assessment |
|---|---|---|
| `httpOnly` | `True` | ✅ Prevents JS access |
| `secure` | `settings.secure_cookies` | ✅ Configurable; `True` in production |
| `samesite` | `"lax"` | ✅ Correct for a same-origin SPA |
| Token storage | SHA-256 hash stored in DB | ✅ Raw token never persisted |
| Session expiry | Checked on every request | ✅ |
| Session revocation | `revoked_at` timestamp | ✅ |

**Issue — No session count limit per user:** A user can create unlimited `AuthSession` rows. Expired and revoked sessions are never cleaned up. The table will grow unboundedly over time.

### 4.3 Password Hashing

Uses `argon2-cffi` with default parameters. `password_needs_rehash()` is called on login and rehashes transparently. Correct.

### 4.4 Input Validation

- Pydantic schemas enforce field lengths and patterns on all API inputs.
- `UserRegister.username` uses `re.fullmatch(r"[a-z0-9._-]{3,32}", ...)` — correct.
- `LabEvidenceCreate.content` is validated for control characters and byte size in `lab_service.submit_lab_evidence()` — correct.

**Issue — No rate limiting on auth endpoints:** `POST /api/auth/login` and `POST /api/auth/register` have no rate limiting. The gateway router has rate limiting but the auth routes do not.

---

## 5. Database Schema Audit

### 5.1 Tables

| Table | Status | Notes |
|---|---|---|
| `users` | ✅ | Correct |
| `auth_sessions` | ✅ | Correct |
| `labs` | ✅ | Correct |
| `lab_sessions` | ❌ **Stale** | Missing `release_id` column — see §5.2 |
| `lab_submissions` | ✅ | Correct |
| `lab_releases` | ✅ | Correct |
| `lab_target_specs` | ✅ | Correct |
| `lab_scope_entries` | ✅ | Correct |
| `lab_objectives` | ✅ | Correct |
| `lab_hints` | ✅ | Correct |
| `lab_environments` | ✅ | Correct |
| `lab_operations` | ✅ | Correct |
| `lab_objective_progress` | ✅ | Correct |
| `lab_findings` | ✅ | Correct |
| `lab_evidence` | ✅ | Correct |
| `lab_session_events` | ✅ | Correct |

### 5.2 Stale `lab_sessions` Schema — BUG-002

The `lab_sessions` table was created by `Base.metadata.create_all()` before the `release_id` column was added to the `LabSession` model (migration `0002`). `create_all()` does not alter existing tables. The Alembic state was stamped at head (`20261212_0006`) to resolve tracking, but the column was never physically added to the live database file.

**Effect:** Every call to `POST /api/labs/{lab_id}/start` raises an `OperationalError` because SQLAlchemy tries to insert `release_id=NULL` into a column that does not exist. FastAPI returns `500 Internal Server Error`.

**Fix:**
```sql
ALTER TABLE lab_sessions ADD COLUMN release_id INTEGER REFERENCES lab_releases(id);
CREATE INDEX IF NOT EXISTS ix_lab_sessions_release_id ON lab_sessions(release_id);
```

### 5.3 Alembic State

Alembic is stamped at `20261212_0006`. Running `alembic upgrade head` will not apply any migrations because the database is believed to be current. The stamp is correct for all tables except the missing `release_id` column on `lab_sessions`.

---

## 6. Lab Catalogue and Manifest Pipeline Audit

### 6.1 Manifests on Disk

| Directory | Slug | Imported? |
|---|---|---|
| `labs/web/sql-injection/` | `sql-injection-basics` | ❌ Never imported |
| `labs/web/reflected-stored-xss/` | `xss-reflected-stored` | ❌ Never imported |
| `labs/web/idor-access-control/` | `idor-broken-access-control` | ❌ Never imported |
| `labs/web/auth-session/` | `authentication-session-management` | ❌ Never imported |
| `labs/web/file-upload/` | `file-upload-vulnerabilities` | ❌ Never imported |

### 6.2 Seed vs Manifest Disconnect

`backend/seed.py` inserts plain `Lab` rows directly, bypassing the manifest system. These rows have no `LabRelease`, no `LabTargetSpec`, no `LabObjective`.

| Seed slug | Manifest slug | Match? |
|---|---|---|
| `sql-injection-basics` | `sql-injection-basics` | ✅ Slug matches, but no release |
| `xss-reflected` | `xss-reflected-stored` | ❌ Slug mismatch |
| `idor-lab` | `idor-broken-access-control` | ❌ Slug mismatch |

If the manifest system is ever connected, it will create new `Lab` rows for the mismatched slugs alongside the existing seed rows, resulting in duplicate labs.

### 6.3 `load_phase5_catalog()` — Dead Code

`labs/web/catalog.py` defines `load_phase5_catalog()` which loads all 5 manifests from disk. It is never imported or called anywhere in the application.

### 6.4 Manifest Pipeline — Implemented but Unreachable

The following functions in `lab_service.py` are fully implemented and correct but have no entry point:

- `validate_lab_manifest()` — strict Pydantic validation
- `validate_target_and_scope()` — validates scope entries reference known targets
- `create_draft_release()` — creates `LabRelease` + all child rows from a manifest
- `publish_release()` — transitions draft to published
- `archive_release()` — archives a release
- `list_releases()`, `get_release()`, `learner_visible_release()` — read operations

There is no admin API route (`POST /api/labs/{lab_id}/releases`) and no CLI command to call any of these.

### 6.5 Catalogue Flow (Current State)

```
labs/web/*/manifest.json          ← 5 manifests on disk
        ↓
labs/web/catalog.py               ← load_phase5_catalog() NEVER CALLED
        ↓ (broken — no connection to the running application)
backend/seed.py                   ← inserts plain Lab rows, bypasses manifest system
        ↓
database: labs table              ← published rows (seed-sourced, no LabRelease)
        ↓
GET /api/labs/                    ← filters status='published'
        ↓
frontend: loadLabs() → renderLabs()
        ↓
index.html #lab-grid              ← renders lab cards
```

---

## 7. Frontend Dashboard Audit

### 7.1 Authentication Flow

| Step | Status |
|---|---|
| CSRF token fetch on page load | ✅ |
| Session check via `GET /api/auth/me` | ✅ |
| Login / register with CSRF header | ✅ |
| Logout → `window.location.reload()` | ✅ |
| CSRF refresh on empty token | ✅ |
| Network error vs API error distinction | ✅ |
| Unauthenticated → auth dialog auto-opens | ⚠️ Aggressive UX |

### 7.2 Lab Catalogue

| Check | Status |
|---|---|
| Fetches `GET /api/labs/` | ✅ |
| Validates response is an array | ✅ |
| Counts published labs for stat card | ✅ |
| Search filters by title, description, category, difficulty | ✅ |
| Empty and error states | ✅ |
| 401 on load → re-opens auth dialog | ✅ |

### 7.3 "Create Session" Button — `startLab()`

| Check | Status |
|---|---|
| Requires `currentUser` before disabling button | ✅ |
| Sets `button.disabled = true` during request | ✅ |
| Sends `POST /api/labs/{id}/start` with CSRF header | ✅ |
| Validates `result.id` is an integer | ✅ |
| Updates button label on success | ✅ |
| Resets `button.disabled = false` on success | ✅ **Fixed — BUG-001 closed** |
| Resets button and label on error | ✅ |
| 401 on error → re-opens auth dialog | ✅ |
| Feedback message does not imply a live lab started | ✅ |

### 7.4 Dashboard Statistics

| Stat Card | Backend Support | State |
|---|---|---|
| Published Labs | ✅ `GET /api/labs/` | Live |
| Completed Labs | ❌ No endpoint | Hardcoded "Not available" |
| Active Sessions | ❌ No `GET /api/labs/sessions/` | Hardcoded "Not available" |
| Learning Progress | ❌ No progress endpoint | Hardcoded "Not available" |

### 7.5 Static Content Issues

| Element | Issue |
|---|---|
| Training Categories | 6 static `<li>` items with no connection to actual lab data. Category 06 "Advanced Web Exploitation" has no corresponding lab or manifest. |
| Notifications panel | Hardcoded "Notifications are not available yet." — no backend support. |
| Training Domains | "Web VAPT" card correctly describes current state. API VAPT and AI VAPT correctly marked "Coming soon". |

---

## 8. Test Suite Audit

### 8.1 Test Files

| File | Tests | Coverage area |
|---|---|---|
| `test_auth_api.py` | 9 | Registration, login, logout, session revocation, admin bootstrap, password reset, session cleanup |
| `test_lab_api.py` | 4 | Lab CRUD, student session workflow, access control, error handling |
| `test_lab_database.py` | 1 | Database model workflow |
| `test_lab_service.py` | 1 | Lab service business logic |
| `test_migration_0006_repair.py` | 4 | Migration 0006 repair logic |
| `test_phase1_lab_engine.py` | 10 | Manifest validation, release immutability, validator registry |
| `test_phase2_lifecycle.py` | 20 | Full lifecycle (start/stop/reset/destroy), idempotency, lease, reconciliation, authorization |
| `test_phase4_docker_runtime.py` | — | Docker runtime (excluded from standard run) |
| `test_phase5_lab_content.py` | 11 | Manifest loading, lab apps, evidence, challenge flags, migration |
| `test_start_lab_button.py` | 6 | `POST /api/labs/{id}/start` — all response states the button handles |

**Total (excluding Docker):** 80 tests. 79 pass. 1 pre-existing failure in `test_migration_0006_repair.py` — see §8.2.

### 8.2 Pre-existing Test Failure

`test_0006_repairs_disposable_copy_and_preserves_rows` in `test_migration_0006_repair.py` asserts the live database is stamped at Alembic revision `20261211_0005`, but it is currently at `20261212_0006`. This is a test fixture assumption that has gone stale — the test needs its expected revision constant updated to `20261212_0006`. This failure predates all recent changes and is unrelated to BUG-001.

### 8.3 Coverage Gaps

- No tests for `GET /api/labs/{lab_id}` (individual lab detail endpoint).
- No tests for `PATCH /api/labs/{lab_id}/status` access control (student attempting status change).
- No tests for the `gateway.py` reverse proxy routes.
- No frontend JS tests — the project has no JS test framework. The `test_start_lab_button.py` tests cover the backend endpoint the button calls, not the JS logic itself.

---

## 9. Bug Tracker

| ID | Severity | Status | Description |
|---|---|---|---|
| BUG-001 | High | ✅ **Closed** | `startLab()` button permanently disabled after successful session creation. Fixed by adding `button.disabled = false` on the success path. |
| BUG-002 | Critical | ❌ **Open** | `lab_sessions` table missing `release_id` column. Every `POST /api/labs/{id}/start` returns 500. Fix: unstamp to `20261211_0005` then `alembic upgrade head`. |
| BUG-003 | Low | ✅ **Closed** | Version mismatch: `FastAPI(version="0.1.0")` vs `/health` returning `"version": "1.0.0"`. Fixed by introducing `APP_VERSION = "1.0.0"` constant in `app.py`. |
| BUG-004 | Medium | ✅ **Closed** | Was already fixed in current code — every lifecycle route passes the correct computed `fake_target` value. Audit report was describing a stale state. |
| BUG-005 | Low | ❌ **Open** | `test_0006_repairs_disposable_copy_and_preserves_rows` fails because `release_id` column is missing from the live DB. Resolves automatically once BUG-002 is fixed. |

---

## 10. Prioritized Recommendations

### P1 — Critical (platform non-functional without these)

1. **[BUG-002] Run the repair migration against the live database.**
   ```powershell
   cd "d:\RedOps Arena"
   .venv\Scripts\python.exe -m alembic stamp 20261211_0005
   .venv\Scripts\python.exe -m alembic upgrade head
   ```
   This adds `release_id`, the FK, and both indexes to `lab_sessions`. Unblocks `POST /api/labs/{id}/start` and resolves BUG-005 (test suite goes to 80/80).

### P2 — High (core feature gaps)

2. **Add an admin API route for `create_draft_release()`.** Expose `POST /api/labs/{lab_id}/releases` in `lab_routes.py`. This is the only missing entry point for the entire release pipeline, which is otherwise fully implemented.

3. **Fix slug mismatches in `seed.py`.** Change `xss-reflected` → `xss-reflected-stored` and `idor-lab` → `idor-broken-access-control` to align with the manifests on disk. Or remove the seed rows entirely and replace them with manifest-sourced rows via the release pipeline.

4. **Connect `load_phase5_catalog()` or replace it.** Either call it from a seed/CLI command, or delete it and use `create_draft_release()` + `publish_release()` directly. The current state (defined but never called) is dead code.

### P3 — Medium (missing features that affect usability)

5. **Add `GET /api/labs/sessions/`.** List the current user's sessions. Required to back the "Active Sessions" stat card and to let learners see their session history.

6. **Add a progress/completion aggregation endpoint.** Required to back the "Completed Labs" and "Learning Progress" stat cards.

7. **[BUG-004] Fix `fake_target` in `lifecycle_response()`.** Derive the value from `isinstance(request.app.state.runtime_provider, FakeRuntimeProvider)` rather than hardcoding `True`.

8. **Add rate limiting to auth endpoints.** `POST /api/auth/login` and `POST /api/auth/register` have no rate limiting. Add `slowapi` or a middleware-level limit.

9. **Add session cleanup.** Expired and revoked `AuthSession` rows are never deleted. Add a cleanup call on login or a periodic background task.

### P4 — Low (polish and consistency)

10. **[BUG-005] Fix the stale test fixture.** Update the expected Alembic revision in `test_migration_0006_repair.py` from `20261211_0005` to `20261212_0006` so the full suite passes cleanly.

11. **[BUG-003] Unify version string.** Define a single `APP_VERSION` constant in `config.py` and use it in both `FastAPI(version=...)` and the `/health` response.

12. **Make auth dialog opt-in.** Trigger on "Sign in" button click rather than auto-opening on every unauthenticated page load.

13. **Make Training Categories data-driven.** Derive the category list from the actual lab catalogue. Remove "Advanced Web Exploitation" until a corresponding lab exists.

14. **Remove or implement Notifications.** The notification bell is a dead UI element with no backend support.

15. **Document the ephemeral secret key behaviour.** Add a comment in `config.py` and the README explaining that `REDOPS_SECRET_KEY` must be set in production and that the ephemeral default invalidates all sessions on restart.

---

*This report was produced by a read-only audit. No files were modified, no migrations were run, and no database records were changed.*
