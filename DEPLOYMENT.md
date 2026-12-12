# RedOps Arena Deployment and Operations

## Supported development topology

RedOps Arena runs as a FastAPI process with a SQLite database. Docker Compose is provided for repeatable local and private-network deployment. SQLite is suitable for a single application instance; multiple application replicas require moving to a supported shared database.

## Required production settings

- Set `REDOPS_ENVIRONMENT=production`.
- Set `REDOPS_SECRET_KEY` to a stable secret of at least 32 bytes.
- Set `REDOPS_SECURE_COOKIES=true`.
- Terminate TLS at a reverse proxy and configure forwarded HTTPS correctly.
- Configure `REDOPS_DATABASE_URL` only after verifying migration compatibility.
- Keep `REDOPS_ALLOW_ADMIN_BOOTSTRAP=false` after bootstrap.
- Keep `REDOPS_RUNTIME_PROVIDER=fake` until live Docker isolation is verified.

## Migration procedure

1. Back up `database/redops.db`.
2. Run `alembic upgrade head` against a disposable copy.
3. Verify Alembic revision and SQLite integrity.
4. Start the application.
5. Check `/health`, `/db-health`, and `/ready`.

Do not use `Base.metadata.create_all()` as a replacement for migrations.

## SQLite backup

Stop writes or use an application-safe backup procedure. At minimum:

```powershell
Copy-Item database/redops.db database/redops.db.backup-$(Get-Date -Format yyyyMMdd-HHmmss)
```

Test restore procedures in a disposable copy before relying on a backup.

## Docker runtime

The Docker provider requires explicit enablement and Docker socket access. A live Docker host must be assessed for:

- Non-root containers.
- Read-only root filesystems.
- Dropped capabilities.
- CPU, memory, PID and storage limits.
- Internal-only networks.
- No published learner ports.
- Egress restrictions.
- Cross-session isolation.
- Container and network cleanup.

Do not enable public Docker access until these controls are live-verified.

## Admin operations

Approved administrators can use:

- `POST /api/labs/releases/import/catalogue`
- `POST /api/labs/releases/{release_id}/publish`
- `POST /api/labs/releases/{release_id}/archive`
- `GET /api/labs/admin/metrics`
- `GET /api/labs/admin/sessions`
- `GET /api/auth/users`
- `POST /api/auth/users/{user_id}/sessions/revoke`

All mutations require the authenticated admin role and a valid CSRF token.

## Password reset

Use the gated CLI command with explicit environment variables:

```powershell
$env:REDOPS_ALLOW_PASSWORD_RESET="true"
$env:REDOPS_PASSWORD_RESET_USERNAME="existing-user"
$env:REDOPS_PASSWORD_RESET_PASSWORD="a-long-random-password"
python -m backend.cli reset-user-password
Remove-Item Env:REDOPS_ALLOW_PASSWORD_RESET,Env:REDOPS_PASSWORD_RESET_USERNAME,Env:REDOPS_PASSWORD_RESET_PASSWORD
```

This revokes active authentication sessions.
