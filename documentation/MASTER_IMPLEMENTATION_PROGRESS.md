# RedOps Arena implementation progress

## Status

The current work delivers a dashboard and an initial authentication/security foundation. It does **not** complete the broader platform specification and is not ready for public deployment.

## Implemented and verified

- Responsive dashboard with lab catalogue, training categories, honest unavailable progress metrics, loading/error/empty states, and clearly marked roadmap items.
- Student registration and login using Argon2 password hashes and opaque, server-side sessions in HTTP-only cookies.
- Signed double-submit CSRF tokens for state-changing requests.
- Admin-only lab creation and publication; lab/session ownership is derived from the authenticated account rather than a client-supplied user ID.
- Environment-gated one-time administrator bootstrap.
- An Alembic migration that verifies existing baseline tables and adds authentication-session storage without dropping existing data.
- Focused API tests for authentication, CSRF, account roles, lab access/session ownership, and admin bootstrap.

The automated test suite passed after these changes. Browser verification against a separate disposable database covered registration, account display, responsive navigation, dynamic lab rendering, and the session-recording action; no JavaScript page errors were observed. The migration was run against a disposable SQLite database seeded with legacy user, lab, and session rows; those rows were verified unchanged and the authentication table was added. The existing project database was not migrated.

## Not implemented

- Interactive vulnerable lab targets or isolated execution/runtime management. Starting a lab currently records a session only.
- Completion-history/progress APIs or dashboard totals for a student's activity.
- Assessments, bug-bounty simulation, professional VAPT simulation, API VAPT, or AI VAPT.
- Email verification, password recovery/reset, login throttling, and administrative account-management UI.

Existing accounts whose stored password hashes are not Argon2-compatible cannot authenticate through the new login flow yet. Their records are preserved; an approved recovery/reset workflow is still needed.

## Deployment blockers

- Do not expose this release as a public training platform: there are no isolated vulnerable targets, and lab sessions are records rather than interactive exercises.
- Before applying the migration to any existing database, make a verified backup and review the current schema. The migration has only been exercised on a disposable database in this work.
- Configure a strong `REDOPS_SECRET_KEY`, HTTPS, secure cookies, a production database location, and a one-time admin bootstrap in the deployment environment. Never commit production credentials.
- Add operational controls appropriate to the deployment, including rate limiting, email/account recovery, security headers, backups, monitoring, and a recovery plan.

## Safe local setup

1. Copy `.env.example` to `.env`; configure a private secret of at least 32 bytes and a development database path that does not overwrite valuable data.
2. Install the project requirements.
3. Review the migration and database path, then run `python -m alembic upgrade head` against the intended database.
4. Bootstrap the first administrator only when ready, using `REDOPS_ALLOW_ADMIN_BOOTSTRAP=true` and the `REDOPS_BOOTSTRAP_ADMIN_*` environment variables with `python -m backend.cli bootstrap-admin`; clear those variables afterward.
5. Start the FastAPI app with Uvicorn and test the dashboard and authentication against that development database.

The application no longer creates tables automatically on import; schema changes must be applied explicitly through reviewed migrations.
