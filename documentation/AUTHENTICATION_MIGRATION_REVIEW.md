# Authentication migration safety review

**Review date:** 2026-12-11
**Verdict:** **SAFE AFTER FIXES**

## Executive summary

The Alembic upgrade was tested on a disposable SQLite backup made from the existing database. It completed successfully, added `auth_sessions` and `alembic_version`, and left every row tuple in the existing `users`, `labs`, `lab_sessions`, and `lab_submissions` tables exactly equal to the pre-upgrade snapshot. The named user, lab, session, and submission were all present after upgrade. The original database was never a migration target and remains without an `alembic_version` table.

The database schema change itself passed the preservation test for the database inspected here. **Do not enable the new authentication flow for existing users until User ID 9 has completed account recovery:** the stored 25-character legacy/unknown hash cannot be verified by the Argon2-only login path. An environment-gated CLI password reset is now available; it preserves the account row, replaces only its password hash, and revokes that user's sessions. It was tested with an isolated in-memory test account and was not run against the original database.

The migration intentionally refuses every Alembic downgrade. This avoids destructive automatic table drops, but means an approved rollback must use a verified database backup and restore plan rather than `alembic downgrade`.

The app already running on port 8000 was not stopped, restarted, or modified. Read-only checks returned `200` for `/` and `404` for `/api/auth/csrf`, confirming that the running process is not serving the new authentication router.

## Files inspected

### Authentication, authorization, models, and app wiring

- [`backend/api/auth_routes.py`](../backend/api/auth_routes.py) — CSRF token endpoint, registration, login, current-user endpoint, logout, and cookie settings.
- [`backend/security.py`](../backend/security.py) — Argon2 password verification, CSRF signing/validation, session token hashing, session expiry/revocation checks, current-user and admin dependencies.
- [`backend/api/lab_routes.py`](../backend/api/lab_routes.py) — protected lab catalogue, admin create/publish routes, student session operations.
- [`backend/api/schemas.py`](../backend/api/schemas.py) — request/response validation and public user/auth response shapes.
- [`backend/models/user.py`](../backend/models/user.py) and [`backend/models/auth_session.py`](../backend/models/auth_session.py) — user and server-side session models.
- [`backend/models/lab.py`](../backend/models/lab.py) — existing lab/session/submission table models.
- [`backend/lab_engine/services/lab_service.py`](../backend/lab_engine/services/lab_service.py) — lab publication and session ownership enforcement.
- [`backend/models/__init__.py`](../backend/models/__init__.py) — SQLAlchemy model registration.
- [`backend/app.py`](../backend/app.py) — FastAPI router inclusion and startup behavior.
- [`backend/config.py`](../backend/config.py), [`backend/database.py`](../backend/database.py), and [`backend/cli.py`](../backend/cli.py) — database URL, secret/cookie settings, and gated administrator bootstrap.

### Alembic and configuration

- [`alembic.ini`](../alembic.ini)
- [`backend/migrations/env.py`](../backend/migrations/env.py)
- [`backend/migrations/script.py.mako`](../backend/migrations/script.py.mako)
- [`backend/migrations/versions/20261211_0001_safe_baseline_and_auth_sessions.py`](../backend/migrations/versions/20261211_0001_safe_baseline_and_auth_sessions.py)
- [`.env.example`](../.env.example) and [`requirements.txt`](../requirements.txt)

### Tests

- [`tests/conftest.py`](../tests/conftest.py)
- [`tests/test_auth_api.py`](../tests/test_auth_api.py)
- [`tests/test_lab_api.py`](../tests/test_lab_api.py)
- [`tests/test_lab_database.py`](../tests/test_lab_database.py)
- [`tests/test_lab_service.py`](../tests/test_lab_service.py)

## Authentication implementation status

- Registration validates and normalizes usernames/emails, forces the `student` role, hashes the password with Argon2, and issues a server-side session.
- Login accepts username or email. It verifies with the Argon2 `PasswordHasher`; a valid hash may be upgraded when Argon2 parameters change.
- Logout revokes the current server-side session and clears both cookies.
- Session cookies contain opaque random tokens; the database stores SHA-256 digests, not the raw session token. Sessions have an expiry (default eight hours) and revocation timestamp.
- The session cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` when `REDOPS_ENVIRONMENT=production` or `REDOPS_SECURE_COOKIES=true`. The CSRF cookie is intentionally JavaScript-readable, signed with `REDOPS_SECRET_KEY`, and must match the request header.
- Registration, login, logout, and state-changing lab routes require CSRF validation.
- `python -m backend.cli reset-user-password` provides an environment-gated recovery for an account with an unsupported historical hash. It requires the auth-session table, preserves the user record/role, writes a new Argon2 hash, and revokes that user's active sessions. It was not run against the original database.
- `python -m backend.cli cleanup-auth-sessions` manually deletes only expired or revoked auth-session rows. It is not scheduled automatically and was not run against the original database.
- `backend/app.py` includes both the authentication and lab routers. The current source registers `/api/auth/*`; the process on port 8000 is an older app instance and does not expose `/api/auth/csrf`.
- Lab endpoints resolve the user via the server-side session. Start, submit, and complete operations pass `current_user.id` to the service; they do not accept a client-selected `user_id`. The service additionally filters submissions/completions by both session ID and owner ID.
- Lab creation and status changes require `require_admin`. Student registration cannot choose an admin role.

## Existing database compatibility

The original database was inspected through a read-only SQLite connection. Its `PRAGMA integrity_check` returned `ok`; it contains no `alembic_version` or `auth_sessions` table.

The existing `users` table has the expected six columns: `id`, `username`, `email`, `password_hash`, `role`, and `created_at`. SQLite reports `TEXT` for string fields and `TIMESTAMP` for `created_at`, while the SQLAlchemy model uses `String` and `DateTime`; these are compatible SQLite affinities. The table has unique indexes on both `username` and `email`, matching the model's uniqueness requirements. `role` is non-null with a `student` default. The migration's required-column check passes for this schema.

The existing `labs`, `lab_sessions`, and `lab_submissions` tables also contain every column required by the migration. The existing session and submission references are valid; the migrated copy had zero foreign-key violations.

The migration checks required column names, but it does not validate the types, nullability, unique constraints, or foreign keys of pre-existing tables. Those properties were checked separately for this specific database. A different or drifted SQLite file must be reviewed before using this migration.

### Named records

| Record | Before | After upgrade on disposable copy | Result |
|---|---|---|---|
| User ID 9 | `redops_test_student`, student | Same ID, username, and role | Preserved |
| Lab ID 5 | `sql-injection-beginner`, published | Same ID, slug, and status | Preserved |
| Lab Session ID 1 | User 9, Lab 5, completed | Same ID, ownership, lab, and status | Preserved |
| Submission ID 1 | Session 1, answer | Same ID, session, and submission type | Preserved |

Additionally, full row snapshots of all four existing tables were compared before and after the disposable-copy upgrade; no existing rows changed. Row counts were `users=1`, `labs=5`, `lab_sessions=4`, and `lab_submissions=1`.

## Migration and rollback test

1. A unique disposable copy was created with SQLite's online backup API while the original application remained running.
2. `python -m alembic -c alembic.ini upgrade head` ran against only that copy and exited successfully.
3. The copy gained `auth_sessions` with columns `id`, `user_id`, `token_hash`, `created_at`, `expires_at`, and `revoked_at`; it had three indexes and migration revision `20261211_0001`.
4. Existing table snapshots and the four named records matched. `PRAGMA foreign_key_check` returned no violations.
5. `python -m alembic -c alembic.ini downgrade base` was attempted only on the copy. It exited with an error because the migration's `downgrade()` deliberately raises `RuntimeError`. The data and current revision remained unchanged. This is a tested refusal, **not** a successful rollback.
6. The disposable copy and its SQLite sidecars were removed.

No migration, schema write, or data write was made to the original database.

## Password compatibility finding

User ID 9's stored hash is 25 characters and is not an Argon2-formatted hash. The code at [`backend/security.py`](../backend/security.py#L28) catches invalid Argon2 hashes and returns `False`; [`backend/api/auth_routes.py`](../backend/api/auth_routes.py#L137) then returns the generic `401` login response. No legacy hashing algorithm or password-reset workflow was found in the repository. The migration does not alter this hash, which preserves the record but does not make the account usable.

The historical hash algorithm was not identified in this repository. Do not guess it. An operator-approved reset is now available:

1. Apply the reviewed auth migration to the approved database during a maintenance window.
2. Obtain a replacement password through the organization's secure channel; do not put it in source control or shell history.
3. Set `REDOPS_ALLOW_PASSWORD_RESET=true`, `REDOPS_PASSWORD_RESET_USERNAME=redops_test_student`, and inject `REDOPS_PASSWORD_RESET_PASSWORD` securely; run `python -m backend.cli reset-user-password` against the intended database.
4. Clear all three reset environment variables immediately afterward and verify that the user ID and role remain unchanged.

The CLI reset is intentionally not an automatic migration step and has not been run on the original database.

## Security review findings

The bounded security review found no direct authorization bypass or data-loss vulnerability in the reviewed routes/migration. The following items remain relevant to rollout:

- **Existing-account access blocker:** legacy hashes are incompatible with the Argon2-only verifier until the gated recovery command is deliberately run (details above).
- **Rollback limitation:** Alembic downgrade is deliberately unavailable; recovery requires a verified backup and an agreed restore window.
- **Login abuse controls:** login has no application-level throttling or lockout. Per the selected approach, configure deployment/proxy-level rate limiting and monitoring before public exposure; no partial in-process limiter was added.
- **Session cleanup:** expired and revoked sessions can be purged manually with `python -m backend.cli cleanup-auth-sessions`; no automatic schedule is installed.
- **Secret stability:** when no secret is configured in development, a fresh ephemeral key is generated. A restart changes signed CSRF tokens; opaque database-backed session tokens themselves are not signed with this key. Configure a stable, strong secret (at least 32 bytes) in every persistent deployment.
- **HTTPS/cookies:** production sets `Secure` cookies automatically. Confirm TLS termination and `REDOPS_ENVIRONMENT=production` in the real service environment.
- Email verification, password recovery, account administration, and login throttling are not implemented.

## Test coverage and gaps

The existing pytest suite completed with **15 passed** and one Starlette deprecation warning about the installed `httpx` integration. The follow-up tests also cover the gated reset, preservation of the user ID/role, revocation of that user's sessions, and cleanup selecting only expired/revoked sessions. Existing tests cover registration/hash storage, CSRF absence, duplicate registration, login/logout/revocation, admin bootstrap, admin-only lab creation, session ownership, draft lab restrictions, and API error cases.

The pytest suite does not contain automated Alembic upgrade/downgrade tests. The disposable-copy test above was an explicit one-off review test. Other gaps include legacy-password authentication/recovery, session expiry, CSRF cookie/header mismatch and bad signatures, login throttling, and regression coverage for the migration's refusal to downgrade.

## Exact commands for a future approved migration

**Do not run these commands against the original database until the legacy-account recovery approach is approved and a maintenance window is scheduled.** Before the backup, gracefully stop the service with its normal service manager and confirm no process is writing to the database; no stop/restart command was run in this review. Use the same persistent `REDOPS_SECRET_KEY` configured for the service; do not generate or rotate it as part of the migration.

In PowerShell, first set the exact database URL and make a uniquely named, verified backup using SQLite's online backup API:

```powershell
$env:REDOPS_DATABASE_URL = 'sqlite:///D:/RedOps Arena/database/redops.db'
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$backup = Join-Path (Resolve-Path .\database).Path ("redops-pre-auth-" + $stamp + ".db")
$env:REDOPS_BACKUP_PATH = $backup

@'
import os
import sqlite3
from pathlib import Path

source_path = Path(r"D:\RedOps Arena\database\redops.db")
source = sqlite3.connect("file:" + source_path.as_posix() + "?mode=ro", uri=True)
destination = sqlite3.connect(os.environ["REDOPS_BACKUP_PATH"])
source.backup(destination)
destination.close()
source.close()

backup = Path(os.environ["REDOPS_BACKUP_PATH"])
check = sqlite3.connect("file:" + backup.as_posix() + "?mode=ro", uri=True)
assert check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
assert check.execute("SELECT id, username FROM users WHERE id=9").fetchone() == (9, "redops_test_student")
assert check.execute("SELECT id, slug FROM labs WHERE id=5").fetchone() == (5, "sql-injection-beginner")
assert check.execute("SELECT id FROM lab_sessions WHERE id=1").fetchone() == (1,)
assert check.execute("SELECT id FROM lab_submissions WHERE id=1").fetchone() == (1,)
check.close()
print("Backup integrity and protected records verified.")
'@ | python -
if ($LASTEXITCODE -ne 0) { throw "Backup verification failed; do not continue." }
```

After confirming the backup path and entering the approved maintenance window, apply and verify the migration:

```powershell
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw "Migration failed; keep the app stopped and follow the approved backup-restore plan." }
```

Then verify the exact database and protected rows:

```powershell
@'
import sqlite3
from pathlib import Path

path = Path(r"D:\RedOps Arena\database\redops.db")
db = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
assert db.execute("SELECT id, username FROM users WHERE id=9").fetchone() == (9, "redops_test_student")
assert db.execute("SELECT id, slug FROM labs WHERE id=5").fetchone() == (5, "sql-injection-beginner")
assert db.execute("SELECT id, user_id, lab_id FROM lab_sessions WHERE id=1").fetchone() == (1, 9, 5)
assert db.execute("SELECT id, session_id FROM lab_submissions WHERE id=1").fetchone() == (1, 1)
assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261211_0001"
assert db.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0
assert not db.execute("PRAGMA foreign_key_check").fetchall()
db.close()
print("Migration verification passed.")
'@ | python -
if ($LASTEXITCODE -ne 0) { throw "Post-migration verification failed." }
```

Do **not** use `alembic downgrade` as a rollback command; this revision intentionally refuses it. If recovery is required, stop writes and use the previously verified backup only under an approved restore plan, accounting for any writes made after the backup.

After migration, an operator may perform account recovery only with separate approval and a securely supplied replacement password:

```powershell
$env:REDOPS_ALLOW_PASSWORD_RESET = 'true'
$env:REDOPS_PASSWORD_RESET_USERNAME = 'redops_test_student'
# Inject REDOPS_PASSWORD_RESET_PASSWORD from the approved secret mechanism; do not type it into shell history.
python -m backend.cli reset-user-password
if ($LASTEXITCODE -ne 0) { throw "Password reset failed." }
Remove-Item Env:\REDOPS_ALLOW_PASSWORD_RESET
Remove-Item Env:\REDOPS_PASSWORD_RESET_USERNAME
Remove-Item Env:\REDOPS_PASSWORD_RESET_PASSWORD
```

The reset command and `python -m backend.cli cleanup-auth-sessions` were validated only against isolated test databases; neither was run against the original database. Configure login throttling at the deployment proxy before public exposure; no in-process limiter was added.

## Final verdict: SAFE AFTER FIXES

The schema upgrade preserved every existing row on a copy of the exact current database and produced no foreign-key violations. The gated recovery tool is implemented but has not been run on User ID 9. Approve rollout only after the operator-approved recovery is performed, the deployment proxy rate limit is configured, and the backup/restore procedure is accepted. Alembic downgrade remains intentionally unavailable. The original database and running port-8000 app remain untouched.
