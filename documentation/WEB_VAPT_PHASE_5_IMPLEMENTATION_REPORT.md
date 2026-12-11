# RedOps Arena - Web VAPT Phase 5 Implementation Report

**Report date:** 2026-12-11

## Status

Phase 5 lab-content platform integration is implemented for source-level testing and release definition. Five complete first-release lab application sources, strict manifests and owner-scoped evidence/challenge APIs were added.

Full Phase 5 acceptance is not claimed because Docker Desktop/Docker Engine was unavailable, the lab images were not built or pinned from real digests, and live container/gateway isolation was not verified.

## 1. Labs implemented

### 1. SQL Injection Basics

- Directory: `labs/web/sql-injection`
- Difficulty: Beginner
- HTTP application: FastAPI
- Vulnerability: SQL concatenation in product search
- Endpoints:
  - `/health`
  - `/products`

### 2. Reflected and Stored XSS

- Directory: `labs/web/reflected-stored-xss`
- Difficulty: Beginner
- HTTP application: FastAPI
- Vulnerabilities:
  - Reflected HTML interpolation in search
  - Stored HTML interpolation in comments
- Endpoints:
  - `/health`
  - `/search`
  - `/comments`

### 3. IDOR and Broken Access Control

- Directory: `labs/web/idor-access-control`
- Difficulty: Intermediate
- HTTP application: FastAPI
- Vulnerabilities:
  - Unprotected user object access
  - Unprotected order object access
- Endpoints:
  - `/health`
  - `/api/users/{user_id}`
  - `/api/orders/{order_id}`

### 4. Authentication and Session Management

- Directory: `labs/web/auth-session`
- Difficulty: Intermediate
- HTTP application: FastAPI
- Vulnerabilities:
  - Weak credentials
  - Predictable password-reset code
  - Simple predictable lab session cookie
- Endpoints:
  - `/health`
  - `/login`
  - `/reset/request`
  - `/reset/confirm`

### 5. File Upload Vulnerabilities

- Directory: `labs/web/file-upload`
- Difficulty: Intermediate
- HTTP application: FastAPI
- Vulnerabilities:
  - No upload allowlist
  - Unsafe original filenames
  - Direct retrieval of uploaded files
- Endpoints:
  - `/health`
  - `/upload`
  - `/files/{name}`

## 2. Files created

- `labs/web/catalog.py`
- `labs/web/README.md`
- SQL lab app, Dockerfile and manifest
- Reflected/stored XSS lab app, Dockerfile and manifest
- IDOR lab app, Dockerfile and manifest
- Authentication lab app, Dockerfile and manifest
- File upload lab app, Dockerfile and manifest
- `backend/migrations/versions/20261211_0005_phase5_private_evidence_content.py`
- `tests/test_phase5_lab_content.py`
- `documentation/WEB_VAPT_PHASE_5_IMPLEMENTATION_REPORT.md`

## 3. Files modified

- `backend/lab_engine/manifest.py`
- `backend/lab_engine/validator_registry.py`
- `backend/models/lab.py`
- `backend/lab_engine/services/lab_service.py`
- `backend/api/schemas.py`
- `backend/api/lab_routes.py`

## 4. Manifest content

The strict Lab Manifest now supports optional curriculum metadata:

- Category
- Difficulty
- Estimated duration
- Vulnerability category
- Lab instructions
- Evidence requirements
- Completion criteria
- Remediation
- References
- Objective remediation
- Objective completion criteria
- Objective references

Unknown fields remain rejected. Existing manifests without the optional education fields remain accepted.

Challenge objectives use the server-side `session_flag` validator. The manifest contains no plaintext flag or answer key.

## 5. Challenge validation

Added a `session_flag` validator that derives a unique flag using:

- Trusted platform secret
- Lab category
- Session ID

The resulting format is server-generated and session-specific.

The validator:

- Returns `pass` for an exact session flag match
- Returns `fail` for mismatch
- Returns `inconclusive` for incomplete context

No challenge flag is included in:

- Docker lab source
- Lab manifest
- Public learner release projection
- Browser JavaScript
- Target responses

Challenge attempts are stored in `LabObjectiveProgress` with pass/fail, score and sanitized validator reason.

## 6. Evidence submission

Added authenticated API routes:

- `POST /api/labs/sessions/{session_id}/findings`
- `GET /api/labs/sessions/{session_id}/findings`
- `POST /api/labs/sessions/{session_id}/evidence`
- `GET /api/labs/sessions/{session_id}/evidence`
- `POST /api/labs/sessions/{session_id}/objectives/{objective_id}/challenge`

Finding fields include:

- Title
- Description
- Severity
- Affected asset
- Impact
- Remediation
- Reproduction steps

Evidence fields include:

- Finding association
- Evidence type
- Text or JSON request/response content
- Content type
- Size
- SHA-256 digest
- Private storage key

Evidence content is bounded to 64 KiB, rejects disallowed control characters and is not returned through public evidence responses.

Private evidence keys are opaque session/finding/object names, not arbitrary filesystem paths.

## 7. Ownership and authorization

Finding, evidence and challenge operations verify:

- Authenticated session owner
- Existing session
- Existing finding for evidence
- Existing release objective for challenge

Administrators may access lab findings and evidence through existing role authorization.

Cross-user evidence submission is rejected.

## 8. Database changes

Added migration:

- `20261211_0005_phase5_private_evidence_content.py`

It adds:

- `lab_evidence.content_text`
- `lab_findings.reproduction_steps`
- `lab_evidence` byte-size check

The migration is additive and forward-only.

No migration was run against `database/redops.db`.

Migration testing used a disposable database copy.

Existing users, labs, sessions and submissions were compared and preserved.

Foreign-key validation passed.

The original database hash remained unchanged:

`B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`

## 9. Vulnerability verification

Source-level tests verified:

- SQL search concatenates and can alter result behavior
- Reflected XSS payload is returned in HTML response
- Stored XSS payload is retained and rendered
- IDOR object endpoints are accessible by predictable IDs
- Weak login credentials work
- Reset code is predictable
- Lab session cookie is issued
- File upload accepts a test file
- Uploaded file is retrievable

Live exploit verification against deployed containers remains pending.

## 10. Challenge validation results

Tests verified:

- Session-specific flag matches and sets progress to `pass`
- Wrong flag sets progress to `fail`
- Hidden validator identity is absent from learner-visible release data
- One challenge objective is scored once using attempt 1

## 11. Evidence test results

Tests verified:

- Finding creation
- Evidence ownership
- Finding/evidence association
- SHA-256 digest
- Private storage-key format
- 64 KiB size enforcement
- Control-character rejection
- Cross-user denial
- API finding/evidence/challenge operations

## 12. Test execution

Final full suite:

```text
76 passed, 1 skipped, 6 warnings
```

The skipped test is the controlled live Docker integration test, because Docker Engine/Docker Desktop and a test daemon were unavailable.

Warnings include:

- Existing Starlette/Alembic deprecation warnings
- FastAPI startup-event deprecation in the SQL-injection lab app

## 13. Remaining issues

- The five manifest image digests are placeholders and not real immutable image digests.
- Docker images were not built or imported.
- Live containers were not provisioned.
- Live gateway routing was not exercised with these applications.
- Live cross-container isolation was not verified.
- SQL injection, XSS, IDOR and upload behavior must be tested through the deployed gateway.
- Challenge delivery through an evidence workflow is not yet a complete learner UX.
- Lab binary evidence upload/storage is not implemented.
- SQLite text evidence storage is suitable for development only and needs private-file/object-storage design for larger deployments.
- The SQL lab connection uses an in-memory database and reset returns deterministic seed state only for that process.
- The auth lab uses deliberately weak values only for isolated lab use.

## 14. Safety confirmation

- No Docker daemon or container was used.
- No image was built or pushed.
- No real target was exposed.
- No application on port 8000 was restarted or changed.
- No original database migration or record reset occurred.
- Existing platform credentials and roles were not modified.
- Existing workspace modifications were preserved.
