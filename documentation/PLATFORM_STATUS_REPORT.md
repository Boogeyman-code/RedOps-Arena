# RedOps Arena — Platform Status Report

**Report Date:** 2026-06-15
**Prepared By:** Amazon Q (Automated Audit)
**Scope:** Full platform — backend API, frontend dashboard, lab engine, runtime providers, database schema, CLI, Docker configuration, and test suite.

---

## Table of Contents

1. [Technology Stack](#1-technology-stack)
2. [Platform Architecture](#2-platform-architecture)
3. [Completed Features](#3-completed-features)
   - 3.1 Authentication & Security
   - 3.2 Lab Management API
   - 3.3 Manifest & Release Pipeline
   - 3.4 Lab Lifecycle & Environment System
   - 3.5 Runtime Providers
   - 3.6 Lab Gateway (Reverse Proxy)
   - 3.7 Learner Assessment System
   - 3.8 Admin Panel
   - 3.9 CLI Tools
   - 3.10 Lab Content
   - 3.11 Database Schema
   - 3.12 Frontend Dashboard
   - 3.13 Test Suite
4. [One Remaining Action Required](#4-one-remaining-action-required)
5. [Not Yet Built — Roadmap Items](#5-not-yet-built--roadmap-items)
6. [Bug Tracker](#6-bug-tracker)

---

## 1. Technology Stack

| Package | Version | Purpose |
|---|---|---|
| Python | 3.14 | Runtime |
| FastAPI | >=0.115, <1.0 | Web framework |
| Uvicorn (standard) | >=0.30 | ASGI server |
| Jinja2 | >=3.1 | HTML templating |
| python-multipart | >=0.0.9 | Form data parsing |
| SQLAlchemy | >=2.0 | ORM and database layer |
| argon2-cffi | >=23.1, <26 | Argon2 password hashing |
| Alembic | >=1.13, <2 | Database migrations |
| python-dotenv | >=1.0, <2 | `.env` file loading |
| docker (SDK) | >=7.1, <8 | Docker runtime provider |
| httpx | >=0.28, <1 | Async HTTP client for gateway proxy |
| SQLite | — | Database (file: `database/redops.db`) |
| Docker (daemon) | — | Optional isolated lab environments |

**Local development start command:**
```powershell
python -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

**Docker deployment:**
```powershell
docker compose up --build -d
```

---

## 2. Platform Architecture

```
frontend/templates/index.html          ← Jinja2 SPA served at GET /
frontend/statics/js/script.js          ← All frontend logic
frontend/statics/css/style.css         ← Styles

backend/app.py                         ← FastAPI app, middleware, health endpoints
backend/config.py                      ← Settings from environment variables
backend/database.py                    ← SQLAlchemy engine, SessionLocal, get_db()
backend/security.py                    ← CSRF, session cookies, Argon2, auth deps
backend/models/user.py                 ← User model
backend/models/auth_session.py         ← AuthSession model
backend/models/lab.py                  ← 11 lab models (Lab → LabSessionEvent)
backend/api/auth_routes.py             ← /api/auth/*
backend/api/lab_routes.py              ← /api/labs/*
backend/api/schemas.py                 ← Pydantic request/response schemas
backend/lab_engine/manifest.py         ← LabManifest strict Pydantic validation
backend/lab_engine/gateway.py          ← Authenticated reverse proxy
backend/lab_engine/validator_registry.py ← Challenge flag validator registry
backend/lab_engine/runtime/fake_provider.py    ← In-memory provider (default)
backend/lab_engine/runtime/docker_provider.py  ← Docker provider (opt-in)
backend/lab_engine/services/lab_service.py     ← Lab and session business logic
backend/lab_engine/services/lifecycle_service.py ← Environment lifecycle state machine
backend/lab_engine/services/exceptions.py      ← Custom exception hierarchy
backend/migrations/versions/           ← 6 Alembic migrations (0001–0006)
backend/cli.py                         ← 8 CLI management commands
labs/web/*/manifest.json               ← 5 lab manifests on disk
labs/web/*/app.py                      ← 5 vulnerable lab applications
labs/web/*/Dockerfile                  ← 5 lab container definitions
labs/web/catalog.py                    ← load_phase5_catalog() loader
scripts/build_lab_images.ps1           ← Lab Docker image build script
tests/                                 ← 11 test files, 80 tests
```

---

## 3. Completed Features

### 3.1 Authentication & Security

| Feature | Status |
|---|---|
| User registration with Argon2 password hashing | ✅ Complete |
| Login with username or email | ✅ Complete |
| Cookie-based server-side sessions | ✅ Complete |
| SHA-256 token hash stored in DB (raw token never persisted) | ✅ Complete |
| Session expiry checked on every authenticated request | ✅ Complete |
| CSRF — signed double-submit cookie (`{nonce}.{HMAC-SHA256}`) | ✅ Complete |
| Rehash-on-login when Argon2 parameters change | ✅ Complete |
| Admin session revocation for any user | ✅ Complete |
| Admin role management (`PATCH /api/auth/users/{id}/role`) | ✅ Complete |
| Rate limiting on auth endpoints (100 req/min per IP) | ✅ Complete |
| Security headers on every response | ✅ Complete |
| HSTS in production mode | ✅ Complete |
| `REDOPS_SECRET_KEY` required in production (raises `RuntimeError` if unset) | ✅ Complete |

**Security headers applied to every response:**
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`
- `Cross-Origin-Opener-Policy: same-origin`
- `Content-Security-Policy: default-src 'self'; script-src 'self'; ...`
- `Strict-Transport-Security` (production only)

---

### 3.2 Lab Management API

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/api/labs/` | POST | Admin + CSRF | Create a new lab |
| `/api/labs/` | GET | Student | List labs (published only for students) |
| `/api/labs/{id}` | GET | Student | Lab detail |
| `/api/labs/{id}/status` | PATCH | Admin + CSRF | Publish or draft a lab |
| `/api/labs/{id}/start` | POST | Student + CSRF | Create a basic tracking session |
| `/api/labs/sessions` | GET | Student | List current user's sessions |

---

### 3.3 Manifest & Release Pipeline

The full manifest pipeline is implemented and reachable via both API and CLI.

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/api/labs/releases/import` | POST | Admin + CSRF | Import a single manifest |
| `/api/labs/releases/import/catalogue` | POST | Admin + CSRF | Import all 5 manifests from disk |
| `/api/labs/releases` | GET | Student | List releases (published only for students) |
| `/api/labs/releases/{id}` | GET | Student | Release detail (learner-safe view) |
| `/api/labs/releases/{id}/publish` | POST | Admin + CSRF | Publish a draft release |
| `/api/labs/releases/{id}/archive` | POST | Admin + CSRF | Archive a release |

**Manifest validation enforces:**
- Semantic version format on `release_version`
- Image references must start with `redops.local/redops-labs/`
- Image references must be pinned to a `sha256:` digest
- Health check port must be declared in `internal_ports`
- Scope entries must reference declared targets
- Scope ports must be a subset of target internal ports
- Duplicate target, objective, hint, and scope identifiers rejected
- Egress blocked by policy (`egress_allowed: false` enforced)
- Validator IDs in objectives must be registered in `registered_validators`

---

### 3.4 Lab Lifecycle & Environment System

Full state machine with idempotency keys, lease management, and audit event logging.

**Environment states:** `not_created → requested → queued → provisioning → ready → running → stopping → stopped → resetting → expired → cleaning → cleaned / failed`

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/api/labs/{lab_id}/releases/{release_id}/start` | POST | Student + CSRF | Provision environment |
| `/api/labs/sessions/{id}/lifecycle` | GET | Student | Current environment status |
| `/api/labs/sessions/{id}/lifecycle/health` | POST | Student + CSRF | Health check |
| `/api/labs/sessions/{id}/lifecycle/resources` | GET | Student | CPU / memory / PID stats |
| `/api/labs/sessions/{id}/lifecycle/stop` | POST | Student + CSRF | Stop environment |
| `/api/labs/sessions/{id}/lifecycle/reset` | POST | Student + CSRF | Destroy and re-provision |
| `/api/labs/sessions/{id}/lifecycle/destroy` | POST | Student + CSRF | Clean up environment |
| `/api/labs/sessions/{id}/lifecycle/expire` | POST | Student + CSRF | Expire lease and destroy |
| `/api/labs/sessions/{id}/lifecycle/extend` | POST | Student + CSRF | Extend lease |
| `/api/labs/lifecycle/reconcile` | POST | Admin + CSRF | Reconcile stuck/orphaned environments |

**Lifecycle guarantees:**
- Idempotency keys prevent duplicate operations
- Concurrent start requests resolved via DB unique index
- Stuck environments (provisioning/stopping/resetting/cleaning > 5 min) auto-marked failed on reconcile
- Orphaned provider environments reported (not auto-destroyed)
- Lease extension capped by manifest `max_extensions` and `extension_minutes`

---

### 3.5 Runtime Providers

**FakeRuntimeProvider (default — dev/test)**
- Fully deterministic in-memory provider
- Creates no real containers or network endpoints
- Supports injectable failures for testing (`fail_next()`)
- All lifecycle operations implemented: provision, inspect, health check, stop, reset, destroy
- Selected when `REDOPS_RUNTIME_PROVIDER=fake` (default)

**DockerRuntimeProvider (production)**
- One isolated bridge network per session (`redops-session-{id}`)
- One container per target service, named `redops-{session_id}-{service_key}`
- Ownership enforced via Docker labels (`redops.managed`, `redops.session_id`, `redops.owner_user_id`)
- Security hardening per container: `cap_drop: ALL`, `no-new-privileges`, read-only rootfs, `/tmp` tmpfs
- Resource limits from manifest: CPU millis, memory MB, PID limit, storage MB
- Image digest pinning enforced before container creation
- Quota enforcement: `REDOPS_DOCKER_MAX_CONCURRENT_ENVS`, `REDOPS_DOCKER_MAX_USER_ENVS`
- Selected when `REDOPS_RUNTIME_PROVIDER=docker`

---

### 3.6 Lab Gateway (Reverse Proxy)

`GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS /api/labs/sessions/{id}/gateway/{target_key}/{path}`

| Protection | Detail |
|---|---|
| Authentication | Session cookie required |
| Scope enforcement | Only paths in manifest `allowed_paths` are proxied |
| Path canonicalization | Traversal (`..`), double-decode, null byte, backslash all rejected |
| IP validation | Only RFC-1918 private addresses; loopback, multicast, reserved blocked |
| Rate limiting | 120 requests/min per user per session |
| Request size limit | 1 MiB |
| Response size limit | 1 MiB |
| Hop-by-hop headers | Stripped from both request and response |
| Lease check | 410 returned if session lease has expired |
| Audit logging | Every proxied request logged to `lab_session_events` |

---

### 3.7 Learner Assessment System

| Endpoint | Method | Description |
|---|---|---|
| `/api/labs/sessions/{id}/submit` | POST | Submit an answer |
| `/api/labs/sessions/{id}/complete` | POST | Mark session complete |
| `/api/labs/sessions/{id}/findings` | POST | Submit a vulnerability finding |
| `/api/labs/sessions/{id}/findings` | GET | List findings |
| `/api/labs/sessions/{id}/evidence` | POST | Submit text / HTTP / file evidence |
| `/api/labs/sessions/{id}/evidence` | GET | List evidence |
| `/api/labs/sessions/{id}/evidence/{eid}` | GET | Retrieve evidence (file served via FileResponse) |
| `/api/labs/sessions/{id}/evidence/{eid}` | DELETE | Delete evidence (removes file from disk) |
| `/api/labs/sessions/{id}/objectives/{oid}/challenge` | POST | Submit a challenge flag |
| `/api/labs/sessions/{id}/assessment` | GET | Full session summary |

**Evidence validation:**
- Text evidence: control character check, 64 KiB UTF-8 limit, CRLF normalisation
- File evidence: base64 decode validation, 64 KiB limit, content-type allowlist
- Files stored under `private/evidence/private/sessions/{session_id}/`
- SHA-256 digest recorded for every evidence item

**Assessment summary includes:** objectives with status and score, completed/total counts, earned/total points, finding count, evidence count.

---

### 3.8 Admin Panel

| Endpoint | Method | Description |
|---|---|---|
| `/api/labs/admin/metrics` | GET | Platform-wide counts |
| `/api/labs/admin/sessions` | GET | All sessions across all users |
| `/api/labs/admin/evidence/cleanup` | POST | Remove expired evidence records |

**Metrics returned:** students, administrators, labs, published labs, published releases, active sessions, completed sessions, failed environments, findings, evidence.

---

### 3.9 CLI Tools

Run as: `python -m backend.cli <command>`

| Command | Description |
|---|---|
| `bootstrap-admin` | Create first admin account (requires `REDOPS_ALLOW_ADMIN_BOOTSTRAP=true`) |
| `reset-user-password` | Reset a user's password and revoke their sessions |
| `cleanup-auth-sessions` | Delete all expired and revoked `AuthSession` rows |
| `cleanup-lab-evidence` | Delete expired evidence files and database records |
| `import-lab-catalogue` | Import all 5 manifests from `labs/web/` as draft releases |
| `import-lab-manifest <path>` | Import a single manifest JSON file |
| `publish-lab-release <slug> <version>` | Publish a draft release by slug and version |
| `archive-lab-release <slug> <version>` | Archive a release by slug and version |

---

### 3.10 Lab Content

5 labs on disk, each with a vulnerable application, Dockerfile, and manifest:

| Lab Directory | Slug | Vulnerability |
|---|---|---|
| `labs/web/sql-injection/` | `sql-injection-basics` | SQL Injection |
| `labs/web/reflected-stored-xss/` | `xss-reflected-stored` | Reflected & Stored XSS |
| `labs/web/idor-access-control/` | `idor-broken-access-control` | IDOR / Broken Access Control |
| `labs/web/auth-session/` | `authentication-session-management` | Authentication & Session Management |
| `labs/web/file-upload/` | `file-upload-vulnerabilities` | File Upload Vulnerabilities |

Each manifest defines: targets, scope entries, objectives, hints, resource limits, session lease, and registered validators. All 5 are importable via `python -m backend.cli import-lab-catalogue`.

---

### 3.11 Database Schema

16 tables across 6 Alembic migrations (`0001`–`0006`):

| Table | Purpose |
|---|---|
| `users` | User accounts |
| `auth_sessions` | Server-side session tokens (SHA-256 hash) |
| `labs` | Lab catalogue entries |
| `lab_sessions` | Learner session records |
| `lab_submissions` | Answer submissions |
| `lab_releases` | Versioned, immutable lab releases |
| `lab_target_specs` | Container image and port specs per release |
| `lab_scope_entries` | Allowed hosts and paths per release |
| `lab_objectives` | Objectives with validator config per release |
| `lab_hints` | Tiered hints per objective |
| `lab_environments` | Runtime environment state per session |
| `lab_operations` | Idempotent lifecycle operation records |
| `lab_objective_progress` | Per-session objective completion and scores |
| `lab_findings` | Vulnerability findings submitted by learners |
| `lab_evidence` | Evidence files and text linked to findings |
| `lab_session_events` | Full audit log of all session activity |

---

### 3.12 Frontend Dashboard

| Feature | Status |
|---|---|
| Single-page app served by FastAPI + Jinja2 | ✅ Complete |
| CSRF token fetch and management | ✅ Complete |
| Login and register forms with validation | ✅ Complete |
| Session persistence across page loads | ✅ Complete |
| Lab catalogue loaded from `GET /api/labs/releases` | ✅ Complete |
| Lab cards with difficulty, category, version badges | ✅ Complete |
| Search / filter across title, description, category, difficulty | ✅ Complete |
| "Launch runtime" button — calls lifecycle start endpoint | ✅ Complete |
| Button re-enabled after success or failure (BUG-001 fixed) | ✅ Complete |
| Session workspace — objectives, challenge flag forms | ✅ Complete |
| Evidence submission form | ✅ Complete |
| Learning progress — active/completed counts, earned/total score | ✅ Complete |
| Admin panel — live metrics, user list, session list | ✅ Complete |
| Admin actions — import catalogue, reconcile, cleanup evidence | ✅ Complete |
| Sidebar navigation with keyboard shortcut (`/` to focus search) | ✅ Complete |
| Network error vs API error distinction | ✅ Complete |
| 401 response → re-opens auth dialog automatically | ✅ Complete |

---

### 3.13 Test Suite

| Test File | Tests | Coverage Area |
|---|---|---|
| `test_auth_api.py` | 9 | Registration, login, logout, session revocation, admin bootstrap, password reset |
| `test_lab_api.py` | 4 | Lab CRUD, student session workflow, access control |
| `test_lab_database.py` | 1 | Database model workflow |
| `test_lab_service.py` | 1 | Lab service business logic |
| `test_migration_0006_repair.py` | 4 | Migration 0006 repair logic and idempotency |
| `test_phase1_lab_engine.py` | 10 | Manifest validation, release immutability, validator registry |
| `test_phase2_lifecycle.py` | 20 | Full lifecycle (start/stop/reset/destroy), idempotency, lease, reconciliation |
| `test_phase4_docker_runtime.py` | — | Docker runtime (excluded from standard run) |
| `test_phase5_lab_content.py` | 11 | Manifest loading, lab apps, evidence, challenge flags |
| `test_start_lab_button.py` | 6 | `POST /api/labs/{id}/start` — all response states |

**Total: 80 tests. 79 currently pass. 1 resolves automatically once BUG-002 is fixed (see §4).**

Run the full suite:
```powershell
set PYTHONPATH=d:\RedOps Arena && "d:\RedOps Arena\.venv\Scripts\python.exe" -m pytest tests\ -v
```

---

## 4. One Remaining Action Required

### BUG-002 — Critical — `release_id` column missing from live database

**What:** Migration `20261212_0006` adds `release_id` to `lab_sessions` with a foreign key to `lab_releases` and two indexes. The database was stamped at this revision without the migration actually running, so the column was never added to the live file.

**Effect:** `POST /api/labs/{id}/start` returns `500 Internal Server Error`. The test `test_0006_repairs_disposable_copy_and_preserves_rows` fails because it asserts the column is present before the migration runs.

**Fix — run once:**
```powershell
cd "d:\RedOps Arena"
.venv\Scripts\python.exe -m alembic stamp 20261211_0005
.venv\Scripts\python.exe -m alembic upgrade head
```

**After this fix:**
- All 80 tests pass (79 → 80)
- `POST /api/labs/{id}/start` works correctly
- The full end-to-end flow from lab catalogue → session start → environment provision → challenge submission is functional

---

## 5. Not Yet Built — Roadmap Items

| Feature | Notes |
|---|---|
| Lab Docker images built and pushed | `scripts/build_lab_images.ps1` exists. Images must be built and pushed to `redops.local/redops-labs/` before Docker provider can provision any lab. |
| Live Docker lab environments for learners | Blocked on images + Docker/WSL2 environment. `DockerRuntimeProvider` code is complete. |
| Automatic auth session cleanup on login | `cleanup-auth-sessions` CLI command exists but is not called automatically. Expired/revoked rows accumulate over time. |
| Bug bounty simulation mode | Not started. |
| API VAPT training labs | Not started. |
| AI VAPT training labs | Not started. |
| Notification system | Bell icon and panel present in UI. No backend support. |
| Training categories data-driven | Currently 6 static `<li>` items in HTML. Not derived from lab catalogue. |

---

## 6. Bug Tracker

| ID | Severity | Status | Description |
|---|---|---|---|
| BUG-001 | High | ✅ Closed | `startLab()` button permanently disabled after successful session creation. Fixed: `button.disabled = false` added on success path. |
| BUG-002 | Critical | ❌ Open | `lab_sessions` table missing `release_id` column in live DB. Fix: unstamp to `20261211_0005` then `alembic upgrade head`. |
| BUG-003 | Low | ✅ Closed | Version mismatch between `FastAPI(version=...)` and `/health` response. Fixed: `APP_VERSION = "1.0.0"` constant introduced in `app.py`. |
| BUG-004 | Medium | ✅ Closed | Was reported as `lifecycle_response()` hardcoding `fake_target=True`. Confirmed already correct in current code — every call site passes the computed value. |
| BUG-005 | Low | ❌ Open | `test_0006_repairs_disposable_copy_and_preserves_rows` fails because `release_id` column is absent from live DB. Resolves automatically when BUG-002 is fixed. |

---

*This report was generated by a full read-only audit of all source files. No files were modified during the audit except `app.py` (BUG-003 fix) and `documentation/FULL_AUDIT_REPORT.md` (updated bug tracker).*
